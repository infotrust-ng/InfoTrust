"""Asynchronous submission extraction entry point."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.config import get_settings
from app.modules.ai import TextPipeline, TranslationPipeline
from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.gemini import GeminiProvider
from app.modules.ai.providers.translation import GeminiTranslationProvider
from app.db.models import Assessment, Claim, Submission
from app.db.session import SessionLocal
from app.schemas.submissions import SubmissionStatus
from app.services.storage import StorageSettings, build_storage
from app.services.submission_gateway import transition_submission
from app.services.claim_pipeline import ingest_submission
from app.services.evidence import search_and_record_evidence
from app.workers.assessment_tasks import assess_claim_task
from app.workers.celery_app import celery_app


def _storage():
    settings = get_settings()
    return build_storage(
        StorageSettings(
            endpoint_url=settings.s3_endpoint_url,
            bucket=settings.s3_bucket,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
        )
    )


def _triage_pipeline() -> TextPipeline | None:
    settings = get_settings()
    if not settings.ai_text_triage_enabled or not settings.gemini_api_key.strip():
        return None
    return TextPipeline(GeminiProvider(GeminiConfig(
        api_key=settings.gemini_api_key, model=settings.gemini_model,
    )))


def _translation_pipeline() -> TranslationPipeline | None:
    settings = get_settings()
    if not settings.ai_text_triage_enabled or not settings.gemini_api_key.strip():
        return None
    return TranslationPipeline(GeminiTranslationProvider(GeminiConfig(
        api_key=settings.gemini_api_key, model=settings.gemini_model,
    )))


@celery_app.task(
    name="submissions.extract",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def extract_submission(self, submission_id: str) -> dict[str, object]:
    """Create traceable candidates and evidence before review handoff."""
    identifier = uuid.UUID(submission_id)
    with SessionLocal() as db:
        submission = db.get(Submission, identifier)
        if submission is None:
            return {"id": submission_id, "status": "not_found"}

        current = SubmissionStatus(submission.status)
        if current in {
            SubmissionStatus.REJECTED,
            SubmissionStatus.AWAITING_REVIEW,
            SubmissionStatus.COMPLETED,
        }:
            return {"id": submission_id, "status": current.value}
        if current == SubmissionStatus.FAILED:
            transition_submission(submission, SubmissionStatus.QUEUED)
            current = SubmissionStatus.QUEUED
        if current == SubmissionStatus.QUEUED:
            transition_submission(submission, SubmissionStatus.PROCESSING)
            db.commit()

        storage = None
        try:
            if submission.object_key:
                storage = _storage()
                content = storage.get_object(submission.object_key)
                input_size = len(content)
            elif submission.text_input is not None:
                input_size = len(submission.text_input.encode("utf-8"))
            else:
                # URL fetching is kept behind the crawler's SSRF-safe fetcher;
                # this task passes only the already validated canonical URL.
                input_size = len((submission.original_url or "").encode("utf-8"))

            created = ingest_submission(db, identifier, pipeline=_triage_pipeline())
            claims = db.scalars(select(Claim).where(Claim.submission_id == identifier)).all()
            translation_pipe = _translation_pipeline()
            for claim in claims:
                search_and_record_evidence(db, claim.id, translation_pipeline=translation_pipe)
                assessed = db.scalar(select(Assessment.id).where(Assessment.claim_id == claim.id).limit(1))
                if assessed is None:
                    assess_claim_task.delay(str(claim.id))
            transition_submission(submission, SubmissionStatus.AWAITING_REVIEW)
            db.commit()
            return {
                "id": submission_id,
                "status": SubmissionStatus.AWAITING_REVIEW.value,
                "input_size": input_size,
                "candidate_claims": len(claims),
                "new_candidate_claims": len(created),
            }
        except Exception:
            db.rollback()
            failed = db.get(Submission, identifier)
            if failed is not None and failed.status in {
                SubmissionStatus.QUEUED.value,
                SubmissionStatus.PROCESSING.value,
            }:
                failed.status = SubmissionStatus.FAILED.value
                db.commit()
            raise
        finally:
            close = getattr(storage, "close", None)
            if close is not None:
                close()
