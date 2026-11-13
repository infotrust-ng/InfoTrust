"""Retention cleanup for expired private submission content."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.db.models import Document, Submission
from app.db.session import SessionLocal
from app.services.storage import ObjectNotFound, ObjectStorage, StorageSettings, build_storage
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
    storage = build_storage(StorageSettings(
        endpoint_url=settings.s3_endpoint_url,
        bucket=settings.s3_bucket,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
    ))
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.private_upload_retention_days)
    try:
        with SessionLocal() as db:
            return purge_expired_private_content(db, storage, cutoff)
    finally:
        close = getattr(storage, "close", None)
        if close is not None:
            close()
