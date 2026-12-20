"""The voice gives the checked answer without reading the page out."""

import re
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.modules.ai.qa_schemas import DisplayBlock, PlainText
from app.modules.ai.spoken_answer import UNDATED_GUIDANCE, spoken_answer
from app.modules.ai.tests.qa_fixtures import ent, model_answer, official, report, understanding
from app.modules.ai.tests.test_qa import run

TEST_DATA = " This is test data, not a real answer."  # fixtures always say so


def said(response):
    return spoken_answer(response).removesuffix(TEST_DATA)


def answered(*texts, evidence=None, **extra):
    evidence = evidence or [official(excerpt=" ".join(texts))]
    return run(evidence=evidence, ans=model_answer(
        statements=[{"text": text, "source_ids": ["S1"]} for text in texts], **extra))[1]


def test_the_source_is_named_once_and_its_date_is_left_on_the_screen():
    response = answered("The presidential election is on 16 January 2027.", "Polling units open at 8:30 am.")
    assert said(response) == (
        "According to INEC, the presidential election is on 16 January 2027. Polling units open at 8:30 am.")
    assert re.search(r"Source: INEC, (?:published|retrieved) ", response.display_text)
    assert not re.search(r"published|retrieved|Here is what|Source:", spoken_answer(response))


def test_names_keep_their_capital():
    assert said(answered("INEC opens polling units at 8:30 am.")) == (
        "According to INEC, INEC opens polling units at 8:30 am.")


def test_what_changes_the_meaning_is_still_spoken():
    old = spoken_answer(answered("Polling units open at 8:30 am.", evidence=[
        official(superseded=True, excerpt="Polling units open at 8:30 am.")]))
    assert old.startswith("This may be out of date. According to INEC, ") and "replaced by a newer one" in old
    doubtful = spoken_answer(answered("Polling units open at 8:30 am.", uncertain=True))
    assert "Our sources may not fully answer this." in doubtful
    partly = spoken_answer(answered("Polling units open at 8:30 am.", outcome="partially_answered"))
    assert partly.startswith("Our sources only answer part of that. According to INEC, ")
    assert spoken_answer(answered("Polling units open at 8:30 am.")).endswith(TEST_DATA)


def test_a_published_report_says_what_it_found_and_warns():
    text = "Were results in Ward 4 cancelled?"
    _, response, _ = run(
        text, evidence=[report()],
        und=understanding(intent="claim_check", topics=["results"], entities=[ent("location", "Ward 4", text)],
                          search_queries_en=["Ward 4 results cancelled"]),
        ans=model_answer(statements=[{"text": "The notice saying results in Ward 4 were cancelled is fabricated.",
                                      "source_ids": ["S1"]}]))
    spoken = spoken_answer(response)
    assert spoken.startswith("According to our published report, the notice ")
    assert "the evidence shows this is not correct" in spoken
    assert "Please check the official source before you act on this." in spoken


def test_a_point_in_time_note_is_spoken_but_an_undated_one_is_not():
    response = answered("Polling units open at 8:30 am.")
    for text, spoken in ((UNDATED_GUIDANCE, False), ("These records describe withdrawn guidance.", True)):
        note = DisplayBlock(role="caveat", text=PlainText(text=text, lang="en"))
        changed = response.model_copy(update={"display": [response.display[0], note, *response.display[1:]]})
        assert (text in spoken_answer(changed)) is spoken


def test_no_evidence_is_never_called_false():
    _, response, _ = run(evidence=[])
    assert said(response) == "I couldn't find that in our approved sources. That doesn't mean it's false."


def test_a_question_back_is_asked_plainly():
    text = "Who won the governorship election?"
    _, response, _ = run(text, und=understanding(
        intent="results", topics=["results"], entities=[], search_queries_en=["governorship winner"]))
    assert response.outcome == "needs_clarification"
    assert said(response) == "Which place do you mean? Please name the state, local government area or ward."


@pytest.mark.parametrize("status,note", [
    ("withdrawn", "The correction was withdrawn."), ("future", "This takes effect on 5 February 2027.")])
def test_status_notes_are_spoken(status, note):
    response = answered("Polling units open at 8:30 am.")
    [source] = response.sources
    source = source.model_copy(update={"temporal_status": status, "effective_from": datetime(2027, 2, 5, tzinfo=UTC)})
    assert note in spoken_answer(response.model_copy(update={"sources": [source]}))


def test_the_source_is_named_again_when_it_changes():
    first, second = official(excerpt="Polls open at 8:30 am."), official(
        UUID(int=99), publisher="NCC", excerpt="You can call 622.")
    _, response, _ = run(evidence=[first, second], ans=model_answer(statements=[
        {"text": "Polls open at 8:30 am.", "source_ids": ["S1"]}, {"text": "You can call 622.", "source_ids": ["S2"]}]))
    assert said(response) == "According to INEC, Polls open at 8:30 am. According to NCC, you can call 622."
