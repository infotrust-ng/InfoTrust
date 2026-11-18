"""Hausa and Igbo extraction regressions on SYNTHETIC, NOT native-reviewed fixtures.

These check contracts (span grounding, verbatim originals, review routing) for
text in Hausa hooked letters (ɓ ɗ ƙ) and Igbo dotted vowels (ị ọ ụ). They do
not measure extraction quality in either language.
"""

import copy
import json
import unicodedata
from pathlib import Path
from uuid import UUID

import pytest

from app.modules.ai import TextInput, TextPipeline, evaluate_triage_escalation
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.mock import MockProvider

CASES = json.loads(
    (Path(__file__).parents[1] / "evaluation/fixtures/extraction.json").read_text()
)
HA_IG = [
    case
    for case in CASES
    if {"ha", "ig"} & set(case["expected"]["language"]["languages"])
]
BY_ID = {case["id"]: case for case in HA_IG}


def run(case, payload=None):
    provider = MockProvider({case["text"]: payload or case["expected"]})
    return TextPipeline(provider).run(TextInput(content_id=UUID(int=7), text=case["text"]))


def test_fixtures_cover_hausa_and_igbo_and_are_labelled_synthetic():
    primaries = [case["expected"]["language"]["primary"] for case in HA_IG]
    assert primaries.count("ha") >= 2 and primaries.count("ig") >= 2
    for case in HA_IG:
        assert case["synthetic"] is True
        assert case["native_reviewed"] is False
        assert {"hausa", "igbo"} & set(case["tags"])


@pytest.mark.parametrize("case", HA_IG, ids=lambda c: c["id"])
def test_original_text_and_spans_survive_unchanged(case):
    result = run(case)
    assert result.original_text == case["text"]
    assert unicodedata.is_normalized("NFC", result.original_text)
    for claim in result.triage.claims:
        # Offsets are characters, so letters such as ƙ and ụ count once.
        assert case["text"][claim.start : claim.end] == claim.original_quote
    assert result.requires_human_review is True
    assert result.verification_performed is False
    assert "triage_only" in result.review_reasons


@pytest.mark.parametrize("case_id", ["hausa-negation-results", "igbo-negation-results"])
def test_high_impact_results_claims_escalate(case_id):
    escalation = evaluate_triage_escalation(run(BY_ID[case_id]))
    assert escalation.should_escalate is True
    assert escalation.has_high_impact_topic is True
    assert escalation.suggested_action == "queue_manual_inspection"


@pytest.mark.parametrize(
    ("case_id", "attribution"),
    [("hausa-attributed-schedule", "Hukumar zaɓe"), ("igbo-attributed-schedule", "INEC")],
)
def test_attribution_is_kept_and_flagged(case_id, attribution):
    result = run(BY_ID[case_id])
    assert result.triage.claims[0].attribution == attribution
    assert "attributed_claim" in result.review_reasons


@pytest.mark.parametrize(
    ("case_id", "fake"),
    [("hausa-attributed-schedule", "Hukumar 'yan sanda"), ("igbo-attributed-schedule", "Ndị uwe ojii")],
)
def test_fabricated_attribution_is_rejected(case_id, fake):
    case = BY_ID[case_id]
    payload = copy.deepcopy(case["expected"])
    payload["claims"][0]["attribution"] = fake
    with pytest.raises(ProviderError) as error:
        run(case, payload)
    assert error.value.code == "UNGROUNDED_ATTRIBUTION"


@pytest.mark.parametrize("case_id", ["hausa-negation-results", "igbo-negation-results"])
def test_shifted_span_is_rejected(case_id):
    case = BY_ID[case_id]
    payload = copy.deepcopy(case["expected"])
    payload["claims"][0]["start"] += 1
    with pytest.raises(ProviderError) as error:
        run(case, payload)
    assert error.value.code == "INVALID_SOURCE_SPAN"


def test_hooked_letter_must_not_be_replaced_with_ascii():
    case = BY_ID["hausa-negation-results"]
    payload = copy.deepcopy(case["expected"])
    payload["claims"][0]["text"] = payload["claims"][0]["text"].replace("ɓ", "b")
    with pytest.raises(ProviderError) as error:
        run(case, payload)
    assert error.value.code == "UNGROUNDED_CLAIM_TEXT"


def test_igbo_dotted_vowel_must_not_be_dropped():
    case = BY_ID["igbo-negation-results"]
    payload = copy.deepcopy(case["expected"])
    payload["claims"][0]["text"] = payload["claims"][0]["text"].replace("ụ", "u")
    with pytest.raises(ProviderError) as error:
        run(case, payload)
    assert error.value.code == "UNGROUNDED_CLAIM_TEXT"


@pytest.mark.parametrize(
    ("case_id", "dropped"),
    [
        # Hausa "Ba ... ba" frames the negation; dropping it inverts the claim.
        ("hausa-negation-results", "Ba a sanar da sakamakon zaɓe a mazaɓa ta 4"),
        # Igbo negates with the verb suffix -ghị.
        ("igbo-negation-results", "votu na wọọdụ nke anọ."),
    ],
)
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="Known gap: negation checks cover English and Pidgin only. Hausa/Igbo "
    "rules need native-speaker review before they are added; human review is "
    "the safeguard until then.",
)
def test_negation_loss_is_detected(case_id, dropped):
    case = BY_ID[case_id]
    payload = copy.deepcopy(case["expected"])
    payload["claims"][0]["text"] = dropped
    try:
        result = run(case, payload)
    except ProviderError as error:
        assert error.code == "NEGATION_CONTEXT_LOSS"
        return
    # Today the claim passes validation; it is still never auto-verified.
    assert result.requires_human_review is True
    raise AssertionError("negation loss not detected for " + case_id)
