"""Authenticated user-submission API."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_principal, get_db
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimitedRoute, rate_limit
from app.core.security import Principal
from app.db.models import Assessment, AuditEvent, Document, EvidenceItem, Report, ReportVersion, Source
from app.schemas.common import DataEnvelope
from app.schemas.submissions import (
    SubmissionAccepted,
    SubmissionCreate,
    SubmissionDetail,
    SubmissionResult,
    SubmissionStatus,
    SubmissionType,
)
from app.services.claim_verification import VERIFICATION_EVENT, load_structure
from app.services.storage import ObjectStorage, StorageError, build_storage_from_settings
from app.services.temporal_eligibility import current_document
from app.services.accounts import AccountInactive
from app.services.submission_gateway import (
    IdempotencyConflict,
    MediaLimits,
    MediaTooLarge,
    QueueUnavailable,
    SubmissionNotFound,
    SubmissionValidationError,
    UnsupportedMediaType,
    build_submission_analysis,
    create_submission,
    derive_stage,
    get_submission_for_principal,
    media_metadata,
    submission_claims,
)

router = APIRouter(prefix="/submissions", tags=["submissions"], route_class=RateLimitedRoute)


@lru_cache
def _configured_storage() -> ObjectStorage:
    return build_storage_from_settings(get_settings())


def get_submission_storage() -> ObjectStorage:
    try:
        return _configured_storage()
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="private storage is unavailable") from exc


def get_submission_enqueue() -> Callable[[str], object]:
    from app.workers.extraction_tasks import extract_submission

    return extract_submission.delay


def _not_found() -> HTTPException:
    # The same response is used for absent and unauthorised resources to avoid
    # leaking another user's identifiers (BOLA-resistant object lookup).
    return HTTPException(status_code=404, detail="Submission not found")


def _detail(submission, storage: ObjectStorage) -> SubmissionDetail:
    filename, media_type = media_metadata(submission.object_key)
    # Local private storage returns no URL: media is never exposed publicly.
    download_url = storage.presigned_url(submission.object_key, 300) if submission.object_key else None
    return SubmissionDetail(
        id=str(submission.id),
        type=SubmissionType(submission.submission_type),
        status=SubmissionStatus(submission.status),
        original_url=submission.original_url,
        text=submission.text_input,
        filename=filename,
        media_type=media_type,
        download_url=download_url,
        created_at=submission.created_at.isoformat(),
        updated_at=submission.updated_at.isoformat(),
        completed_at=submission.completed_at.isoformat() if submission.completed_at else None,
    )


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DataEnvelope[SubmissionAccepted],
    dependencies=[Depends(rate_limit("submissions"))],
)
def submit(
    body: SubmissionCreate,
    request: Request,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=255)],
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[ObjectStorage, Depends(get_submission_storage)],
    enqueue: Annotated[Callable[[str], object], Depends(get_submission_enqueue)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Accept validated content into private storage and the extraction queue."""
    try:
        outcome = create_submission(
            db=db,
            principal=principal,
            payload=body,
            idempotency_key=idempotency_key,
            storage=storage,
            enqueue=enqueue,
            max_upload_bytes=settings.max_upload_bytes,
            limits=MediaLimits.from_settings(settings),
        )
    except MediaTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UnsupportedMediaType as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except SubmissionValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AccountInactive as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except QueueUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="private storage is unavailable") from exc

    submission = outcome.submission
    accepted = SubmissionAccepted(
        id=str(submission.id),
        status=SubmissionStatus(submission.status),
        status_url=str(request.url_for("get_submission", submission_id=str(submission.id))),
        replayed=outcome.replayed,
    )
    return {"data": accepted, "request_id": request.state.request_id}


@router.get("/{submission_id}", name="get_submission", response_model=DataEnvelope[SubmissionDetail])
def get_submission(
    submission_id: uuid.UUID,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[ObjectStorage, Depends(get_submission_storage)],
):
    """Get status and safe metadata as the owner or a reviewer/admin."""
    try:
        submission = get_submission_for_principal(db, submission_id, principal)
    except SubmissionNotFound as exc:
        raise _not_found() from exc
    except AccountInactive as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {"data": _detail(submission, storage), "request_id": request.state.request_id}


@router.get("/{submission_id}/result", response_model=DataEnvelope[SubmissionResult])
def get_submission_result(
    submission_id: uuid.UUID,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(get_db)],
):
    """Get the user-visible pipeline result including real assessment and published report verdicts."""
    try:
        submission = get_submission_for_principal(db, submission_id, principal)
    except SubmissionNotFound as exc:
        raise _not_found() from exc
    except AccountInactive as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    # Candidate claims associated with this submission directly or via its Document.
    claims = submission_claims(db, submission)

    verdict_payload: dict[str, object] | None = None
    current_status = SubmissionStatus(submission.status)

    if claims:
        claim_items: list[dict[str, object]] = []
        primary_verdict: str | None = None
        primary_summary: str | None = None
        primary_report_id: str | None = None
        has_published_report = False

        for claim in claims:
            assessment = db.scalar(
                select(Assessment)
                .where(Assessment.claim_id == claim.id)
                .order_by(Assessment.version.desc())
                .limit(1)
            )
            report = db.scalar(
                select(Report)
                .where(Report.claim_id == claim.id)
                .order_by(Report.created_at.desc())
                .limit(1)
            )
            report_version = None
            if report is not None and report.publication_status == "published":
                has_published_report = True
                report_version = db.scalar(
                    select(ReportVersion)
                    .where(ReportVersion.report_id == report.id)
                    .order_by(ReportVersion.version_number.desc())
                    .limit(1)
                )

            c_verdict: str | None = None
            c_summary: str | None = None
            c_status: str = "pending"
            rep_id: str | None = None

            if report_version is not None:
                payload = report_version.public_payload_json or {}
                c_verdict = payload.get("label")
                c_summary = payload.get("summary")
                c_status = "published"
                rep_id = str(report.id)
                if primary_verdict is None and c_verdict is not None:
                    primary_verdict = c_verdict
                    primary_summary = c_summary
                    primary_report_id = rep_id
            else:
                # Unreviewed assessments are intermediate; never expose them as final verdicts
                c_verdict = None
                c_summary = None
                c_status = "under_review" if assessment is not None else "pending"

            claim_items.append({
                "claim_id": str(claim.id),
                "claim_text": claim.claim_text,
                "verdict": c_verdict,
                "summary": c_summary,
                "status": c_status,
                "report_id": rep_id,
            })

        if has_published_report and primary_verdict is not None:
            # Auto-complete submission only when a verified human-reviewed report has been published
            if current_status == SubmissionStatus.AWAITING_REVIEW:
                submission.status = SubmissionStatus.COMPLETED.value
                submission.completed_at = datetime.now(timezone.utc)
                db.commit()
                current_status = SubmissionStatus.COMPLETED

            verdict_payload = {
                "verdict": primary_verdict,
                "label": primary_verdict,
                "summary": primary_summary,
                "report_id": primary_report_id,
                "report_url": f"/api/v1/reports/{primary_report_id}" if primary_report_id else None,
                "claims": claim_items,
            }

    result = SubmissionResult(
        id=str(submission.id),
        status=current_status,
        stage=derive_stage(db, submission, claims),
        result=verdict_payload,
        # Private preliminary analysis; get_submission_for_principal above already
        # restricted this resource to the owner and reviewers/admins.
        analysis=_with_verification(db, build_submission_analysis(db, submission, claims), claims),
    )
    return {"data": result, "request_id": request.state.request_id}


def _latest_verification(db: Session, claim_id: uuid.UUID) -> dict | None:
    """The assessment-v2 record for the claim's latest assessment, if any."""
    latest = db.scalar(
        select(Assessment.id).where(Assessment.claim_id == claim_id).order_by(Assessment.version.desc()).limit(1)
    )
    if latest is None:
        return None
    event = db.scalar(
        select(AuditEvent)
        .where(AuditEvent.event_type == VERIFICATION_EVENT, AuditEvent.entity_id == claim_id,
               AuditEvent.correlation_id == str(latest))
        .order_by(AuditEvent.created_at.desc()).limit(1)
    )
    payload = event.event_payload_json if event is not None else None
    return payload if isinstance(payload, dict) else None


def _citable_items(db: Session, claim_id: uuid.UUID) -> set[str]:
    """Evidence items whose documents are still approved, public and current."""
    rows = db.scalars(
        select(EvidenceItem.id)
        .join(Document, EvidenceItem.document_id == Document.id)
        .join(Source, Document.source_id == Source.id)
        .where(
            EvidenceItem.claim_id == claim_id, Document.is_public.is_(True),
            current_document(datetime.now(timezone.utc)), Document.canonical_url.is_not(None),
            Source.is_enabled.is_(True), Source.approved_at.is_not(None),
            EvidenceItem.content_hash == Document.content_hash, EvidenceItem.url == Document.canonical_url,
        )
    ).all()
    return {str(item) for item in rows}


_EVIDENCE_FIELDS = ("document_id", "title", "source_url", "publisher", "stance", "quote", "excerpt",
                    "retrieved_at", "published_at")
_PART_STATUSES = {"supported", "contradicted", "unverified", "conflicting", "unknown"}


def _parts(verification: dict, citable: set[str]) -> list[dict]:
    """Per-part results of a compound claim; a citation is shown only while its item is citable."""
    parts = []
    for entry in verification.get("parts") or []:
        if not isinstance(entry, dict) or entry.get("status") not in _PART_STATUSES:
            continue
        shown = entry.get("evidence_item_id") in citable
        parts.append({
            "index": entry.get("index"), "text": entry.get("text"), "status": entry.get("status"),
            "basis": entry.get("basis"), "reasons": entry.get("reasons") or [],
            "document_id": entry.get("evidence_id") if shown else None,
            "quote": entry.get("quote") if shown else None,
        })
    return parts


def _with_verification(db: Session, analysis: dict[str, object], claims) -> dict[str, object]:
    """Add assessment-v2 fields to the private preliminary analysis (owner/reviewer only).

    Nothing here is published; dates come from stored documents and are null
    when unknown, never fabricated.
    """
    by_id = {str(claim.id): claim for claim in claims}
    for item in analysis.get("claims") or []:
        claim = by_id.get(item.get("claim_id"))
        if claim is None:
            continue
        structure = load_structure(db, claim.id)
        item["structure"] = structure
        preliminary = item.get("preliminary")
        if not isinstance(preliminary, dict):
            continue
        verification = _latest_verification(db, claim.id)
        speaker = (structure or {}).get("speaker")
        if verification is None:
            preliminary.update({
                "verdict_category": None, "evidence": [], "validation": None, "parts": [],
                "attribution_check": "not_checked" if speaker else None,
            })
            continue
        citable = _citable_items(db, claim.id) if preliminary.get("status") != "unavailable" else set()
        preliminary.update({
            "verdict_category": verification.get("verdict_category"),
            "evidence": [
                {key: entry.get(key) for key in _EVIDENCE_FIELDS}
                for entry in verification.get("evidence") or []
                if isinstance(entry, dict) and entry.get("evidence_item_id") in citable
            ],
            "validation": verification.get("validation"),
            "attribution_check": verification.get("attribution_check") or ("not_checked" if speaker else None),
            "verification_reasons": verification.get("reasons") or [],
            "parts": _parts(verification, citable),
        })
    return analysis
