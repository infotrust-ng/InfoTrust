"""Asynchronous submission extraction entry point."""

from __future__ import annotations

import logging
import uuid
from functools import partial

from sqlalchemy import select

from app.core.config import get_settings
from app.modules.ai import TranslationPipeline
from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.translation import GeminiTranslationProvider
from app.db.models import Assessment, Claim, Submission
from app.db.session import SessionLocal
from app.schemas.submissions import SubmissionStatus
from app.services.media_extraction import GeminiMediaProvider, extract_media_claims
from app.services.storage import build_storage_from_settings
from app.services.submission_gateway import transition_submission
from app.services.claim_pipeline import ingest_submission
from app.services.evidence import search_and_record_evidence
from app.workers.assessment_tasks import assess_claim_task
from app.workers.celery_app import celery_app


logger = logging.getLogger(__name__)


def _storage():
    return build_storage_from_settings(get_settings())


def _structured_extraction_enabled(settings) -> bool:
    """Live extraction requires an explicit switch and a separate opt-in in tests."""
    return (
        settings.ai_claim_extraction_enabled
        and not settings.ai_mock_mode
        and (settings.app_env != "test" or settings.allow_live_claim_extraction_tests)
    )


def _media_extractor():
    """Multimodal extractor, or None when no provider is configured (review only)."""
    settings = get_settings()
    if not _structured_extraction_enabled(settings):
        return None
    provider = GeminiMediaProvider(
        api_key=settings.gemini_api_key,
        model=settings.media_extraction_model,
        timeout_seconds=settings.media_extraction_timeout_seconds,
    )
    return partial(extract_media_claims, provider=provider, max_claims=settings.media_max_claims)


def _text_extractor():
    """Structured text/URL extractor (same prompt and validation as media), or None.

    None means the deterministic rule-based extractor is used.
    """
    return _media_extractor()


def _max_claims() -> int:
    return get_settings().media_max_claims


def _translation_pipeline() -> TranslationPipeline | None:
    settings = get_settings()
    if not settings.ai_text_triage_enabled or not settings.gemini_api_key.strip():
        return None
    return TranslationPipeline(GeminiTranslationProvider(GeminiConfig(
        api_key=settings.gemini_api_key, model=settings.gemini_model,
    )))


def _record_authenticity(db, submission, content: bytes) -> None:
    """Separate, deterministic provenance/metadata report. Never feeds the verdict."""
    try:
        from app.db.models import AuditEvent
        from app.services.media_authenticity import inspect_media
        from app.services.submission_gateway import media_metadata

        _, media_type = media_metadata(submission.object_key)
        report = inspect_media(content, media_type or "application/octet-stream", submission.submission_type)
        db.add(AuditEvent(
            actor_type="system", event_type="submission.authenticity", entity_type="submission",
            entity_id=submission.id, correlation_id=str(submission.id), event_payload_json=report,
        ))
        db.commit()
    except Exception as exc:  # authenticity is advisory; never block fact-checking
        db.rollback()
        logger.warning("authenticity inspection skipped submission_id=%s reason=%s", submission.id, type(exc).__name__)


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
        content: bytes | None = None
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

            if content is not None:
                _record_authenticity(db, submission, content)
                created = ingest_submission(
                    db, identifier, media_content=content, media_extractor=_media_extractor(),
                )
            else:
                created = ingest_submission(
                    db, identifier, text_extractor=_text_extractor(),
                    max_claims=_max_claims(),
                )
            content = None  # drop private bytes as soon as extraction is done
            claims = db.scalars(select(Claim).where(Claim.submission_id == identifier)).all()
            translation_pipe = _translation_pipeline() if claims else None
            for claim in claims:
                # Each claim is retrieved and assessed independently: one claim's
                # retrieval failure must not block the others.
                try:
                    search_and_record_evidence(db, claim.id, translation_pipeline=translation_pipe)
                except Exception as error:  # noqa: BLE001 - isolation boundary per claim
                    db.rollback()
                    logger.warning(
                        "evidence retrieval failed claim_id=%s reason=%s", claim.id, type(error).__name__,
                    )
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
