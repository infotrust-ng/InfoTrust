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
from app.core.config import get_settings
from app.core.security import Principal
from app.db.models import Assessment, Claim, Document, Report, ReportVersion
from app.schemas.common import DataEnvelope
from app.schemas.submissions import (
    SubmissionAccepted,
    SubmissionCreate,
    SubmissionDetail,
    SubmissionResult,
    SubmissionStatus,
    SubmissionType,
)
from app.services.storage import ObjectStorage, StorageSettings, build_storage
from app.services.submission_gateway import (
    IdempotencyConflict,
    QueueUnavailable,
    SubmissionNotFound,
    SubmissionValidationError,
    create_submission,
    get_submission_for_principal,
    media_metadata,
)

router = APIRouter(prefix="/submissions", tags=["submissions"])


@lru_cache
def _configured_storage() -> ObjectStorage:
    settings = get_settings()
    return build_storage(
        StorageSettings(
            endpoint_url=settings.s3_endpoint_url,
            bucket=settings.s3_bucket,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
        )
    )


def get_submission_storage() -> ObjectStorage:
    return _configured_storage()


def get_submission_enqueue() -> Callable[[str], object]:
    from app.workers.extraction_tasks import extract_submission

    return extract_submission.delay


def _not_found() -> HTTPException:
    # The same response is used for absent and unauthorised resources to avoid
    # leaking another user's identifiers (BOLA-resistant object lookup).
    return HTTPException(status_code=404, detail="Submission not found")


def _detail(submission, storage: ObjectStorage) -> SubmissionDetail:
    filename, media_type = media_metadata(submission.object_key)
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


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=DataEnvelope[SubmissionAccepted])
def submit(
    body: SubmissionCreate,
    request: Request,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=255)],
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[ObjectStorage, Depends(get_submission_storage)],
    enqueue: Annotated[Callable[[str], object], Depends(get_submission_enqueue)],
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
            max_upload_bytes=get_settings().max_upload_bytes,
        )
    except SubmissionValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except QueueUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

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

    # Find candidate claims associated with this submission directly or via Document
    claims = []
    try:
        claims = db.scalars(
            select(Claim).where(Claim.submission_id == submission.id).order_by(Claim.created_at, Claim.id)
        ).all()
        if not claims:
            doc = db.scalar(select(Document).where(Document.submission_id == submission.id).limit(1))
            if doc is not None:
                claims = db.scalars(
                    select(Claim).where(Claim.document_id == doc.id).order_by(Claim.created_at, Claim.id)
                ).all()
    except Exception:
        claims = []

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
                c_verdict = payload.get("label") or (assessment.label if assessment else None)
                c_summary = payload.get("summary") or (assessment.summary if assessment else None)
                c_status = "published"
                rep_id = str(report.id)
            elif assessment is not None:
                c_verdict = assessment.label
                c_summary = assessment.summary
                c_status = assessment.status
                if report is not None:
                    rep_id = str(report.id)

            if primary_verdict is None and c_verdict is not None:
                primary_verdict = c_verdict
                primary_summary = c_summary
                primary_report_id = rep_id

            claim_items.append({
                "claim_id": str(claim.id),
                "claim_text": claim.claim_text,
                "verdict": c_verdict,
                "summary": c_summary,
                "status": c_status,
                "report_id": rep_id,
            })

        if primary_verdict is not None:
            # Auto-complete submission if a report has been published
            if has_published_report and current_status == SubmissionStatus.AWAITING_REVIEW:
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
        id=str(submission.id), status=current_status, result=verdict_payload
    )
    return {"data": result, "request_id": request.state.request_id}
