"""An answer is wholly in the person's language, or it is in English."""

import string
from pathlib import Path

import pytest

from app.modules.ai.local_answer import local_spoken_answer, local_wording
from app.modules.ai.local_phrases import PHRASES, card_labels
from app.modules.ai.qa_schemas import DisplayBlock, PlainText
from app.modules.ai.qa_validation import CAVEATS, HEADLINES
from app.modules.ai.tests.qa_fixtures import official
from app.modules.ai.tests.test_qa import TRANSLATIONS, _multilingual, _translation, run

LANGUAGES = ["pcm", "ha", "yo", "ig"]
REVIEW = Path(__file__).resolve().parents[5] / "Docs" / "NATIVE_REVIEW.md"


@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_language_has_the_same_complete_wording(lang):
    keys = {f"headline.{key}" for key in HEADLINES} | {f"caveat.{key}" for key in CAVEATS}
    assert keys <= set(PHRASES[lang]) and set(PHRASES[lang]) == set(PHRASES["pcm"])
    for key, text in PHRASES[lang].items():
        fields = [name for _, name, _, _ in string.Formatter().parse(text) if name]
        assert fields == {"according_to": ["by"], "check": ["question"]}.get(key, [])


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_card_has_all_its_labels_and_a_native_speaker_is_asked_about_each(lang):
    _, response, _ = _multilingual(lang)
    labels = local_wording(response)["labels"]
    assert set(labels) == {"your_answer", "official_documents", "never_guess", "answer_for", "words_meaning",
                           "where_from", "official_source", "notice", "listen"}
    assert all(labels.values()) and labels == card_labels(lang) and card_labels("en") is None
    title = {"pcm": "Pidgin", "ha": "Hausa", "yo": "Yoruba", "ig": "Igbo"}[lang]
    table = REVIEW.read_text(encoding="utf-8").split(f"\n## {title}\n")[1].split("\n## ")[0]
    assert [text for text in labels.values() if f"| {text} |" not in table] == []


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_translated_answer_is_spoken_in_that_language(lang):
    _, response, _ = _multilingual(lang)
    spoken = local_spoken_answer(response)
    assert spoken.startswith(PHRASES[lang]["according_to"].format(by="INEC") + TRANSLATIONS[lang])
    assert response.statements[0].text.text not in spoken
    assert local_wording(response)["headline"] == PHRASES[lang]["headline.answered"]


def test_a_rejected_translation_is_never_spoken():
    _, response, _ = _multilingual("yo", _translation("yo", "Kano 20 February 2027."))
    assert response.statements[0].translation is None
    assert local_spoken_answer(response) is None


@pytest.mark.parametrize("change", [{"temporal_status": "withdrawn"}, {"report_finding": PlainText(text="x", lang="en")}])
def test_a_note_without_local_wording_sends_the_answer_back_to_english(change):
    _, response, _ = _multilingual("ha")
    source = response.sources[0].model_copy(update=change)
    assert local_spoken_answer(response.model_copy(update={"sources": [source]})) is None


def test_a_note_about_which_records_apply_is_not_dropped():
    _, response, _ = _multilingual("ha")
    note = DisplayBlock(role="caveat", text=PlainText(text="These records describe withdrawn guidance.", lang="en"))
    assert local_spoken_answer(response.model_copy(update={"display": [*response.display, note]})) is None


def test_superseded_and_outdated_are_said():
    _, response, _ = _multilingual("ig")
    changed = response.model_copy(update={
        "sources": [response.sources[0].model_copy(update={"superseded": True})],
        "statements": [response.statements[0].model_copy(update={"outdated": True})]})
    spoken = local_spoken_answer(changed)
    assert PHRASES["ig"]["superseded"] in spoken and PHRASES["ig"]["outdated"] in spoken


def test_english_is_left_alone():
    _, response, _ = run(evidence=[official()])
    assert local_spoken_answer(response) is None and local_wording(response) is None
