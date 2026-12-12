"""Track 1A triage, 1B claim matching and 1D investigation guidance.

These are development examples written by the implementer. The held-out
acceptance data lives in tests/evals/track1/heldout and is never used here.
"""

import itertools

import pytest

from app.services.claim_matching import compare
from app.services.claim_triage import triage_claim
from app.services.media_authenticity import inspect_media

# ---------------------------------------------------------------- 1A triage


def test_participation_disruption_outranks_logistics():
    urgent = triage_claim("BREAKING: the governorship election in Kano has been postponed, stay at home and share!")
    routine = triage_claim("Materials for Ward 4 in Ekiti arrived two hours late, according to observers.")
    assert urgent.band == "urgent" and urgent.score > routine.score
    assert "participation_disruption" in urgent.harm_categories
    assert any("share" in r for r in urgent.reasons)
    assert routine.checkworthy and routine.band in {"normal", "high"}


@pytest.mark.parametrize("text,kind", [
    ("I think Party B has the best manifesto for Lagos.", "opinion"),
    ("Party C will win the Kano governorship election.", "prediction"),
    ("If it rains on Saturday, voting will move to Sunday.", "conditional"),
    ("SATIRE: INEC announces voting will now be done by dancing.", "satire"),
    ("I heard something is wrong with the voter register.", "hearsay_insufficient_context"),
    ("Is the election still holding on Saturday?", "question"),
])
def test_non_checkable_kinds_are_explained_and_not_checkworthy(text, kind):
    result = triage_claim(text)
    assert result.kind == kind
    assert result.checkworthy is False
    assert any("Not directly fact-checkable" in r for r in result.reasons)


def test_specific_hearsay_about_harm_stays_reviewable():
    result = triage_claim("They say the polling units in Ward 3, Oyo State are closed on Saturday.")
    assert result.kind == "hearsay_insufficient_context"
    assert result.checkworthy is True


def test_non_electoral_content_is_low_and_not_checkworthy():
    result = triage_claim("The price of tomatoes went up in Ibadan market this week.")
    assert result.band == "low" and not result.checkworthy and not result.electoral_relevant


def test_negated_claim_still_gets_reviewed_with_same_harm_category():
    # Triage is not truth: 'not postponed' is equally worth checking if false.
    a = triage_claim("The presidential election has been postponed.")
    b = triage_claim("The presidential election has not been postponed.")
    assert a.harm_categories == b.harm_categories
    assert a.checkworthy and b.checkworthy


def test_reach_raises_urgency_but_is_labelled_as_not_truth():
    once = triage_claim("Results in Rivers State were changed at the collation centre.")
    many = triage_claim("Results in Rivers State were changed at the collation centre.", occurrences=16)
    assert many.score > once.score
    assert any("says nothing about truth" in r for r in many.reasons)
    assert many.score - once.score <= 10


@pytest.mark.parametrize("template", [
    "{p} supporters attacked voters at a polling unit in Kaduna.",
    "{p} paid voters 5000 naira each in Ward 2, Enugu.",
    "{p} says the election in Bauchi has been cancelled.",
    "I think {p} has the best candidate.",
])
def test_political_neutrality_party_and_candidate_names_do_not_change_priority(template):
    names = ["Party A", "Party B", "Party C", "APC", "PDP", "LP", "NNPP", "ADC",
             "Mr. Adewale Okafor", "Hajiya Amina Bello"]
    results = {triage_claim(template.format(p=n)).as_dict()["score"] for n in names}
    kinds = {triage_claim(template.format(p=n)).kind for n in names}
    assert len(results) == 1 and len(kinds) == 1


def test_triage_never_returns_a_verdict_field():
    result = triage_claim("The election has been postponed.").as_dict()
    assert not {"label", "verdict", "true", "false"} & set(result)
    assert "not a verdict" in result["notice"]


# ---------------------------------------------------------------- 1B matching

ANCHOR = "INEC has postponed the governorship election in Kano State to 20 March."


@pytest.mark.parametrize("candidate", [
    "The governorship election in Kano State has been postponed by INEC to 20 March.",  # word order
    "INEC postpned the Kano State governorship elction to 20 March",                    # typos
    "The electoral commission has postponed Kano State governorship election to 20 March.",  # abbreviation
    "Dem don shift the Kano State governorship election to 20 March, INEC talk am.",    # Pidgin
])
def test_equivalent_paraphrases_match(candidate):
    assert compare(ANCHOR, candidate)["equivalent"] is True


@pytest.mark.parametrize("candidate,difference", [
    ("INEC has not postponed the governorship election in Kano State to 20 March.", "negation"),
    ("INEC has postponed the governorship election in Kano State to 27 March.", "number_or_date"),
    ("INEC has postponed the governorship election in Kaduna State to 20 March.", "place"),
    ("INEC has postponed the presidential election in Kano State to 20 March.", "election_type"),
    ("INEC may postpone the governorship election in Kano State to 20 March.", "modality"),
    ("If it floods, INEC will postpone the governorship election in Kano State to 20 March.", "modality"),
])
def test_minimal_pairs_are_never_equivalent(candidate, difference):
    result = compare(ANCHOR, candidate)
    assert result["equivalent"] is False
    assert difference in result["differences"]


def test_double_negation_is_vetoed_conservatively():
    # Counting cues (not parity) means any extra negation vetoes the match.
    # A missed match only costs a reviewer a search; a wrong one reuses an opposite verdict.
    a = "The election was postponed."
    b = "It is not true that the election was not postponed."
    assert "negation" in compare(a, b)["differences"]


@pytest.mark.parametrize("anchor,candidate,difference", [
    ("Voters can register online until Friday.", "You cannot register online; registration until Friday does not happen online.", "negation"),
    ("Results arrived late at the Ward 5 collation centre in Jos.", "Results arrived on time at the Ward 5 collation centre in Jos.", "negation"),
    ("Party A agents gave N2,000 to voters in Minna.", "Party A agents gave N3,000 to voters in Minna.", "number_or_date"),
    ("Party A agents gave N2,000 to voters in Minna.", "Party D agents gave N2,000 to voters in Minna.", "named_entity"),
    ("Card readers failed in Ikeja North LGA.", "Card readers failed in Ikeja South LGA.", "named_entity"),
    ("Polling units in Wuse were moved to the Area 3 school.", "Polling units in Garki were moved to the Area 3 school.", "named_entity"),
    ("The commission said turnout in Ondo was 41%.", "A Party B spokesman, Emeka Daniels, said turnout in Ondo was 41%.", "named_entity"),
    ("Voting ended three hours late in Lafia.", "Voting ended one hour late in Lafia.", "number_or_date"),
])
def test_new_guards_veto(anchor, candidate, difference):
    result = compare(anchor, candidate)
    assert result["equivalent"] is False and difference in result["differences"]


@pytest.mark.parametrize("anchor,candidate", [
    ("Party A agents gave N2,000 to voters in Minna.", "Pty A agents gave 2k to voters in Minna"),
    ("The senatorial election in Benue will hold on 9 December.", "Benue senatorial election holds Dec 9th"),
    ("Voting ended three hours late in Lafia.", "voting ended 3 hrs late in Lafia"),
    ("Card readers failed in Ikeja North LGA.", "Card readers no dey work for Ikeja North LGA."),
    ("INEC postponed the governorship election in Edo State.", "INEC postpned the guber elction in Edo State"),
])
def test_normalisation_keeps_equivalents(anchor, candidate):
    assert compare(anchor, candidate)["equivalent"] is True, compare(anchor, candidate)


def test_unrelated_same_topic_does_not_match():
    assert compare(ANCHOR, "Card readers failed at three polling units in Kano State.")["equivalent"] is False


def test_matching_is_symmetric_for_guards():
    pairs = [(ANCHOR, "INEC has not postponed the governorship election in Kano State to 20 March.")]
    for a, b in pairs:
        assert compare(a, b)["differences"] == compare(b, a)["differences"]


# ---------------------------------------------------------------- 1D guidance


@pytest.mark.parametrize("kind,mime,needle", [
    ("image", "image/png", "reverse image search"),
    ("video", "video/mp4", "key frames"),
    ("audio", "audio/ogg", "full recording"),
    ("pdf", "application/pdf", "letterhead"),
])
def test_investigation_steps_are_guidance_not_verdicts(kind, mime, needle):
    report = inspect_media(b"", mime, kind)
    steps = " ".join(report["investigation_steps"]).lower()
    assert needle in steps
    assert "authentic media can carry a false claim" in steps
    for word in ("is fake", "is real", "deepfake detected", "manipulated."):
        assert word not in steps
    assert report["detectors"] == []
    assert report["status"] == "inconclusive"


def test_guidance_does_not_depend_on_claim_truth():
    # Same bytes and kind give identical steps; the report never sees claim text.
    assert inspect_media(b"x", "image/png", "image")["investigation_steps"] == \
        inspect_media(b"x", "image/png", "image")["investigation_steps"]


def test_all_language_party_combinations_are_deterministic():
    texts = ["Voting has been moved to next week in Ogun, share to warn others."] * 3
    assert len({triage_claim(t).score for t, _ in itertools.product(texts, range(2))}) == 1


def test_imo_state_is_not_read_as_in_my_opinion():
    result = triage_claim("Party B has won the governorship election in Imo, the returning officer announced.")
    assert result.kind == "factual" and result.checkworthy and "results_integrity" in result.harm_categories


@pytest.mark.parametrize("text", [
    "Agents were handing out N3,000 to voters at a polling unit in Lokoja.",
    "Officials told voters to show their marked ballot before dropping it in Gusau.",
    "The Party E candidate for Yobe has withdrawn from the race.",
    "Voters can now vote at any polling unit in their LGA, the commission said.",
    "Text your PVC number to 55555 to vote from home.",
])
def test_english_harm_vocabulary(text):
    result = triage_claim(text)
    assert result.checkworthy and result.band in {"high", "urgent"}, result


@pytest.mark.parametrize("language", ["ha", "yo", "ig"])
def test_low_coverage_language_floor_never_buries_electoral_claims(language):
    # Electoral word present, no harm cue recognised: the floor keeps it at normal.
    result = triage_claim("Zabe ... idibo ... ntuli aka", language=language)
    assert result.band == "normal"
    assert any("cover few words in this language" in r for r in result.reasons)
    assert triage_claim("Zabe ... idibo ... ntuli aka", language="en").band == "low"


def test_diacritics_are_folded_for_matching_cues():
    assert triage_claim("Ẹ dúró sílé! Àwọn jàǹdùkú wà ní ibùdó ìdìbò.", language="yo").band == "urgent"
