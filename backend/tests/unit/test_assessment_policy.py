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
from app.services.assessment import apply_assessment_policy, assess_claim, assessment_impact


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


@pytest.mark.parametrize("items,sufficient", [([], None), ([evidence(score=0.1)], False)])
def test_missing_or_unselected_evidence_is_insufficient(items, sufficient):
    claim_request = request(items).model_copy(update={"evidence_sufficient": sufficient})
    result = apply_assessment_policy(claim_request, output())
    assert result.decision == VerificationLabel.INSUFFICIENT_EVIDENCE
    assert result.requires_human_review is False


def test_low_search_rank_alone_is_not_insufficient():
    # Search rank is not relevance probability; the evidence gate decides sufficiency.
    claim_request = request([evidence(score=0.1)]).model_copy(update={"evidence_sufficient": True})
    provider = output().model_copy(update={"evidence_ids": [claim_request.context_documents[0].id]})
    assert apply_assessment_policy(claim_request, provider).decision == VerificationLabel.SUPPORTED


def test_provider_failure_requires_review():
    result = apply_assessment_policy(request([evidence()]), output(status=ProviderStatus.FALLBACK))
    assert result.decision == VerificationLabel.REVIEW_REQUIRED
    assert result.requires_human_review is True


@pytest.mark.parametrize("confidence,expected", [
    (0.64, VerificationLabel.REVIEW_REQUIRED),
    (0.65, VerificationLabel.SUPPORTED),
    (None, VerificationLabel.REVIEW_REQUIRED),
])
def test_low_or_missing_confidence_requires_review(confidence, expected):
    claim_request = request([evidence()])
    provider = output().model_copy(update={
        "confidence": confidence,
        "evidence_ids": [claim_request.context_documents[0].id],
    })
    result = apply_assessment_policy(claim_request, provider)
    assert result.decision == expected


def test_verification_label_without_citation_requires_review():
    result = apply_assessment_policy(request([evidence()]), output())
    assert result.decision == VerificationLabel.REVIEW_REQUIRED


@pytest.mark.parametrize("text,topic", [
    ("The election results changed overnight.", None),
    ("Polling unit 18 was cancelled yesterday.", None),
    ("Armed attackers killed voters near the ballot box.", None),
    ("A routine update was published.", "results"),
])
def test_high_impact_electoral_content_requires_review(text, topic):
    impact = assessment_impact(text, topic, "medium")
    assert impact == "high"
    claim_request = ClaimAssessmentInput(
        claim_id=uuid.uuid4(), claim_text=text, context_documents=[evidence()], impact_level=impact,
    )
    assert apply_assessment_policy(claim_request, output()).decision == VerificationLabel.REVIEW_REQUIRED


def test_mock_output_requires_review():
    assert apply_assessment_policy(request([evidence()]), output(status=ProviderStatus.MOCK)).decision == VerificationLabel.REVIEW_REQUIRED


def test_optional_jev_failure_does_not_block_primary_assessment():
    claim_request = request([evidence()])

    class Primary:
        provider = "gemini"

        def assess(self, _):
            return output().model_copy(update={"evidence_ids": [claim_request.context_documents[0].id]})

    class FailingJEV:
        provider = "jev"

        def assess(self, _):
            raise RuntimeError("unavailable")

    result = assess_claim(claim_request, Primary(), FailingJEV())
    assert result.decision == VerificationLabel.SUPPORTED


def test_optional_jev_disagreement_requires_review():
    claim_request = request([evidence()])

    class Primary:
        provider = "gemini"

        def assess(self, _):
            return output().model_copy(update={"evidence_ids": [claim_request.context_documents[0].id]})

    class JEV:
        provider = "jev"

        def assess(self, _):
            return output(decision=VerificationLabel.CONTRADICTED).model_copy(
                update={"provider": "jev", "jev_version": "v1",
                        "evidence_ids": [claim_request.context_documents[0].id]}
            )

    result = assess_claim(claim_request, Primary(), JEV())
    assert result.decision == VerificationLabel.REVIEW_REQUIRED
    assert result.jev_version == "v1"


def test_primary_provider_exception_routes_to_review():
    class Broken:
        provider = "gemini"

        def assess(self, _):
            raise RuntimeError("provider failed")

    result = assess_claim(request([evidence()]), Broken())
    assert result.decision == VerificationLabel.REVIEW_REQUIRED
    assert result.provider_status == ProviderStatus.FALLBACK


def test_fixed_label_enum_rejects_provider_invention():
    with pytest.raises(ValidationError):
        output().model_copy(update={"decision": "PROBABLY_TRUE"}).model_validate(
            {**output().model_dump(), "decision": "PROBABLY_TRUE"}
        )
