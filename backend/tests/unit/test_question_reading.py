"""Doubts a model raises about a question that is not in English. No service is called."""

import pytest

from app.modules.ai.negation import negation_markers
from app.modules.ai.qa_schemas import ModelQuestionUnderstanding
from app.modules.ai.qa_validation import question_clarifications
from app.modules.ai.question_reading import contests_named, faithful_english, holds_a_date

IGBO = "Kedu mgbe a ga-eme ntuli aka onye isi ala?"


def asked_back(question, language, english, kind="date", span=None, intent="election_schedule"):
    model = ModelQuestionUnderstanding(
        intent=intent, topics=[], entities=[], ambiguities=[{"kind": kind, "span": span}] if kind else [],
        search_queries_en=english, instructions_in_question=False, uncertain=False)
    return [item.kind for item in question_clarifications(
        question, model, language_unclear=False, voice_unconfirmed=False, language=language)]


def test_asking_when_is_not_an_unclear_date():
    # The paid trial of 2026-12-27: this exact doubt was put back to the person.
    assert asked_back(IGBO, "ig", ["when is the presidential election"], span="ntuli aka onye isi ala") == []


@pytest.mark.parametrize("kind,span", [("date", None), ("scope", "ntuli aka"), ("scope", None), ("location", None),
                                       ("location", "ntuli aka onye isi ala")])
def test_a_doubt_the_english_rules_settle_is_settled_in_igbo_too(kind, span):
    assert asked_back(IGBO, "ig", ["when is the presidential election", "2027 presidential election date"], kind, span) == []


def test_the_model_cannot_settle_which_election_by_adding_one():
    # "When is the election?" names none. A model that writes "presidential" is guessing.
    question = "Kedu mgbe a ga-eme ntuli aka?"
    assert asked_back(question, "ig", ["when is the presidential election"], "scope", "ntuli aka") == ["scope"]
    assert asked_back(question, "ig", ["when is the election"], "scope", "ntuli aka") == ["scope"]
    # Nor by swapping one election for another.
    assert asked_back("Yaushe ne zaɓen gwamna?", "ha", ["when is the presidential election"], "scope") == ["scope"]


@pytest.mark.parametrize("question,language,english,span", [
    ("Shin za a yi zaɓen shugaban ƙasa gobe?", "ha", "is the presidential election tomorrow", "gobe"),
    ("Shin za a yi zaɓen shugaban ƙasa gobe?", "ha", "is the presidential election being held", "gobe"),
    ("Ṣé ọ̀la ni ìdìbò ààrẹ?", "yo", "is the presidential election tomorrow", "ọ̀la"),
    ("Ntuli aka onye isi ala ọ bụ echi?", "ig", "is the presidential election tomorrow", "ntuli aka onye isi ala ọ bụ echi"),
    # The word is missing from the list, but the English version shows that it is a date.
    ("Shin zaɓen shugaban ƙasa ran Talata mai zuwa ne?", "ha", "is the presidential election next Tuesday", "mai zuwa"),
    ("Shin zaɓen shugaban ƙasa 13 ga wata ne?", "ha", "is the presidential election on the 13th", "13 ga wata"),
])
def test_an_unclear_date_is_still_asked_about(question, language, english, span):
    assert asked_back(question, language, [english], span=span) == ["date"]


def test_a_place_that_cannot_be_read_is_still_asked_about():
    assert asked_back("Yaushe ne zaɓe a Sabon Gari?", "ha", ["when is the election in Sabon Gari"], "location", "Sabon Gari") == ["location"]
    # Local government elections differ from place to place, in every language.
    assert asked_back("Yaushe ne zaɓen ƙananan hukumomi?", "ha", ["when is the local government election"], "location") == ["location"]


def test_the_presidential_result_needs_no_place_but_a_polling_unit_does():
    whole = "Wa ya lashe zaɓen shugaban ƙasa?"
    assert asked_back(whole, "ha", ["who won the presidential election"], None, intent="results") == []
    assert asked_back(whole, "ha", ["presidential election result", "presidential result at the polling unit"], None,
                      intent="results") == ["location"]
    assert asked_back("Wa ya lashe zaɓen gwamna?", "ha", ["who won the governorship election"], None, intent="results") == ["location"]


def test_english_and_pidgin_keep_their_own_rules():
    assert asked_back("When is the election?", "en", ["when is the presidential election"], "scope", "election") == ["scope"]
    assert asked_back("When dem go do am tomorrow?", "pcm", ["when is it tomorrow"], span="tomorrow") == ["date"]


@pytest.mark.parametrize("text,named", [
    ("zaɓen shugaban ƙasa", {"president"}), ("ìdìbò ààrẹ", {"president"}), ("ntuli aka onyeisi ala", {"president"}),
    ("zaɓen gwamnoni", {"governor"}), ("ìdìbò gómìnà", {"governor"}), ("ntuli aka gọvanọ", {"governor"}),
    ("majalisar dattawa", {"senate"}), ("Majalisar wakilai", {"representatives"}),
    ("zaɓen majalisar dokokin jihar Kano", {"state assembly"}), ("ìdìbò ìjọba ìbílẹ̀", {"local"}),
    ("ntuli aka", set()), ("zaɓe", set()), ("ìdìbò", set()), ("the election", set()),
])
def test_contests_named(text, named):
    assert contests_named(text) == named


def test_only_a_faithful_english_version_is_used():
    assert faithful_english("Yaushe ne zaɓen gwamna?", ["when is the governorship election", "when is the election"]) \
        == ["when is the governorship election"]
    assert holds_a_date("gobe", "ha") and holds_a_date("anything", "pcm") and not holds_a_date("wace rana", "ha")


@pytest.mark.parametrize("text,language,count", [
    ("Shin bazan iya yin zaɓe a madadin wani mutum ba?", "ha", 1),
    ("Shin ba zan iya yin zaɓe a madadin wani mutum ba?", "ha", 1),
    ("Ban sami katina ba.", "ha", 1), ("Bai kamata a sayi ƙuri'a ba.", "ha", 1),
    ("Yana da baki da yawa.", "ha", 0), ("Zan iya yin zaɓe?", "ha", 0),
    ("Enweghị m ike ịtụ vootu maka onye ọzọ.", "ig", 1), ("Enweghi m ike ịtụ vootu.", "ig", 1),
    ("Onye nwere ike ịtụ vootu?", "ig", 0),
    ("Mi ò lè dìbò fún ẹlòmíì.", "yo", 1), ("Mi kò lè dìbò fún ẹlòmíì.", "yo", 1), ("Mo lè dìbò.", "yo", 0),
])
def test_not_is_seen_however_it_is_written(text, language, count):
    assert negation_markers(text, [language]).total() == count
