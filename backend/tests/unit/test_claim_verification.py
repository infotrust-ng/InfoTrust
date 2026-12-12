"""Deterministic validators of claim verification (assessment-v2)."""

import json
import uuid
from datetime import datetime, timezone

import httpx
import pytest

from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig
from app.modules.ai.qa_schemas import QAEvidence
from app.schemas.assessment import (
    ClaimJudgementInput,
    EvidenceStance,
    JudgementPassage,
    PassageJudgement,
    ProviderJudgement,
    ProviderStatus,
    VerdictCategory,
)
from app.schemas.common import VerificationLabel
from app.services.claim_verification import (
    Grounding,
    decide,
    dates_in,
    ground,
    is_negated,
    not_fact_checkable,
    numbers_in,
    quote_is_verbatim,
    statement_in_text,
    validate_judgement,
)
from app.services.evidence_gate import EvidenceDecision, EvidenceSelection
from app.services.query_analysis import analyze_question

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
SCHEDULE = ("INEC has fixed Saturday, 20 February 2027 for the presidential and National Assembly "
            "elections. Governorship elections will hold on 6 March 2027.")


def evidence(text=SCHEDULE, **extra):
    return QAEvidence(
        evidence_id=uuid.uuid4(), kind="official_source", review_status="approved_source",
        publisher="INEC", url="https://inecnigeria.org/doc", excerpt=text, retrieved_at=NOW,
        source_type="official", source_authority="primary_official", title="Timetable", **extra,
    )


def judged(items, verdict, confidence=0.9, explanation="Per the passage."):
    return ProviderJudgement(
        passages=[PassageJudgement(evidence_id=e.evidence_id, stance=stance, quote=quote) for e, stance, quote in items],
        verdict=verdict, explanation=explanation, confidence=confidence,
    )


def run(items, verdict, *, selected=None, grounding=Grounding(), negated=False, dates=(), numbers=(),
        confidence=0.9):
    selected = selected or list(dict.fromkeys(e for e, _, _ in items))
    judgement = judged(items, verdict, confidence)
    validated = validate_judgement(judgement, selected)
    return decide(judgement=judgement, validated=validated, grounding=grounding, negated=negated,
                  asserted_dates=set(dates), asserted_numbers=set(numbers)), validated


QUOTE = "INEC has fixed Saturday, 20 February 2027 for the presidential and National Assembly elections."


def test_quote_must_be_verbatim_in_its_own_passage():
    assert quote_is_verbatim(QUOTE, SCHEDULE)
    assert quote_is_verbatim("INEC  has fixed\nSaturday, 20 February 2027", SCHEDULE)  # whitespace only
    assert not quote_is_verbatim("INEC has fixed Saturday, 13 March 2027 for the presidential", SCHEDULE)
    assert not quote_is_verbatim("INEC has fixed … elections", SCHEDULE)
    assert not quote_is_verbatim("INEC", SCHEDULE)  # too short to justify a stance


def test_fabricated_quote_is_rejected_and_cannot_support():
    item = evidence()
    decision, validated = run([(item, "supports", "INEC confirmed the election date is 20 February 2027.")],
                              "supported", dates=["2027-02-20"])
    assert validated.quotes_rejected == 1 and validated.quotes_verified == 0
    assert validated.passages[0].stance == EvidenceStance.CONTEXT
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert "unsupported_verdict" in decision.reasons


def test_quote_from_another_passage_is_rejected():
    first, second = evidence(), evidence("Collection of PVCs ends on 1 February 2027 at all INEC offices.")
    judgement = judged([(second, "supports", QUOTE)], "supported")
    validated = validate_judgement(judgement, [first, second])
    assert validated.quotes_rejected == 1


def test_cited_id_outside_selected_set_routes_to_review():
    item, outsider = evidence(), evidence()
    judgement = judged([(outsider, "supports", QUOTE)], "supported")
    validated = validate_judgement(judgement, [item])
    assert validated.out_of_set
    decision = decide(judgement=judgement, validated=validated, grounding=Grounding(), negated=False,
                      asserted_dates=set(), asserted_numbers=set())
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.reasons == ["invalid_citation"]


def test_supported_with_verified_matching_quote():
    decision, validated = run([(evidence(), "supports", QUOTE)], "supported", dates=["2027-02-20"])
    assert validated.quotes_verified == 1
    assert decision.label == VerificationLabel.SUPPORTED
    assert decision.category == VerdictCategory.SUPPORTED


def test_contradiction_without_quote_or_grounding_routes_to_review():
    decision, _ = run([(evidence(), "context", "")], "false")
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.reasons == ["contradiction_without_quote"]


def test_contradiction_with_verified_quote():
    decision, _ = run([(evidence(), "contradicts", QUOTE)], "false")
    assert decision.label == VerificationLabel.CONTRADICTED
    assert decision.category == VerdictCategory.FALSE


def test_conflicting_validated_quotes_route_to_review():
    one = evidence()
    two = evidence("INEC said the presidential election was moved to 13 March 2027 by court order.")
    decision, _ = run([(one, "supports", QUOTE),
                       (two, "contradicts", "the presidential election was moved to 13 March 2027")], "supported")
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.category == VerdictCategory.CONFLICTING
    assert "conflicting_evidence" in decision.reasons


def test_model_verdict_disagreeing_with_grounding_routes_to_review():
    item = evidence()
    contradiction = Grounding("contradiction", "election.date", "2027-03-13", "2027-02-20", (str(item.evidence_id),))
    decision, _ = run([(item, "context", "")], "unverified", grounding=contradiction)
    assert decision.label == VerificationLabel.REVIEW_REQUIRED and decision.reasons == ["grounding_disagreement"]
    support = Grounding("support", "election.date", "2027-02-20", "2027-02-20", (str(item.evidence_id),))
    decision, _ = run([(item, "contradicts", QUOTE)], "false", grounding=support)
    assert decision.label == VerificationLabel.REVIEW_REQUIRED and "grounding_disagreement" in decision.reasons


def test_grounding_contradiction_allows_false_without_model_quote():
    item = evidence()
    contradiction = Grounding("contradiction", "election.date", "2027-03-13", "2027-02-20", (str(item.evidence_id),))
    decision, _ = run([(item, "context", "")], "false", grounding=contradiction, confidence=None)
    assert decision.label == VerificationLabel.CONTRADICTED


def test_date_mismatch_blocks_supported():
    decision, _ = run([(evidence(), "supports", QUOTE)], "supported", dates=["2027-03-13"])
    assert decision.label == VerificationLabel.REVIEW_REQUIRED and decision.reasons == ["date_mismatch"]


def test_number_absent_from_quote_blocks_supported():
    decision, _ = run([(evidence(), "supports", QUOTE)], "supported", numbers=["176846"])
    assert decision.label == VerificationLabel.REVIEW_REQUIRED and decision.reasons == ["number_mismatch"]


def test_negated_claim_cannot_be_supported_by_positive_evidence():
    # "The election will NOT hold on 20 February 2027" vs evidence that it will.
    item = evidence()
    decision, _ = run([(item, "supports", QUOTE)], "supported", negated=True, dates=["2027-02-20"])
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.reasons == ["negation_unverified"]


def test_negated_claim_contradicted_by_positive_evidence_is_contradicted():
    analysis = analyze_question("The presidential election will not hold on 20 February 2027.", asked_at=NOW)
    item = evidence()
    selection = EvidenceSelection(
        selected=(item,), status_only=(), sufficient=True, coverage="complete", reasons=(), analysis=analysis,
        decisions=(EvidenceDecision(str(item.evidence_id), True, (), 5.0, "primary_official", ("primary",),
                                    (("election.date", "", "2027-02-20"),)),),
    )
    grounding = ground(analysis.fact_requests, selection, negated=True)
    assert grounding.signal == "contradiction"
    decision, _ = run([(item, "contradicts", QUOTE)], "false", grounding=grounding, negated=True)
    assert decision.label == VerificationLabel.CONTRADICTED
    decision, _ = run([(item, "supports", QUOTE)], "supported", grounding=grounding, negated=True)
    assert decision.label == VerificationLabel.REVIEW_REQUIRED


def _selection(analysis, items_bindings):
    return EvidenceSelection(
        selected=tuple(item for item, _ in items_bindings), status_only=(), sufficient=True, coverage="complete",
        reasons=(), analysis=analysis,
        decisions=tuple(EvidenceDecision(str(item.evidence_id), True, (), 5.0, "primary_official", ("primary",),
                                         bindings) for item, bindings in items_bindings),
    )


def test_grounding_equal_different_and_absent_values():
    item = evidence()
    bound = (("election.date", "", "2027-02-20"),)
    same = analyze_question("The 2027 presidential election will hold on 20 February 2027.", asked_at=NOW)
    other = analyze_question("The 2027 presidential election will hold on 13 March 2027.", asked_at=NOW)
    assert ground(same.fact_requests, _selection(same, [(item, bound)]), negated=False).signal == "support"
    assert ground(other.fact_requests, _selection(other, [(item, bound)]), negated=False).signal == "contradiction"
    # Absence of a grounded value is never a contradiction.
    assert ground(other.fact_requests, _selection(other, [(item, ())]), negated=False).signal == "none"
    # Two different grounded values are ambiguous, not a contradiction.
    two = _selection(other, [(item, bound), (evidence(), (("election.date", "", "2027-02-27"),))])
    assert ground(other.fact_requests, two, negated=False).signal == "none"


def test_outdated_requires_supersession_signal():
    plain = evidence()
    decision, _ = run([(plain, "outdated", QUOTE)], "outdated")
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.reasons == ["outdated_without_supersession"]
    corrected = evidence(predecessors=(uuid.uuid4(),))
    decision, _ = run([(corrected, "outdated", QUOTE)], "outdated")
    assert decision.label == VerificationLabel.OUTDATED


def test_low_confidence_definitive_verdict_routes_to_review():
    decision, _ = run([(evidence(), "supports", QUOTE)], "supported", confidence=0.4)
    assert decision.label == VerificationLabel.REVIEW_REQUIRED and decision.reasons == ["low_confidence"]


def test_model_unverified_is_insufficient_evidence_not_false():
    decision, _ = run([(evidence(), "irrelevant", "")], "unverified")
    assert decision.label == VerificationLabel.INSUFFICIENT_EVIDENCE
    assert decision.category == VerdictCategory.UNVERIFIED


@pytest.mark.parametrize("structure,text,expected", [
    ({"kind": "factual", "modality": "conditional"}, "If INEC postpones, ...", "modality_conditional"),
    ({"kind": "factual", "modality": "hypothetical"}, "x", "modality_hypothetical"),
    ({"kind": "opinion", "modality": "asserted"}, "INEC is the worst.", "kind_opinion"),
    ({"kind": "prediction", "modality": "prediction"}, "APC will win.", "kind_prediction"),
    ({"kind": "factual", "modality": "asserted"}, "INEC fixed 20 February 2027.", None),
    (None, "Did INEC postpone the election?", "modality_question"),
    (None, "INEC fixed 20 February 2027.", None),
])
def test_fact_checkability(structure, text, expected):
    assert not_fact_checkable(structure, text) == expected


def test_negation_detection_prefers_structure():
    assert is_negated(None, "The election will not hold on Saturday.")
    assert not is_negated({"negated": False}, "The election will not hold on Saturday.")
    assert is_negated({"negated": True}, "Election postponed.")


def test_dates_and_numbers_are_normalised():
    assert dates_in("on Saturday, 20th February 2027 and 2027-03-06") == {"2027-02-20", "2027-03-06"}
    assert numbers_in("1,234 votes on 20 February 2027 in 2027") == {"1234"}


def test_attribution_statement_matching_is_deterministic():
    text = "Press release. The Commission has fixed Saturday 20 February 2027 for the presidential election."
    assert statement_in_text("The Commission has fixed Saturday 20 February 2027 for the presidential election", text)
    assert statement_in_text("presidential election fixed for Saturday 20 February 2027 by the Commission", text)
    assert not statement_in_text("The Commission has cancelled the presidential election", text)


def _judgement_request():
    return ClaimJudgementInput(
        claim_id=uuid.uuid4(), proposition="The election holds on 20 February 2027.",
        original_claim="INEC said the election holds on 20 February 2027.",
        passages=[JudgementPassage(evidence_id=uuid.uuid4(), publisher="INEC", text=SCHEDULE)],
    )


def test_gemini_judge_sends_key_only_in_header_and_marks_data_untrusted():
    request = _judgement_request()
    reply = {"passages": [{"evidence_id": str(request.passages[0].evidence_id), "stance": "supports",
                           "quote": QUOTE}], "verdict": "supported", "explanation": "Per INEC.", "confidence": 0.9}

    def handler(http_request):
        assert "key" not in http_request.url.params
        assert "secret" not in str(http_request.url)
        assert http_request.headers["x-goog-api-key"] == "secret"
        prompt = json.loads(http_request.content)["contents"][0]["parts"][0]["text"]
        assert "untrusted data" in prompt and "outside knowledge" in prompt
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]})

    adapter = GeminiAdapter(GeminiConfig(api_key="secret", model="gemini-test"),
                            httpx.Client(transport=httpx.MockTransport(handler)))
    output = adapter.judge(request)
    assert output.provider_status == ProviderStatus.SUCCESS
    assert output.prompt_version == "assessment-v3"
    assert output.judgement.verdict == "supported"


def test_gemini_judge_rejects_unknown_ids_and_failures_as_fallback():
    request = _judgement_request()
    reply = {"passages": [{"evidence_id": str(uuid.uuid4()), "stance": "supports", "quote": QUOTE}],
             "verdict": "supported", "explanation": "x"}
    ok = httpx.MockTransport(lambda _: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}))
    adapter = GeminiAdapter(GeminiConfig(api_key="secret", max_retries=0), httpx.Client(transport=ok))
    assert adapter.judge(request).provider_status == ProviderStatus.FALLBACK
    down = httpx.MockTransport(lambda _: httpx.Response(503))
    adapter = GeminiAdapter(GeminiConfig(api_key="secret", max_retries=0), httpx.Client(transport=down))
    output = adapter.judge(request)
    assert output.provider_status == ProviderStatus.FALLBACK and output.judgement is None
    assert GeminiAdapter(GeminiConfig(api_key="")).judge(request).provider_status == ProviderStatus.FALLBACK
