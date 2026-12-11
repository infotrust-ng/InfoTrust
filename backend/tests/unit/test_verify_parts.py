"""VERIFY: compound claims are split into atomic parts and combined deterministically."""

import uuid
from datetime import datetime, timezone

import pytest

from app.modules.ai.qa_schemas import QAEvidence
from app.schemas.assessment import ProviderJudgement, VerdictCategory
from app.schemas.common import VerificationLabel
from app.services.claim_verification import (
    ClaimPart,
    Grounding,
    PartResult,
    assess_parts,
    combine_parts,
    decide,
    reconcile_parts,
    split_claim,
    validate_judgement,
)

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
TIMETABLE = ("The Commission has fixed Saturday, 4 March 2028 for the senatorial elections. "
             "Governorship elections will hold on Saturday, 18 March 2028.")


def evidence(text=TIMETABLE, **extra):
    return QAEvidence(
        evidence_id=uuid.uuid4(), kind="official_source", review_status="approved_source",
        publisher="INEC", url="https://inecnigeria.org/t", excerpt=text, retrieved_at=NOW,
        source_type="official", source_authority="primary_official", title="Timetable", **extra,
    )


def texts(claim):
    return [part.text for part in split_claim(claim)]


# --- splitting --------------------------------------------------------------------------


def test_two_independent_assertions_are_split():
    assert texts("The senatorial election is 4 March 2028 and the governorship election is 25 March 2028.") == [
        "The senatorial election is 4 March 2028", "the governorship election is 25 March 2028"]


def test_coordinated_noun_phrase_is_not_split():
    # "senatorial and governorship" has no verb of its own: one assertion, not two.
    assert len(split_claim("The senatorial and governorship elections will hold on 4 March 2028.")) == 1
    assert len(split_claim("Voting took place in Kwara and Osun on 2 May 2028.")) == 1


def test_elliptical_subject_and_auxiliary_are_shared():
    assert texts("Collation centres open at 9 AM and close at 6 PM.") == [
        "Collation centres open at 9 AM", "Collation centres close at 6 PM"]
    assert texts("The Commission will publish the register and release the polling units list.") == [
        "The Commission will publish the register", "The Commission will release the polling units list"]


def test_attribution_and_scope_frames_are_copied_to_every_part():
    assert texts("INEC says the senatorial poll is on 4 March and the governorship poll is on 18 March.") == [
        "INEC says the senatorial poll is on 4 March", "INEC says the governorship poll is on 18 March"]
    assert texts("In Kwara, polls open at 8 AM and results are announced at the ward.") == [
        "In Kwara, polls open at 8 AM", "In Kwara, results are announced at the ward"]


def test_negated_conjunct_is_not_split():
    # Review B1: when in doubt, do not split; the whole-claim judgement decides.
    assert len(split_claim(
        "The senatorial election is not on 4 March 2028 and the governorship election is on 18 March 2028.")) == 1


@pytest.mark.parametrize("claim", [
    "INEC denied that the senatorial poll is on 4 March and the governorship poll is on 18 March.",  # negated frame
    "The Commission will not publish the register and release the list.",  # ambiguous negation scope
    "If the senatorial poll is on 4 March, the governorship poll is on 18 March and results follow.",
    "Is the senatorial poll on 4 March and the governorship poll on 18 March?",
    'The chairman said "the senatorial poll is on 4 March and the governorship poll is on 18 March".',
])
def test_unsafe_splits_are_refused(claim):
    assert len(split_claim(claim)) == 1


def test_split_is_bounded():
    many = " and ".join(f"poll {n} is on {n} March" for n in range(1, 7))
    assert len(split_claim(many)) == 1


# --- per-part assessment and combination -----------------------------------------------------


def test_one_supported_and_one_contradicted_part_is_partially_true_from_grounding():
    item = evidence()
    parts = split_claim("The senatorial election is on 4 March 2028 and the governorship election is on 25 March 2028.")
    results = assess_parts(parts, None, [item], now=NOW)
    assert [r.status for r in results] == ["supported", "contradicted"]
    assert all(r.basis == "grounding" and r.quote and r.quote in TIMETABLE for r in results)
    decision = combine_parts(results, None)
    assert decision.label == VerificationLabel.PARTIALLY_SUPPORTED
    assert decision.category == VerdictCategory.PARTIALLY_TRUE


def test_both_parts_supported_is_supported_and_both_contradicted_is_false():
    item = evidence()
    good = split_claim("The senatorial election is on 4 March 2028 and the governorship election is on 18 March 2028.")
    assert combine_parts(assess_parts(good, None, [item], now=NOW), None).label == VerificationLabel.SUPPORTED
    bad = split_claim("The senatorial election is on 11 March 2028 and the governorship election is on 25 March 2028.")
    assert combine_parts(assess_parts(bad, None, [item], now=NOW), None).label == VerificationLabel.CONTRADICTED


def _part(index, status, basis="judge"):
    return PartResult(index, f"part {index}", False, status, uuid.uuid4(), "quoted words here", basis)


def _judgement(confidence=0.9, verdict="misleading"):
    return ProviderJudgement(passages=[], verdict=verdict, explanation="x", confidence=confidence)


def test_mixed_parts_are_never_misleading_even_if_the_model_says_so():
    decision = combine_parts([_part(0, "supported"), _part(1, "contradicted")], _judgement(verdict="misleading"))
    assert decision.label == VerificationLabel.PARTIALLY_SUPPORTED


def test_supported_part_with_unverifiable_part_is_unverified_not_supported():
    decision = combine_parts([_part(0, "supported"), _part(1, "unverified")], _judgement())
    assert decision.label == VerificationLabel.INSUFFICIENT_EVIDENCE
    assert decision.category == VerdictCategory.UNVERIFIED and decision.reasons == ["part_unverified"]


def test_contradicted_part_with_unverifiable_part_goes_to_review():
    decision = combine_parts([_part(0, "contradicted"), _part(1, "unverified")], _judgement())
    assert decision.label == VerificationLabel.REVIEW_REQUIRED and decision.reasons == ["part_unverified"]


def test_part_conflict_goes_to_review():
    decision = combine_parts([_part(0, "conflicting"), _part(1, "supported")], _judgement())
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.category == VerdictCategory.CONFLICTING


def test_unknown_parts_defer_to_the_whole_claim_decision():
    assert combine_parts([_part(0, "supported", "grounding"), _part(1, "unknown")], None) is None


def test_judge_only_parts_need_confidence_grounded_parts_do_not():
    low = _judgement(confidence=0.3)
    assert combine_parts([_part(0, "supported"), _part(1, "contradicted")], low).reasons == ["low_confidence"]
    grounded = [_part(0, "supported", "grounding"), _part(1, "contradicted", "grounding")]
    assert combine_parts(grounded, low).label == VerificationLabel.PARTIALLY_SUPPORTED


def test_whole_claim_decision_is_reconciled_with_known_parts():
    known = [_part(0, "contradicted", "grounding"), _part(1, "unknown")]
    supported = combine_parts([_part(0, "supported"), _part(1, "supported")], _judgement())
    assert reconcile_parts(supported, known).reasons == ["part_disagreement"]


def test_judge_part_stance_needs_a_verified_quote_and_matching_date():
    item = evidence()
    parts = [ClaimPart(0, "The senatorial election is on 4 March 2028", False),
             ClaimPart(1, "Ward collation ends at 6 PM", False)]
    quote = "The Commission has fixed Saturday, 4 March 2028 for the senatorial elections."
    judgement = ProviderJudgement.model_validate({
        "passages": [], "verdict": "unverified", "explanation": "x", "confidence": 0.9,
        "parts": [{"index": 0, "stance": "supports", "evidence_id": str(item.evidence_id), "quote": quote},
                  {"index": 1, "stance": "supports", "evidence_id": str(item.evidence_id),
                   "quote": "Ward collation ends at 6 PM on polling day."}],  # not in the passage
    })
    results = assess_parts(parts, judgement, [item], now=NOW)
    assert results[0].status == "supported" and results[0].quote == quote
    assert results[1].status == "unverified" and "quote_not_verbatim" in results[1].reasons


# --- misleading needs context ------------------------------------------------------------------


QUOTE = "The Commission has fixed Saturday, 4 March 2028 for the senatorial elections."


def _decide(stance, *, context=None):
    item = evidence()
    payload = {"passages": [{"evidence_id": str(item.evidence_id), "stance": stance, "quote": QUOTE}],
               "verdict": "misleading", "explanation": "x", "confidence": 0.9}
    if context:
        payload["context"] = {"evidence_id": str(item.evidence_id), "quote": context}
    judgement = ProviderJudgement.model_validate(payload)
    validated = validate_judgement(judgement, [item])
    return decide(judgement=judgement, validated=validated, grounding=Grounding(), negated=False,
                  asserted_dates=set(), asserted_numbers=set())


def test_misleading_with_only_a_contradicting_quote_goes_to_review():
    decision = _decide("contradicts")
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
    assert decision.reasons == ["misleading_without_context"]


def test_misleading_with_validated_context_quote_or_partial_passage_is_allowed():
    context = "Governorship elections will hold on Saturday, 18 March 2028."
    assert _decide("contradicts", context=context).label == VerificationLabel.MISLEADING_CONTEXT
    assert _decide("partial").label == VerificationLabel.MISLEADING_CONTEXT


def test_misleading_with_fabricated_context_quote_goes_to_review():
    decision = _decide("contradicts", context="The Commission admitted the timetable was a mistake.")
    assert decision.label == VerificationLabel.REVIEW_REQUIRED
