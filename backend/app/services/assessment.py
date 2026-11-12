"""Deterministic safety policy over provider-neutral assessments."""

from __future__ import annotations

from typing import Protocol

from app.schemas.assessment import (
    ClaimAssessmentInput,
    ClaimAssessmentOutput,
    EvidenceDirection,
    ProviderStatus,
)
from app.schemas.common import VerificationLabel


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
    weak = not request.context_documents or all(
        item.relevance_score is None or item.relevance_score < 0.5
        for item in request.context_documents
    )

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
            VerificationLabel.UNVERIFIED,
            "The claim remains unverified because automated assessment failed.",
            provider_output.uncertainty or "Provider unavailable or invalid output.",
        )
    if weak:
        return _policy_output(
            provider_output,
            VerificationLabel.INSUFFICIENT_EVIDENCE,
            "There is insufficient relevant evidence for an assessment.",
            "No evidence met the minimum relevance threshold.",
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
) -> ClaimAssessmentOutput:
    """Run an adapter and enforce deterministic backend policy."""
    return apply_assessment_policy(request, adapter.assess(request))
