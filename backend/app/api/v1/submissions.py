"""Authenticated user-submission API."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_principal, get_db
from app.core.config import get_settings
from app.core.security import Principal
from app.db.models import Assessment, Claim, Report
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
    """Get the user-visible pipeline result without exposing reviewer internals."""
    try:
        submission = get_submission_for_principal(db, submission_id, principal)
    except SubmissionNotFound as exc:
        raise _not_found() from exc

    claims = db.scalars(
        select(Claim).where(Claim.submission_id == submission.id).order_by(Claim.created_at, Claim.id)
    ).all()

    result_payload = None
    status_val = SubmissionStatus(submission.status)

    if claims:
        claim_items = []
        assessed_or_published_count = 0
        primary_verdict = None
        primary_summary = None
        primary_report_id = None

        for c in claims:
            assessment = db.scalar(
                select(Assessment)
                .where(Assessment.claim_id == c.id)
                .order_by(Assessment.version.desc())
                .limit(1)
            )
            report = db.scalar(
                select(Report)
                .where(Report.claim_id == c.id)
                .order_by(Report.created_at.desc())
                .limit(1)
            )
            if assessment:
                verdict = assessment.label
                summary = assessment.summary
                is_published = bool(report and report.publication_status == "published")
                status_str = "published" if is_published else assessment.status
                if is_published or assessment.status == "approved":
                    assessed_or_published_count += 1
                if not primary_verdict:
                    primary_verdict = verdict
                    primary_summary = summary
                    if report and is_published:
                        primary_report_id = str(report.id)
                claim_items.append({
                    "claim_id": str(c.id),
                    "claim_text": c.claim_text,
                    "verdict": verdict,
                    "summary": summary,
                    "status": status_str,
                    "report_id": str(report.id) if report else None,
                })

        if claim_items and assessed_or_published_count > 0:
            status_val = SubmissionStatus.COMPLETED
            result_payload = {
                "verdict": primary_verdict,
                "label": primary_verdict,
                "summary": primary_summary or "",
                "report_id": primary_report_id,
                "report_url": f"/api/v1/reports/{primary_report_id}" if primary_report_id else None,
                "claims": claim_items,
            }

    result = SubmissionResult(
        id=str(submission.id), status=status_val, result=result_payload
    )
    return {"data": result, "request_id": request.state.request_id}
