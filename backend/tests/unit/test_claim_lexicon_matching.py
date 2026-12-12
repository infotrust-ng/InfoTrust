"""match-v2: the offline Nigerian-language election glossary must widen recall without
weakening any meaning guard. Sentences here are written for this test, not taken from
any evaluation set."""

import pytest

from app.services.claim_lexicon import localise
from app.services.claim_matching import MATCH_VERSION, compare

EN = "The governorship election in Kano has been postponed to Saturday."


def test_version_bumped():
    assert MATCH_VERSION == "match-v2"


def test_glossary_maps_terms_and_reports_languages():
    text, languages = localise("an dage zaben gwamna")
    assert "postpone" in text and "governorship election" in text and languages == {"ha"}
    assert localise("the election was postponed") == ("the election was postponed", frozenset())


@pytest.mark.parametrize("claim", [
    "Wọ́n kò sun ìdìbò gómìnà ní Kano síwájú.",          # Yoruba, marked negation
    "Won ko sun idibo gomina ni Kano siwaju.",            # Yoruba written without tone marks
    "Ba a dage zaben gwamna a Kano ba.",                   # Hausa ba ... ba
    "Ha ebughi ntuli aka gọvanọ na Kano.",                # Igbo negative verb without under-dot
])
def test_negated_translation_never_matches_affirmative_claim(claim):
    assert not compare(claim, "The governorship election in Kano was postponed.")["equivalent"]


@pytest.mark.parametrize("left,right", [
    ("An dage zaben gwamna a Kano zuwa Asabar.", "The governorship election in Lagos has been postponed to Saturday."),
    ("An dage zaben gwamna a Kano zuwa Lahadi.", EN),                      # Sunday vs Saturday
    ("An dage zaben shugaban kasa a Kano zuwa Asabar.", EN),               # presidential vs governorship
    ("Sun ce za a iya dage zaben gwamna a Kano zuwa Asabar.", EN),        # "may be" vs "has been"
    ("Kuri'u biyu ne aka soke a Kano.", "Three votes were cancelled in Kano."),
])
def test_cross_language_guards_still_veto(left, right):
    assert not compare(left, right)["equivalent"]


def test_names_that_are_also_glossary_words_remain_names():
    assert not compare("Governor Ojo has postponed the election in Kano.",
                       "Governor Bello has postponed the election in Kano.")["equivalent"]


@pytest.mark.xfail(strict=True, reason="pre-existing in match-v1: a subject swap with little shared context "
                   "passes the substituted-term guard (shared words must be at least twice the swapped ones)")
def test_short_subject_swap_known_weakness():
    assert not compare("My cousin says the polling unit in Benue has a problem.",
                       "My cousin says ballot papers in Benue have a problem.")["equivalent"]


@pytest.mark.parametrize("left,right", [
    ("Wọn le sun ìdìbò gómìnà ní Kano síwájú.", "The governorship election in Kano was postponed."),
    ("O nwere ike ha ga-ebughari ntuli aka na Kano.", "The election in Kano was moved."),
])
def test_hedged_claims_in_other_languages_do_not_match_definite_ones(left, right):
    assert not compare(left, right)["equivalent"]


def test_english_phrase_variants_still_respect_subject_swaps():
    assert not compare("BREAKING: the polling unit in Adamawa LGA-3 has been cancelled, stay at home.",
                       "BREAKING: ballot papers in Adamawa LGA-3 has been cancelled, stay at home.")["equivalent"]


def test_yoruba_pronoun_is_not_read_as_an_election_result():
    assert "won" not in localise("won ti dibo ni ibudo idibo")[0].split()
    assert "won" in localise("the candidate won the election")[0].split()
