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
    local = localise("an dage zaben gwamna")
    assert "postpone" in local.text and "governorship election" in local.text and local.languages == {"ha"}
    assert localise("the election was postponed").text == "the election was postponed"
    # One coincidental glossary word does not make an English claim Hausa or Yoruba.
    assert localise("thugs attacked ibo voters in kano").languages == frozenset()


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
    from app.services.claim_lexicon import mark_yoruba_pronoun
    assert "they" in mark_yoruba_pronoun("Wọ́n ti dibo")
    assert "won" in localise("the candidate won the election").text.split()


# Regression pairs from the independent review of 2026-12-12: each was accepted by the first
# match-v2 draft and rejected by match-v1. None may match.
REVIEW_PAIRS = [
    ("Wọn ma fagile idibo ni Eko", "Wọn kò fagile idibo ni Eko"),
    ("Ajo eleto idibo ma sun idibo siwaju", "Ajo eleto idibo ko sun idibo siwaju"),
    ("Thugs disrupted voting in Ido, Oyo State", "Thugs disrupted voting in Oyo State"),
    ("Thugs disrupted voting in Itu, Akwa Ibom State", "Thugs disrupted voting in Akwa Ibom State"),
    ("Thugs disrupted voting in Ise, Ekiti State", "Thugs disrupted voting in Ekiti State"),
    ("Thugs disrupted voting in Owo, Ondo State", "Thugs disrupted voting in Ondo State"),
    ("Thugs disrupted voting in Akoko, Ondo State", "Thugs disrupted voting in Ondo State"),
    ("Kudi said INEC postponed the election in Kano", "INEC postponed the election in Kano"),
    ("Thugs attacked Ibo voters at the polling unit", "Thugs attacked voters at the polling unit"),
    ("Governor Isi won the election", "Governor won the election"),
    ("Senator Okan said votes were bought", "Senator Daya said votes were bought"),
    ("Governor Uku said votes were bought", "Governor Ato said votes were bought"),
    ("Votes were bought, said Okan", "Votes were bought, said Daya"),
    ("APC won idibo aare", "APC rigged idibo aare"),
    ("Hukumar zabe na iya dage zabe", "Hukumar zabe ta dage zabe"),
    ("INEC le sun idibo siwaju", "INEC sun idibo siwaju"),
    ("Hukumar zabe ba ta dage zabe ba", "Hukumar zabe ta dage zabe, babu tashin hankali"),
    ("Ajo eleto idibo yoo sun idibo siwaju", "Ajo eleto idibo ti sun idibo siwaju"),
    ("Voters will spoil their ballots", "Voters damaged their ballots"),
    # second review round
    ("Wọn ma fagile idibo ni Eko", "Wọn kò tíì fagile idibo ni Eko"),
    ("Wọn ma fagile idibo ni Eko", "Wọn kò fagile idibo ni Eko rara"),
    ("Senator Ita said hukumar zabe ta dage zabe", "Senator Kai said hukumar zabe ta dage zabe"),
    ("Ita said INEC postponed katin zabe collection in Kano", "INEC postponed katin zabe collection in Kano"),
    ("Abi said INEC postponed katin zabe collection", "INEC postponed katin zabe collection"),
    ("INEC postponed katin zabe collection, Mini said", "INEC postponed katin zabe collection"),
    ("Temi so pe ajo eleto idibo ti fagile idibo", "Ajo eleto idibo ti fagile idibo"),
    ("Yaya ya ce hukumar zabe ta dage zabe", "Hukumar zabe ta dage zabe"),
    ("Mara kwuru na INEC kagbuo ntuli aka", "INEC kagbuo ntuli aka"),
    # third review round
    ("Hukumar zabe ta dage zabe a Gano", "Hukumar zabe ta dage zabe"),
    ("Hukumar zabe ta dage zabe, in ji Gwamna Bude", "Hukumar zabe ta dage zabe, in ji Gwamna"),
    ("Rufe ya ce hukumar zabe ta dage zabe", "Hukumar zabe ta dage zabe"),
    ("Nawa said hukumar zabe ta dage zabe", "Hukumar zabe ta dage zabe"),
    ("Gini kwuru na INEC kagbuo ntuli aka", "INEC kagbuo ntuli aka"),
]


@pytest.mark.parametrize("left,right", REVIEW_PAIRS)
def test_review_regressions_never_match(left, right):
    assert not compare(left, right)["equivalent"]
    assert not compare(right, left)["equivalent"]
