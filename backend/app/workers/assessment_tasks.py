"""Celery task for provider-neutral claim assessment and persistence."""

from __future__ import annotations

import os
import uuid

from sqlalchemy import func, select

from app.db.models import Assessment, Claim
from app.db.session import SessionLocal
from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig
from app.integrations.jev.adapter import JEVAdapter, JEVConfig
from app.schemas.assessment import ClaimAssessmentInput
from app.services.assessment import assess_claim, assessment_impact
from app.services.evidence import approved_assessment_context
from app.workers.celery_app import celery_app


def build_adapter():
    provider = os.getenv("ASSESSMENT_PROVIDER", "gemini").lower()
    mock = os.getenv("AI_MOCK_MODE", "true").lower() in {"1", "true", "yes"}
    if provider == "jev":
        return JEVAdapter(
            JEVConfig(
                endpoint=os.getenv("JEV_ENDPOINT", ""),
                api_key=os.getenv("JEV_API_KEY", ""),
                version=os.getenv("JEV_VERSION", "unconfigured"),
                mock_mode=mock,
            )
        )
    return GeminiAdapter(
        GeminiConfig(
            api_key=os.getenv("GEMINI_API_KEY", ""),
            model=os.getenv("GEMINI_MODEL", "gemini-unconfigured"),
            model_version=os.getenv("GEMINI_MODEL_VERSION"),
            prompt_version=os.getenv("GEMINI_PROMPT_VERSION", "assessment-v1"),
            mock_mode=mock,
        )
    )


def build_optional_jev_adapter():
    """JEV is advisory and opt-in; absence never blocks Gemini assessment."""
    enabled = os.getenv("JEV_ENABLED", "false").lower() in {"1", "true", "yes"}
    if not enabled or os.getenv("ASSESSMENT_PROVIDER", "gemini").lower() == "jev":
        return None
    endpoint = os.getenv("JEV_ENDPOINT", "")
    if not endpoint:
        return None
    mock = os.getenv("AI_MOCK_MODE", "true").lower() in {"1", "true", "yes"}
    return JEVAdapter(JEVConfig(
        endpoint=endpoint, api_key=os.getenv("JEV_API_KEY", ""),
        version=os.getenv("JEV_VERSION", "unconfigured"), mock_mode=mock,
    ))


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
        evidence = approved_assessment_context(db, identifier)
        request = ClaimAssessmentInput(
            claim_id=claim.id,
            claim_text=claim.claim_text,
            language=claim.claim_language,
            impact_level=assessment_impact(claim.claim_text, claim.topic, claim.impact_level),
            context_documents=evidence,
        )
        output = assess_claim(request, build_adapter(), build_optional_jev_adapter())
        version = (db.scalar(select(func.max(Assessment.version)).where(Assessment.claim_id == identifier)) or 0) + 1
        record = Assessment(
            claim_id=identifier,
            version=version,
            label=output.decision.value,
            confidence=output.confidence,
            summary=output.summary,
            reasoning_summary=None,
            uncertainty=output.uncertainty,
            evidence_coverage=f"{len(output.evidence_ids)}/{len(evidence)} supplied evidence items",
            model_provider=output.provider,
            model_name=output.model_name,
            model_version=output.model_version,
            prompt_version=output.prompt_version,
            jev_version=output.jev_version,
            status="awaiting_review" if output.requires_human_review else "assessed",
        )
        db.add(record)
        db.commit()
        return {
            "claim_id": claim_id,
            "assessment_id": str(record.id),
            "label": output.decision.value,
            "status": record.status,
        }
