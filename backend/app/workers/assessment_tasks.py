"""Celery task for provider-neutral claim assessment and persistence."""

from __future__ import annotations

import os
import uuid

from sqlalchemy import select

from app.db.models import Assessment, Claim
from app.db.session import SessionLocal
from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig
from app.modules.ai.config import JEV_DEFAULT_MODEL, JEVConfig
from app.modules.ai.jev_assessment import JEVAssessmentPipeline
from app.modules.ai.providers.jev import MockJEVProvider, create_jev_provider
from app.services.claim_verification import persist_verification, verify_claim
from app.workers.celery_app import celery_app


def build_adapter():
    app_env = os.getenv("APP_ENV", "development").lower()
    provider = os.getenv("ASSESSMENT_PROVIDER", "gemini").lower()
    mock = os.getenv("AI_MOCK_MODE", "false").lower() in {"1", "true", "yes"}
    jev_enabled = os.getenv("JEV_ENABLED", "false").lower() in {"1", "true", "yes"}

    if app_env == "production" and mock:
        raise RuntimeError("AI_MOCK_MODE cannot be enabled in production; production must fail safely rather than serving mock assessments")

    if provider == "jev":
        if not jev_enabled:
            raise RuntimeError("ASSESSMENT_PROVIDER cannot be 'jev' when JEV_ENABLED is false; JEV must remain disabled until approved and live-tested")
        return _build_jev_pipeline(mock)

    return GeminiAdapter(
        GeminiConfig(
            api_key=os.getenv("GEMINI_API_KEY", ""),
            model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            model_version=os.getenv("GEMINI_MODEL_VERSION"),
            prompt_version=os.getenv("GEMINI_PROMPT_VERSION", "assessment-v1"),
            mock_mode=mock,
            fallback_on_error=True,
        )
    )


def _build_jev_pipeline(mock: bool) -> JEVAssessmentPipeline:
    """Build the single authoritative System One pipeline.

    A disabled or unconfigured JEV yields a typed unavailable result (human
    review required), never a synthesised verdict. Mock output is dev-only and
    always labelled ``[MOCK]`` and routed to review.
    """
    config = JEVConfig.from_env()
    if mock:
        return JEVAssessmentPipeline(MockJEVProvider(model=config.model or JEV_DEFAULT_MODEL))
    return JEVAssessmentPipeline(create_jev_provider(config))


def build_optional_jev_adapter():
    """JEV is advisory and opt-in; absence never blocks Gemini assessment."""
    enabled = os.getenv("JEV_ENABLED", "false").lower() in {"1", "true", "yes"}
    if not enabled or os.getenv("ASSESSMENT_PROVIDER", "gemini").lower() == "jev":
        return None
    config = JEVConfig.from_env()
    if not config.has_credentials:
        return None
    app_env = os.getenv("APP_ENV", "development").lower()
    mock = os.getenv("AI_MOCK_MODE", "false").lower() in {"1", "true", "yes"}
    if app_env == "production" and mock:
        raise RuntimeError("AI_MOCK_MODE cannot be enabled in production; production must fail safely rather than serving mock assessments")
    return _build_jev_pipeline(mock)


@celery_app.task(
    name="assessments.run",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def assess_claim_task(claim_id: str) -> dict[str, object]:
    identifier = uuid.UUID(claim_id)
    with SessionLocal() as db:
        claim = db.get(Claim, identifier)
        if claim is None:
            return {"claim_id": claim_id, "status": "not_found"}
        existing = db.scalar(
            select(Assessment).where(Assessment.claim_id == identifier)
            .order_by(Assessment.version.desc()).limit(1)
        )
        if existing is not None:
            return {
                "claim_id": claim_id,
                "assessment_id": str(existing.id),
                "label": existing.label,
                "status": existing.status,
            }
        # assessment-v2: QA retrieval + evidence gate + grounding + one structured
        # judgement, with deterministic validators deciding the label.
        result = verify_claim(db, claim, build_adapter(), build_optional_jev_adapter())
        record = persist_verification(db, claim, result)
        output = result
        return {
            "claim_id": claim_id,
            "assessment_id": str(record.id),
            "label": output.label.value,
            "status": record.status,
        }
