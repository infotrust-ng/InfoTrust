"""Everyday words for what INEC's pages say in other words."""

import pytest

from app.modules.ai.negation import negation_markers, none_markers
from app.modules.ai.qa_validation import _is_open_elsewhere
from app.services.query_analysis import analyze_question
from app.services.question_wording import asks_to_vote_for_another, usual_words


@pytest.mark.parametrize("said, usual", [
    ("How many people registered to vote in Nigeria?", "how many registered voters in Nigeria?"),
    ("number of voters registered by INEC", "number of registered voters"),
    ("When is the governorship election after the presidential election?", "When is the governorship election?"),
    ("What is needed at the polling unit to vote?", "what must I bring at the polling unit to vote?"),
    ("Will the machine read my finger?", "Will the BVAS capture my fingerprint?"),
    # Not these.
    ("When is the presidential election?", "When is the presidential election?"),
    ("Can the machine read my card?", "Can the machine read my card?"),
    ("How many people voted?", "How many people voted?"),
])
def test_usual_words(said, usual):
    assert usual_words(said).casefold() == usual.casefold()


@pytest.mark.parametrize("question, for_another", [
    ("Can my wife vote with my card?", True), ("Can my brother vote using my PVC?", True),
    ("Can one person vote for two people?", True),
    ("Can my wife vote with her card?", False), ("Can I vote with my card?", False),
    ("Is my voter card enough to vote with my PVC?", False),
])
def test_voting_with_somebody_elses_card(question, for_another):
    assert asks_to_vote_for_another(question) is for_another


def test_asking_to_vote_is_not_asking_for_a_result():
    assert "result" not in analyze_question("Can I vote without a PVC?").core_facts
    assert "result" in analyze_question("How did Lagos vote in 2023?").core_facts
    assert "result" in analyze_question("Can I see the vote count?").core_facts


def test_nobody_counts_only_in_translations():
    assert none_markers("Nobody can vote without a PVC.", "en") == 1
    assert none_markers("Babu wanda zai yi zaɓe babu PVC.", "ha") == 2
    assert none_markers("Kò sí ẹni tó lè dìbò láìsí PVC.", "yo") == 1
    assert none_markers("Everybody can vote.", "en") == none_markers("Onye ọ bụla", "ig") == 0
    assert not negation_markers("Hukumar zabe ta dage zabe, babu tashin hankali", ["ha"])  # a claim keeps its sense


@pytest.mark.parametrize("kind, span, question, language, english, still_open", [
    ("location", "rumfar zabe", "karfe nawa ake bude rumfar zabe", "ha", "what time do polling units open", False),
    ("reference", "igwe ahu", "igwe ahu aguteghi aka m", "ig", "the machine did not read my finger", False),
    ("reference", "ero naa", "ero naa ko gba itele ika mi", "yo", "the machine did not accept my fingerprint", False),
    ("date", "aago meta", "ti mo ba de ni aago meta", "yo", "can I vote if I arrive at 3 pm", False),
    ("date", "janairu ne ko fabrairu", "zaben shugaban kasa a janairu ne ko fabrairu?", "ha",
     "is the presidential election in January or February", False),
    ("reference", "kati", "wane kati zan nuna", "ha", "which card must I show", False),
    ("location", "jihohi", "zaben gwamna na jihohi sai yaushe", "ha", "when is the governorship election in the states", False),
    # These are real doubts.
    ("reference", "kati", "wannan kati yana da kyau?", "ha", "is that card good", True),
    ("location", "jihohi", "zaben gwamna na jihohi", "ha", "when is the governorship election in the states of Osun and Ekiti", True),
    ("date", "ranar 3", "zan iya zabe ranar 3?", "ha", "can I vote on the 3rd", True),
])
def test_which_doubts_are_worth_asking_about(kind, span, question, language, english, still_open):
    assert _is_open_elsewhere(kind, span, question, language, [english], False) is still_open
