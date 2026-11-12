import uuid

import pytest
from pydantic import ValidationError

from app.schemas.assessment import (
    ClaimAssessmentInput,
    ClaimAssessmentOutput,
    EvidenceContext,
    ProviderStatus,
)
from app.schemas.common import VerificationLabel
from app.services.assessment import apply_assessment_policy


def evidence(direction="supports", score=0.9):
    return EvidenceContext(
        id=uuid.uuid4(),
        excerpt="Official published evidence",
        publisher="INEC",
        url="https://example.org/evidence",
        direction=direction,
        relevance_score=score,
    )


def request(items, impact="medium"):
    return ClaimAssessmentInput(
        claim_id=uuid.uuid4(),
        claim_text="A supplied electoral claim",
        context_documents=items,
        impact_level=impact,
    )


def output(decision=VerificationLabel.SUPPORTED, status=ProviderStatus.SUCCESS):
    return ClaimAssessmentOutput(
        decision=decision,
        summary="Provider summary",
        evidence_ids=[],
        requires_human_review=False,
        confidence=0.9,
        provider="test",
        model_name="model",
        prompt_version="v1",
        provider_status=status,
    )


@pytest.mark.parametrize("impact", ["high", "critical"])
def test_high_impact_is_always_review_required(impact):
    result = apply_assessment_policy(request([evidence()], impact), output())
    assert result.decision == VerificationLabel.REVIEW_REQUIRED
    assert result.requires_human_review is True
    assert result.confidence is None


def test_conflicting_evidence_is_review_required():
    result = apply_assessment_policy(request([evidence("supports"), evidence("contradicts")]), output())
    assert result.decision == VerificationLabel.REVIEW_REQUIRED
    assert "conflicts" in result.summary


@pytest.mark.parametrize("items", [[], [evidence(score=0.1)]])
def test_missing_or_weak_evidence_is_insufficient(items):
    result = apply_assessment_policy(request(items), output())
    assert result.decision == VerificationLabel.INSUFFICIENT_EVIDENCE
    assert result.requires_human_review is False


def test_provider_failure_remains_unverified():
    result = apply_assessment_policy(request([evidence()]), output(status=ProviderStatus.FALLBACK))
    assert result.decision == VerificationLabel.UNVERIFIED
    assert result.requires_human_review is True


def test_fixed_label_enum_rejects_provider_invention():
    with pytest.raises(ValidationError):
        output().model_copy(update={"decision": "PROBABLY_TRUE"}).model_validate(
            {**output().model_dump(), "decision": "PROBABLY_TRUE"}
        )
