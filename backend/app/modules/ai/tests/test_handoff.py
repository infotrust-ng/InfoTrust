"""Unit tests for AI-to-backend handoff contracts, boundary conditions, and escalation logic."""

import warnings
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr

from app.modules.ai import (
    ClaimTranslationHandoff,
    ReviewEscalationReason,
    TriageReviewEscalation,
    evaluate_triage_escalation,
)
from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.translation import MockTranslationProvider
from app.modules.ai.schemas import (
    Claim,
    Language,
    Metadata,
    ModelTriage,
    Relevance,
    TriageResult,
)
from app.modules.ai.translation import TranslationPipeline


def _build_triage_result(
    *,
    content_id: UUID | None = None,
    text: str = "INEC completed collation in Ikeja.",
    primary_lang: str = "en",
    lang_confidence: float = 0.95,
    lang_uncertain: bool = False,
    topics: list[str] | None = None,
    relevant: bool | None = True,
    claims: list[Claim] | None = None,
    uncertainties: list[str] | None = None,
    abstained: bool = False,
    review_reasons: list[str] | None = None,
) -> TriageResult:
    cid = content_id or uuid4()
    if topics is None:
        topics = ["polling_procedure"]
    if claims is None:
        claims = [
            Claim(
                text="INEC completed collation in Ikeja.",
                original_quote="INEC completed collation in Ikeja.",
                start=0,
                end=33,
                attribution=None,
                kind="factual",
                requires_verification=True,
            )
        ]

    return TriageResult(
        content_id=cid,
        original_text=text,
        triage=ModelTriage(
            language=Language(
                primary=primary_lang,
                languages=[primary_lang],
                mixed=False,
                confidence=lang_confidence,
                uncertain=lang_uncertain,
            ),
            claims=claims,
            relevance=Relevance(
                relevant=relevant,
                topics=topics,
                rationale="Standard relevance rationale",
            ),
            uncertainties=uncertainties or [],
            abstained=abstained,
        ),
        metadata=Metadata(
            provider="test-mock",
            model="test-model",
            model_version=None,
            prompt_version="v1",
            mock=True,
            elapsed_ms=10.0,
        ),
        review_reasons=review_reasons or ["triage_only"],
    )


def test_standard_factual_claims_proceed_to_evidence():
    result = _build_triage_result()
    escalation = evaluate_triage_escalation(result)

    assert isinstance(escalation, TriageReviewEscalation)
    assert escalation.should_escalate is False
    assert escalation.suggested_action == "proceed_to_evidence"
    assert escalation.severity == "low"
    assert escalation.factual_claims_count == 1
    assert escalation.is_abstained is False
    assert escalation.unextracted_submission_review is False


def test_abstained_triage_triggers_unextracted_submission_review():
    """Verify that model abstention triggers unextracted review rather than dropping or fabricating claims."""
    result = _build_triage_result(
        abstained=True,
        claims=[],
        relevant=True,
        topics=["process_allegation"],
    )
    escalation = evaluate_triage_escalation(result)

    assert escalation.should_escalate is True
    assert ReviewEscalationReason.ABSTENTION in escalation.reasons
    assert escalation.severity in ("high", "critical")
    assert escalation.suggested_action == "queue_manual_inspection"
    assert escalation.unextracted_submission_review is True
    assert "abstained" in escalation.escalation_summary.lower()


def test_high_impact_electoral_topics_trigger_escalation():
    """Verify sensitive election topics (e.g. results, security) require human review escalation."""
    for topic in ("results", "electoral_security", "process_allegation", "scam", "impersonation"):
        result = _build_triage_result(topics=[topic])
        escalation = evaluate_triage_escalation(result)

        assert escalation.should_escalate is True
        assert ReviewEscalationReason.HIGH_IMPACT_TOPIC in escalation.reasons
        assert escalation.has_high_impact_topic is True
        assert escalation.severity in ("high", "critical")
        assert escalation.suggested_action == "queue_manual_inspection"


def test_uncertain_language_triggers_inspection():
    """Inputs with low language confidence or uncertain marks must be flagged."""
    result = _build_triage_result(
        primary_lang="ha",
        lang_confidence=0.65,
        lang_uncertain=True,
    )
    escalation = evaluate_triage_escalation(result)

    assert escalation.should_escalate is True
    assert ReviewEscalationReason.UNCERTAIN_LANGUAGE in escalation.reasons
    assert ReviewEscalationReason.LOW_CONFIDENCE in escalation.reasons
    assert escalation.suggested_action == "queue_manual_inspection"


def test_uncertain_relevance_none_escalates_safely():
    """When relevance is None (model could not determine relevance), it must not drop safely."""
    result = _build_triage_result(
        relevant=None,
        topics=["unknown"],
        claims=[],
    )
    escalation = evaluate_triage_escalation(result)

    assert escalation.should_escalate is True
    assert ReviewEscalationReason.UNCERTAIN_RELEVANCE in escalation.reasons
    assert escalation.suggested_action == "queue_manual_inspection"
    assert escalation.unextracted_submission_review is True


def test_model_reported_uncertainties_triggers_escalation():
    """When the model explicitly reports uncertainties in triage, escalate to review."""
    result = _build_triage_result(
        uncertainties=["Ambiguous date mentioned in statement"],
    )
    escalation = evaluate_triage_escalation(result)

    assert ReviewEscalationReason.MODEL_UNCERTAINTY in escalation.reasons
    assert "uncertainty item" in escalation.escalation_summary.lower()


def test_claim_span_mismatch_in_review_reasons_triggers_escalation():
    """When claim offsets failed upstream validation, flag as span mismatch."""
    result = _build_triage_result(
        review_reasons=["triage_only", "claim_span_mismatch"],
    )
    escalation = evaluate_triage_escalation(result)

    assert ReviewEscalationReason.CLAIM_SPAN_MISMATCH in escalation.reasons


def test_relevant_content_without_factual_claims_escalates():
    """Relevant content that yields no factual claims shouldn't be silently forgotten."""
    result = _build_triage_result(
        claims=[],
        relevant=True,
        topics=["polling_procedure"],
    )
    escalation = evaluate_triage_escalation(result)

    assert escalation.should_escalate is True
    assert ReviewEscalationReason.NO_FACTUAL_CLAIMS in escalation.reasons
    assert escalation.suggested_action == "queue_manual_inspection"
    assert escalation.unextracted_submission_review is True


def test_irrelevant_clean_content_drops_safely():
    result = _build_triage_result(
        claims=[],
        relevant=False,
        topics=["unrelated"],
    )
    escalation = evaluate_triage_escalation(result)

    assert escalation.should_escalate is False
    assert escalation.suggested_action == "drop_safely"
    assert escalation.severity == "low"
    assert escalation.unextracted_submission_review is False


def test_gemini_config_model_retirement_checks():
    retired_config = GeminiConfig(
        api_key=SecretStr("test-key"),
        model="gemini-1.5-pro",
    )
    assert retired_config.is_retired is True

    with pytest.deprecated_call():
        retired_config.check_deprecation()

    active_config = GeminiConfig(
        api_key=SecretStr("test-key"),
        model="custom-candidate-model-id",
    )
    assert active_config.is_retired is False
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        active_config.check_deprecation()


def test_claim_translation_handoff_multilingual_success():
    """Test claim translation handoff verifying literal check boundary and human review requirement."""
    claim_id = uuid4()
    original_hausa = "INEC ta kammala zabe a jihar Kano 2026."
    translated_en = "INEC has completed election in Kano state 2026."
    provider = MockTranslationProvider({
        (original_hausa, "ha", "en"): {
            "source_language": "ha",
            "target_language": "en",
            "translated_text": translated_en,
            "confidence": 0.95,
            "uncertain": False,
            "ambiguity_flags": [],
            "preservation": {
                "names": "preserved",
                "locations": "preserved",
                "dates": "preserved",
                "numbers": "preserved",
                "negation": "preserved",
                "attribution": "preserved",
                "modality": "preserved",
                "no_added_information": "preserved",
            },
            "abstained": False,
        }
    })
    pipeline = TranslationPipeline(provider=provider)

    handoff = pipeline.translate_claim(
        claim_id=claim_id,
        original_text=original_hausa,
        source_language="ha",
        target_language="en",
        protected_spans=["INEC", "Kano"],
    )

    assert isinstance(handoff, ClaimTranslationHandoff)
    assert handoff.claim_id == claim_id
    assert handoff.original_text == original_hausa
    assert handoff.source_language == "ha"
    assert handoff.target_language == "en"
    assert handoff.translated_text == translated_en
    assert handoff.confidence == 0.95
    assert handoff.literal_checks_passed is True
    assert handoff.literal_failures == []
    assert handoff.model_preservation_report is not None
    assert handoff.model_preservation_report.names == "preserved"
    # Mandatory invariant: string matching does not guarantee semantic preservation!
    assert handoff.semantic_preservation_guaranteed is False
    assert handoff.requires_human_review is True


def test_claim_translation_literal_preservation_failure():
    """Test when literal checks fail (e.g. number altered in translation)."""
    claim_id = uuid4()
    original_yoruba = "Awon osise 150 de si ibi idibo."
    # The translation omitted the number 150
    bad_translation = "The workers arrived at the polling unit."
    provider = MockTranslationProvider({
        (original_yoruba, "yo", "en"): {
            "source_language": "yo",
            "target_language": "en",
            "translated_text": bad_translation,
            "confidence": 0.85,
            "uncertain": True,
            "ambiguity_flags": ["ambiguous_expression"],
            "preservation": {
                "names": "preserved",
                "locations": "preserved",
                "dates": "preserved",
                "numbers": "failed",
                "negation": "preserved",
                "attribution": "preserved",
                "modality": "preserved",
                "no_added_information": "preserved",
            },
            "abstained": False,
        }
    })
    pipeline = TranslationPipeline(provider=provider)

    handoff = pipeline.translate_claim(
        claim_id=claim_id,
        original_text=original_yoruba,
        source_language="yo",
        target_language="en",
    )

    # When preservation fails, pipeline flags the failure and withholds unverified translated text
    assert handoff.literal_checks_passed is False
    assert handoff.is_uncertain is True
    assert "numeric_literals_changed" in handoff.literal_failures or "model_numbers" in handoff.literal_failures
    assert handoff.semantic_preservation_guaranteed is False
    assert handoff.requires_human_review is True
