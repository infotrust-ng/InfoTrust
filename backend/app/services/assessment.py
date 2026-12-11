"""Deterministic safety policy over provider-neutral assessments."""

from __future__ import annotations

import logging
import re
from typing import Protocol

from app.schemas.assessment import (
    ClaimAssessmentInput,
    ClaimAssessmentOutput,
    EvidenceDirection,
    ProviderStatus,
)
from app.schemas.common import VerificationLabel

logger = logging.getLogger(__name__)
_HIGH_IMPACT_TOPICS = frozenset({"results", "electoral_security"})
_POLLING_CANCELLATION = re.compile(
    r"\b(?:polling\s+(?:unit|station)|voting\s+centre)\b.{0,80}\b(?:cancelled|canceled|cancellation|voided)\b|"
    r"\b(?:cancelled|canceled|cancellation|voided)\b.{0,80}\b(?:polling\s+(?:unit|station)|voting\s+centre)\b",
    re.IGNORECASE,
)
_VIOLENCE = re.compile(r"\b(?:violence|violent|attack|attacked|killed|shooting|armed\s+assault)\b", re.IGNORECASE)
_RESULTS = re.compile(r"\b(?:result|results|tally|vote\s+count|winner)\b", re.IGNORECASE)
_ELECTION = re.compile(r"\b(?:election|polling|voting|voter|voters|ballot|candidate|inec)\b", re.IGNORECASE)


def assessment_impact(claim_text: str, topic: str | None, recorded: str | None) -> str:
    """Raise critical electoral allegations to review even when triage marked medium."""
    if recorded in {"high", "critical"}:
        return recorded
    topics = {part.strip().casefold() for part in (topic or "").split(",")}
    if topics & _HIGH_IMPACT_TOPICS or _POLLING_CANCELLATION.search(claim_text):
        return "high"
    if _RESULTS.search(claim_text) and _ELECTION.search(claim_text):
        return "high"
    if _VIOLENCE.search(claim_text) and _ELECTION.search(claim_text):
        return "high"
    return recorded if recorded in {"low", "medium"} else "medium"


def _provider_failure(adapter: AssessmentAdapter) -> ClaimAssessmentOutput:
    return ClaimAssessmentOutput(
        decision=VerificationLabel.REVIEW_REQUIRED,
        summary="Automated assessment unavailable; human review is required.",
        uncertainty="Provider unavailable or returned an invalid assessment.",
        evidence_ids=[], requires_human_review=True, confidence=None,
        provider=getattr(adapter, "provider", "unknown"),
        model_name="unavailable", prompt_version="assessment-v1",
        provider_status=ProviderStatus.FALLBACK,
    )

class AssessmentAdapter(Protocol):
    provider: str

    def assess(self, request: ClaimAssessmentInput) -> ClaimAssessmentOutput: ...


def _policy_output(
    source: ClaimAssessmentOutput,
    decision: VerificationLabel,
    summary: str,
    uncertainty: str,
) -> ClaimAssessmentOutput:
    return source.model_copy(
        update={
            "decision": decision,
            "summary": summary,
            "uncertainty": uncertainty,
            "requires_human_review": decision
            in {VerificationLabel.REVIEW_REQUIRED, VerificationLabel.UNVERIFIED},
            "confidence": None if decision != source.decision else source.confidence,
        }
    )


def apply_assessment_policy(
    request: ClaimAssessmentInput,
    provider_output: ClaimAssessmentOutput,
) -> ClaimAssessmentOutput:
    """Apply publication-safe routing rules that providers cannot override."""
    directions = {item.direction for item in request.context_documents}
    conflicting = {
        EvidenceDirection.SUPPORTS,
        EvidenceDirection.CONTRADICTS,
    } <= directions
    # Sufficiency comes from the deterministic evidence gate (selection), not
    # from search rank: ts_rank_cd values are unbounded/small and are not a
    # relevance probability, so a fixed 0.5 cut-off rejected nearly all evidence.
    weak = not request.context_documents or request.evidence_sufficient is False

    if request.impact_level in {"high", "critical"}:
        return _policy_output(
            provider_output,
            VerificationLabel.REVIEW_REQUIRED,
            "High-impact electoral claims require human review.",
            "Automated output is advisory only for high-impact claims.",
        )
    if conflicting:
        return _policy_output(
            provider_output,
            VerificationLabel.REVIEW_REQUIRED,
            "Material supplied evidence conflicts and requires human review.",
            "Both supporting and contradicting evidence are present.",
        )
    if provider_output.provider_status == ProviderStatus.FALLBACK:
        return _policy_output(
            provider_output,
            VerificationLabel.REVIEW_REQUIRED,
            "Automated assessment failed and requires human review.",
            provider_output.uncertainty or "Provider unavailable or invalid output.",
        )
    if provider_output.provider_status == ProviderStatus.MOCK:
        return _policy_output(
            provider_output, VerificationLabel.REVIEW_REQUIRED,
            "Mock assessment requires human review.",
            "No live evidence assessment was performed.",
        )
    if provider_output.confidence is None or provider_output.confidence < 0.65:
        return _policy_output(
            provider_output, VerificationLabel.REVIEW_REQUIRED,
            "Assessment confidence is too low for automated routing.",
            "Provider confidence is missing or below 0.65.",
        )
    if weak:
        return _policy_output(
            provider_output,
            VerificationLabel.INSUFFICIENT_EVIDENCE,
            "There is insufficient relevant evidence for an assessment.",
            "No eligible evidence was selected for this claim.",
        )
    if provider_output.decision in {
        VerificationLabel.SUPPORTED, VerificationLabel.CONTRADICTED,
        VerificationLabel.PARTIALLY_SUPPORTED, VerificationLabel.MISLEADING_CONTEXT,
        VerificationLabel.OUTDATED,
    } and not provider_output.evidence_ids:
        return _policy_output(
            provider_output, VerificationLabel.REVIEW_REQUIRED,
            "The assessment did not cite supplied evidence and requires human review.",
            "No evidence IDs were cited for the proposed verification label.",
        )
    if provider_output.requires_human_review:
        return _policy_output(
            provider_output,
            VerificationLabel.REVIEW_REQUIRED,
            provider_output.summary,
            provider_output.uncertainty or "The provider requested human review.",
        )
    return provider_output


def assess_claim(
    request: ClaimAssessmentInput,
    adapter: AssessmentAdapter,
    jev_adapter: AssessmentAdapter | None = None,
) -> ClaimAssessmentOutput:
    """Run an adapter and enforce deterministic backend policy."""
    try:
        primary = ClaimAssessmentOutput.model_validate(adapter.assess(request))
        allowed = {item.id for item in request.context_documents}
        if not set(primary.evidence_ids) <= allowed:
            raise ValueError("assessment referenced evidence outside supplied context")
    except Exception as error:
        logger.warning("assessment provider failed: %s", type(error).__name__)
        primary = _provider_failure(adapter)
    result = apply_assessment_policy(request, primary)
    if result.provider_status != ProviderStatus.SUCCESS:
        return result
    return apply_jev_advisory(request, result, primary.decision, jev_adapter)


def apply_jev_advisory(
    request: ClaimAssessmentInput,
    result: ClaimAssessmentOutput,
    primary_decision: VerificationLabel,
    jev_adapter: AssessmentAdapter | None,
) -> ClaimAssessmentOutput:
    """Optional, advisory JEV: failure is ignored, disagreement routes to review."""
    if jev_adapter is None:
        return result
    try:
        jev = ClaimAssessmentOutput.model_validate(jev_adapter.assess(request))
        allowed = {item.id for item in request.context_documents}
        if not set(jev.evidence_ids) <= allowed:
            raise ValueError("JEV referenced evidence outside supplied context")
    except Exception as error:
        logger.warning("optional JEV failed: %s", type(error).__name__)
        return result
    if jev.provider_status != ProviderStatus.SUCCESS:
        return result
    if jev.decision != primary_decision:
        return _policy_output(
            result, VerificationLabel.REVIEW_REQUIRED,
            "Assessment providers disagree and require human review.",
            "Gemini and JEV returned different labels.",
        ).model_copy(update={"jev_version": jev.jev_version})
    return result.model_copy(update={"jev_version": jev.jev_version})
