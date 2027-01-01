"""Prepared texts are used only when approved, and only while their page is unchanged."""

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import qa
from app.core.config import Settings
from app.db.base import Base
from app.db.models import Document, DocumentSupersession, Source, User
from app.modules.ai import prepared_texts as texts
from app.modules.ai.qa_schemas import AnswerSource, QADiagnostics, QAResponse
from app.modules.ai.spoken_language import words_of
from app.services import voice as voice_service
from app.services.document_lifecycle import acquisition_series_key
from app.services.prepared_answers import prepared_answer

NOW = datetime(2027, 1, 8, 12, tzinfo=timezone.utc)
ALL = [(name, language) for name in texts.PREPARED for language in texts.LANGUAGES]
DATA = Path(__file__).parents[1] / "evals/official/data/inec_pages_20261219.json"


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (User, Source, Document, DocumentSupersession)])
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        source = Source(name="INEC", base_url="https://www.inecnigeria.org", source_type="official", publisher="INEC",
                        crawl_method="http", is_enabled=True, approved_at=NOW)
        reviewer = User(external_subject="r", role="reviewer")
        session.add_all([source, reviewer])
        session.flush()
        for page in json.loads(DATA.read_text())["pages"]:
            if page["url"] in texts.PAGES:
                session.add(_page(source.id, reviewer.id, page["url"], page["text"]))
        session.commit()
        yield session
    engine.dispose()


def _page(source, reviewer, url, text, version=1):
    return Document(source_id=source, title="t", text_content=text, canonical_url=url, content_hash=uuid.uuid4().hex * 2,
                    normalisation_version="t", retrieved_at=NOW, reviewed_by=reviewer, reviewed_at=NOW, is_public=True,
                    series_key=acquisition_series_key(url), version_number=version)


def _response(name, language, said=None, outcome="answered", caveats=(), **source):
    prepared = texts.PREPARED[name]
    cited = AnswerSource(**{"evidence_id": uuid.uuid4(), "kind": "official_source", "publisher": "INEC", "url": prepared.pages[-1],
                            "published_at": None, "retrieved_at": NOW, "superseded": False} | source)
    said = said or prepared.say["en"]
    text = lambda value: {"text": value, "lang": "en"}  # noqa: E731
    return QAResponse(
        question_id=uuid.uuid4(), original_question=prepared.ask[language][0], original_language=language,
        language_source="user_selected", outcome=outcome, headline=text("Here is what our sources say."), clarifications=[],
        statements=[{"text": text(said), "source_ids": [cited.evidence_id]}], sources=[cited],
        caveats=[{"key": key, "text": text(key)} for key in caveats],
        display=[{"role": "headline", "text": text("Here is what our sources say.")}, {"role": "statement", "text": text(said)}],
        display_recommendation="show", high_impact=False,
        diagnostics=QADiagnostics(codes=[], provider="t", model="t", understand_prompt_version="t", mock=False, elapsed_ms=0))


def _approve(monkeypatch, *keys):
    for name, language in keys or ALL:
        monkeypatch.setitem(texts.APPROVED, f"{name}.{language}", texts.code(name, language))


def _said(db, name="president", language="ha", question=None, now=NOW, **response):
    return prepared_answer(db, _response(name, language, **response), question or texts.PREPARED[name].ask[language][0], now)


# --- the texts ----------------------------------------------------------------------------------

def test_every_language_has_16_sentences_to_record_and_none_twice():
    for language in ("pcm", "ha", "yo", "ig"):
        said = texts.spoken_texts(language)
        assert len(said) == len(set(said.values())) == 16 and all(said.values())
        codes = {texts.code(name, language) for name in said}
        assert len(codes) == 16 and all(texts.PREPARED[name].ask[language][0] in said[f"check-{name}"] for name in texts.PREPARED)
    assert texts.spoken_texts("en") == {}


def test_there_are_25_texts_and_each_has_the_numbers_of_the_english_one():
    assert len(ALL) == 25
    numbers = lambda text: sorted(re.findall(r"\d+(?::\d+)?", text))  # noqa: E731
    for name, language in ALL:
        prepared = texts.PREPARED[name]
        assert numbers(prepared.say[language]) == numbers(prepared.say["en"]), (name, language)
        assert "INEC" in prepared.say[language] and len(prepared.ask[language]) >= 2


def test_no_wording_belongs_to_two_questions():
    asked = [(language, tuple(words_of(wording))) for name, language in ALL for wording in texts.PREPARED[name].ask[language]]
    assert len(set(asked)) == len(asked)
    letters = ["".join(words).replace("'", "") for language, words in asked if language != "en"]
    assert len(set(letters)) == len(letters)  # so the words alone say which language it is


def test_the_facts_are_on_the_approved_pages():
    pages = {page["url"]: page["text"] for page in json.loads(DATA.read_text())["pages"]}
    assert all(texts.fingerprint(pages[url]) == known for url, known in texts.PAGES.items())
    calendar, voting = pages[texts.CALENDAR], pages[texts.VOTING]
    assert "Presidential / National Assembly Election Nationwide (36 States & FCT) General Election January 16, 2027" in calendar
    assert "Election Participating States & State Constituencies Governorship February 6, 2027" in calendar
    assert "every voter on the queue on or before 2:30 PM is entitled to vote" in voting and "NO PVC, NO VOTING!" in voting
    assert "If fingerprint capture fails, facial recognition authentication is instantly deployed" in voting


def test_the_sheet_for_native_speakers_holds_every_text_with_its_code():
    sheet = (Path(__file__).parents[3] / "Docs/VOICE_PREPARED_ANSWERS.md").read_text(encoding="utf-8")
    assert texts.sheet().strip() in sheet, "run: python -m app.modules.ai.prepared_texts"


# --- approval -----------------------------------------------------------------------------------

def test_nothing_is_approved_that_the_owner_has_not_marked():
    """Change this list only together with ``APPROVED``, after the owner has said yes."""
    assert set(texts.APPROVED) == set()


@pytest.mark.parametrize("name,language", ALL)
def test_a_text_is_used_only_once_it_is_approved(db, monkeypatch, name, language):
    assert _said(db, name, language) is None
    other = next(item for item in ALL if item != (name, language))
    _approve(monkeypatch, other)
    assert _said(db, name, language) is None
    _approve(monkeypatch, (name, language))
    assert _said(db, name, language) == texts.PREPARED[name].say[language]


@pytest.mark.parametrize("what", ["say", "ask"])
def test_changing_a_text_cancels_its_approval_and_no_other(db, monkeypatch, what):
    _approve(monkeypatch)
    changed = getattr(texts.PREPARED["president"], what)
    monkeypatch.setitem(changed, "ha", changed["ha"] + (" Na gode." if what == "say" else ("Yaushe ne?",)))
    assert _said(db) is None and _said(db, language="yo") and _said(db, "governor")


def test_a_new_page_in_the_file_cancels_all_that_was_written_from_it(db, monkeypatch):
    _approve(monkeypatch)
    monkeypatch.setitem(texts.PAGES, texts.CALENDAR, texts.fingerprint("a new calendar"))
    assert [name for name in texts.PREPARED if texts.approved(name, "ha")] == ["fingerprint"]


# --- the source ---------------------------------------------------------------------------------

def _calendar(db):
    return db.query(Document).filter_by(canonical_url=texts.CALENDAR).one()


def _changed(db):
    _calendar(db).text_content += " The date has changed."


def _withdrawn(db):
    _calendar(db).is_public = False


def _not_reviewed(db):
    page = _calendar(db)
    page.reviewed_at = page.reviewed_by = None


def _switched_off(db):
    db.query(Source).one().is_enabled = False


def _newer_version(db):
    old = _calendar(db)
    db.add(_page(old.source_id, old.reviewed_by, old.canonical_url, "The election is on 23 January 2027.", 2))


def _corrected_by_another_page(db):
    old = _calendar(db)
    new = _page(old.source_id, old.reviewed_by, "https://www.inecnigeria.org/press/new-date", "New date: 23 January 2027.")
    db.add(new)
    db.flush()
    db.add(DocumentSupersession(older_document_id=old.id, newer_document_id=new.id, approved_at=NOW, provenance="t",
                                approved_by=old.reviewed_by, effective_at=NOW))


@pytest.mark.parametrize("change", [_changed, _withdrawn, _not_reviewed, _switched_off, _newer_version, _corrected_by_another_page])
def test_a_change_to_the_source_cancels_the_approval_in_every_language(db, monkeypatch, change):
    _approve(monkeypatch)
    assert all(_said(db, name, language) for name, language in ALL)
    change(db)
    db.commit()
    for name, language in ALL:
        if texts.CALENDAR in texts.PREPARED[name].pages or change is _switched_off:
            assert _said(db, name, language) is None, (name, language)
        else:
            assert _said(db, name, language)


def test_an_approved_text_is_used_while_its_source_is_unchanged_and_not_after_a_real_change(db, monkeypatch):
    """As on the live site: the first copy of the page, in other words, is still public beside the second."""
    _approve(monkeypatch)
    page = _calendar(db)
    page.version_number = 2
    text, source, reviewer, url = page.text_content, page.source_id, page.reviewed_by, page.canonical_url
    db.add(_page(source, reviewer, url, "An earlier wording of the calendar."))
    db.commit()

    def used():
        return {_said(db, "president", language) == texts.PREPARED["president"].say[language] for language in texts.LANGUAGES}

    assert used() == {True}
    waiting = _page(source, reviewer, url, text.replace("January 16", "January 23"), 3)
    assert waiting.text_content != text
    waiting.is_public, waiting.reviewed_at, waiting.reviewed_by = False, None, None
    db.add(waiting)
    db.commit()
    assert used() == {True}  # nobody has approved the new copy yet
    waiting.is_public, waiting.reviewed_at, waiting.reviewed_by = True, NOW, reviewer
    db.commit()
    assert used() == {False}  # INEC's page really says something else now
    db.add(_page(source, reviewer, url, text, 4))
    db.commit()
    assert used() == {True}  # the page is back to the words the text was written from


# --- any doubt ----------------------------------------------------------------------------------

@pytest.mark.parametrize("doubt", [
    {"question": "Yaushe ne zaɓen shugaban ƙasa a Kano?"},  # one word more is another question
    {"question": "Yaushe ne zaɓen gwamna?"},  # its date is not in this answer
    {"outcome": "partially_answered"}, {"outcome": "conflicting_evidence"},
    {"said": "The presidential election is on 23 January 2027."},  # the normal answer gives another date
    {"url": "https://www.inecnigeria.org/press/new-date"}, {"superseded": True}, {"temporal_status": "future"},
    {"caveats": ("outdated_evidence",)}, {"caveats": ("uncertain_answer",)},
    {"now": datetime(2027, 1, 16, 23, 30, tzinfo=timezone.utc)},  # 17 January in Nigeria
])
def test_any_doubt_leaves_the_normal_answer(db, monkeypatch, doubt):
    _approve(monkeypatch)
    assert _said(db, **doubt) is None


def test_tone_marks_capitals_and_punctuation_do_not_count(db, monkeypatch):
    _approve(monkeypatch)
    assert _said(db, language="yo", question="igba wo ni idibo aare") == texts.PREPARED["president"].say["yo"]
    assert _said(db, now=datetime(2027, 1, 16, 22, 30, tzinfo=timezone.utc))  # still election day


# --- in the answer ------------------------------------------------------------------------------

def _worded(db, response, *, entered_by="voice", **switches):
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="x", **switches)
    body = SimpleNamespace(entered_by=entered_by, text=response.original_question)
    return qa._worded(response, body, db, settings)


def test_an_approved_text_is_spoken_only_with_the_voice_on_and_written_otherwise(db, monkeypatch):
    monkeypatch.setattr(qa, "datetime", SimpleNamespace(now=lambda tz=None: NOW))
    response = _response("president", "ha", caveats=("translation_unavailable", "high_impact"))
    text = texts.PREPARED["president"].say["ha"]
    on_and_passed = {"voice_speak_hausa": True, "voice_computer_languages": "en,ha"}
    before = _worded(db, response, **on_and_passed)
    # Its translation failed. The English answer is shown, and not spoken to somebody who asked in Hausa.
    assert before["speech"] is None and before["local"]["answer"] is None
    _approve(monkeypatch)
    # Not even a computer voice that has passed says it: that takes a recording, or an approved clip.
    written = _worded(db, response, **on_and_passed)
    assert written["speech"] is None and written["local"]["answer"] == text
    with monkeypatch.context() as recorded:
        recorded.setattr(voice_service, "is_recorded", lambda *_: True)
        on = _worded(db, response, voice_speak_hausa=True)
    assert (on["speech"]["text"], on["speech"]["language"]) == (text, "ha")
    off = _worded(db, response)
    assert off["speech"] is None and off["local"]["answer"] == text
    # A person approved these words: only the other notice is left.
    assert len(before["local"]["caveats"]) == 2 and len(off["local"]["caveats"]) == 1
    typed = _worded(db, response, entered_by="keyboard", **on_and_passed)
    assert typed == before | {"speech": typed["speech"]} and typed["speech"]["language"] == "en"  # "Listen" reads what is shown


def test_a_failure_never_costs_the_answer(monkeypatch):
    monkeypatch.setattr(qa, "prepared_answer", lambda *_: 1 / 0)
    rolled_back = []
    data = _worded(SimpleNamespace(rollback=lambda: rolled_back.append(1)), _response("president", "en"))
    assert data["speech"]["text"].startswith("According to INEC") and rolled_back == [1]
