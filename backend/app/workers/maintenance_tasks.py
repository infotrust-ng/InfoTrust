"""Retention cleanup for expired private submission content."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.db.models import AuditEvent, Document, Submission
from app.db.session import SessionLocal
from app.services.storage import ObjectNotFound, ObjectStorage, build_storage_from_settings
from app.workers.celery_app import celery_app


def purge_expired_private_content(
    db,
    storage: ObjectStorage,
    cutoff: datetime,
) -> dict[str, int]:
    """Delete private objects and redact retained rows after the TTL."""

    submissions = db.scalars(
        select(Submission).where(
            Submission.created_at < cutoff,
            or_(
                Submission.object_key.is_not(None),
                Submission.text_input.is_not(None),
                Submission.original_url.is_not(None),
            ),
        ).with_for_update()
    ).all()
    objects_deleted = 0
    documents_redacted = 0
    deleted_keys: set[str] = set()
    try:
        for submission in submissions:
            documents = db.scalars(select(Document).where(
                Document.submission_id == submission.id,
                Document.is_public.is_(False),
            ).with_for_update()).all()
            keys = [submission.object_key] + [document.object_key for document in documents]
            for key in keys:
                if not key or key in deleted_keys:
                    continue
                try:
                    storage.delete_object(key)
                except ObjectNotFound:
                    pass
                deleted_keys.add(key)
                objects_deleted += 1
            submission.object_key = None
            submission.text_input = None
            submission.original_url = None
            for document in documents:
                if document.text_content is not None or document.object_key is not None:
                    documents_redacted += 1
                document.text_content = None
                document.object_key = None
        db.commit()
        return {
            "submissions_redacted": len(submissions),
            "documents_redacted": documents_redacted,
            "objects_deleted": objects_deleted,
        }
    except Exception:
        db.rollback()
        raise


@celery_app.task(
    name="maintenance.private_retention",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def purge_private_uploads() -> dict[str, int]:
    settings = get_settings()
    storage = build_storage_from_settings(settings)
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.private_upload_retention_days)
    try:
        with SessionLocal() as db:
            return purge_expired_private_content(db, storage, cutoff)
    finally:
        close = getattr(storage, "close", None)
        if close is not None:
            close()


# --- stuck submission recovery -------------------------------------------------


STUCK_STATUSES = ("queued", "processing")


def requeue_stuck_submissions(
    db,
    cutoff: datetime,
    enqueue: Callable[[str], object],
    *,
    limit: int = 100,
) -> dict[str, int]:
    """Requeue submissions whose worker died before finishing.

    The normal state machine does not allow ``processing -> queued``; this is a
    deliberate recovery action, audited as ``submission.requeued_stalled``. Tasks
    are idempotent at the state-transition level, so a duplicate delivery is safe.
    """
    rows = db.scalars(
        select(Submission)
        .where(Submission.status.in_(STUCK_STATUSES), Submission.updated_at < cutoff)
        .order_by(Submission.updated_at, Submission.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    requeued = 0
    for submission in rows:
        previous = submission.status
        submission.status = "queued"
        db.add(AuditEvent(
            actor_type="system",
            event_type="submission.requeued_stalled",
            entity_type="submission",
            entity_id=submission.id,
            correlation_id=str(submission.id),
            event_payload_json={"previous_status": previous, "cutoff": cutoff.isoformat()},
        ))
        requeued += 1
    db.commit()
    # Enqueue only after the commit: a broker failure must not leave a row marked
    # queued without a message (the next sweep retries it).
    enqueued = 0
    for submission in rows:
        try:
            enqueue(str(submission.id))
            enqueued += 1
        except Exception:
            continue
    return {"requeued": requeued, "enqueued": enqueued}


@celery_app.task(
    name="maintenance.requeue_stuck",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def requeue_stuck() -> dict[str, int]:
    from app.workers.extraction_tasks import extract_submission

    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.stuck_submission_minutes)
    with SessionLocal() as db:
        return requeue_stuck_submissions(db, cutoff, extract_submission.delay)
