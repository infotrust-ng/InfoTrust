"""Celery task for provider-neutral claim assessment and persistence."""

from __future__ import annotations

import os
import uuid

from sqlalchemy import select

from app.db.models import Assessment, Claim
from app.db.session import SessionLocal
from app.modules.ai.config import JEV_DEFAULT_MODEL, JEVConfig
from app.modules.ai.jev_assessment import JEVAssessmentPipeline
from app.modules.ai.providers.jev import MockJEVProvider, create_jev_provider
from app.services.claim_verification import persist_verification, verify_claim
from app.workers.celery_app import celery_app


def build_adapter() -> JEVAssessmentPipeline:
    """JEV is the only judge of claims (owner decision, 2026-12-18).

    Gemini finds and translates claims but never judges them, and it is not a
    fallback: when JEV is off, unconfigured or failing, the claim goes to a person.
    Mock output is for development only and is always routed to review.
    """
    mock = os.getenv("AI_MOCK_MODE", "false").lower() in {"1", "true", "yes"}
    if mock and os.getenv("APP_ENV", "development").lower() == "production":
        raise RuntimeError("AI_MOCK_MODE cannot be enabled in production; production must fail safely rather than serving mock assessments")
    config = JEVConfig.from_env()
    if mock:
        return JEVAssessmentPipeline(MockJEVProvider(model=config.model or JEV_DEFAULT_MODEL))
    return JEVAssessmentPipeline(create_jev_provider(config))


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
        # QA retrieval + evidence gate + grounding + one JEV decision, which the
        # deterministic checks can only send to review.
        result = verify_claim(db, claim, build_adapter())
        record = persist_verification(db, claim, result)
        output = result
        return {
            "claim_id": claim_id,
            "assessment_id": str(record.id),
            "label": output.label.value,
            "status": record.status,
        }
