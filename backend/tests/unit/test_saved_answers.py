"""Answers kept on a phone: which sources are still in use, and the common answers it may keep."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.db.base import Base
from app.db.models import (
    Assessment, AuditEvent, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report, ReportVersion,
    Source, Submission, User,
)
from app.main import app
from app.modules.ai import common_answers as texts
from app.services import saved_answers

NOW = datetime(2027, 1, 2, 9, tzinfo=timezone.utc)
BEFORE = NOW - timedelta(days=14)
CALENDAR_TEXT = "Presidential / National Assembly Election January 16, 2027. Governorship February 6, 2027."
VOTING_TEXT = "Polling units open nationwide at 8:30 AM and conclude at 2:30 PM."


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(saved_answers, "PAGES", {
        texts.CALENDAR: texts.fingerprint(CALENDAR_TEXT), texts.VOTING: texts.fingerprint(VOTING_TEXT)})
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'site.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (
        User, Source, Submission, Document, DocumentSupersession, Claim, ClaimCluster, EvidenceItem, Assessment,
        Report, ReportVersion, AuditEvent)])
    with Session(engine, expire_on_commit=False) as session:
        session.info["reviewer"] = reviewer = User(external_subject="r", role="reviewer")
        session.info["source"] = source = Source(
            name="INEC", base_url="https://www.inecnigeria.org", source_type="official", publisher="INEC",
            crawl_method="http", is_enabled=True, approved_at=BEFORE)
        session.add_all([reviewer, source])
        session.commit()
        yield session


def add_page(db, url, text, version=1, **more):
    page = Document(**{**dict(
        source_id=db.info["source"].id, title="Page", text_content=text, content_hash=uuid.uuid4().hex * 2,
        canonical_url=url, normalisation_version="t", retrieved_at=BEFORE, created_at=BEFORE, publisher="INEC",
        reviewed_by=db.info["reviewer"].id, reviewed_at=BEFORE, is_public=True, series_key=f"url-sha256:{url[-20:]}",
        version_number=version), **more})
    db.add(page)
    db.commit()
    return page


def both_pages(db):
    return add_page(db, texts.CALENDAR, CALENDAR_TEXT), add_page(db, texts.VOTING, VOTING_TEXT)


def test_a_page_in_use_stays_and_an_unknown_one_is_gone(db):
    page, unknown = add_page(db, texts.CALENDAR, CALENDAR_TEXT), uuid.uuid4()
    assert saved_answers.gone(db, [page.id, unknown], NOW) == [unknown]
    assert saved_answers.gone(db, [], NOW) == []


def test_a_page_replaced_by_a_newer_copy_is_gone(db):
    old = add_page(db, texts.CALENDAR, CALENDAR_TEXT)
    waiting = add_page(db, texts.CALENDAR, "New text", version=2, is_public=False, reviewed_by=None, reviewed_at=None)
    assert saved_answers.gone(db, [old.id], NOW) == []  # a copy that nobody has approved replaces nothing
    waiting.is_public, waiting.reviewed_by, waiting.reviewed_at = True, db.info["reviewer"].id, NOW
    db.commit()
    assert saved_answers.gone(db, [old.id, waiting.id], NOW) == [old.id]


def test_a_page_replaced_by_another_notice_is_gone(db):
    old, new = both_pages(db)
    db.add(DocumentSupersession(older_document_id=old.id, newer_document_id=new.id, provenance="review",
                                approved_at=BEFORE, approved_by=db.info["reviewer"].id, effective_at=BEFORE,
                                created_at=BEFORE))
    db.commit()
    assert saved_answers.gone(db, [old.id, new.id], NOW) == [old.id]


def test_a_withdrawn_page_and_a_source_that_is_switched_off_are_gone(db):
    page, other = both_pages(db)
    page.is_public = False
    db.commit()
    assert saved_answers.gone(db, [page.id, other.id], NOW) == [page.id]
    db.info["source"].is_enabled = False
    db.commit()
    assert set(saved_answers.gone(db, [page.id, other.id], NOW)) == {page.id, other.id}


def test_the_last_change_is_the_newest_approval_or_withdrawal(db):
    assert saved_answers.changed_at(db) is None
    page, _ = both_pages(db)
    assert saved_answers.changed_at(db) == BEFORE
    db.add(AuditEvent(actor_type="user", event_type="document.withdrawn", entity_type="document", entity_id=page.id,
                      event_payload_json={}, created_at=NOW))
    db.commit()
    assert saved_answers.changed_at(db) == NOW


def test_common_answers_are_english_only_until_a_native_speaker_approves(db):
    both_pages(db)
    found = saved_answers.common_answers(db, NOW)
    assert [answer["id"] for answer in found] == [f"{name}.en" for name in texts.COMMON]
    assert all(answer["sources"] and answer["recording_url"] is None for answer in found)
    assert "16 January 2027" in found[0]["text"]


def test_a_text_in_another_language_needs_an_approval(db, monkeypatch):
    both_pages(db)
    draft = texts.Common(pages=(texts.CALENDAR,), last_day=date(2027, 1, 16),
                         ask={"en": ("When?",), "ha": ("Yaushe?",)}, say={"en": "16 January 2027.", "ha": "16."})
    monkeypatch.setattr(saved_answers, "COMMON", {"x": draft})
    assert [answer["language"] for answer in saved_answers.common_answers(db, NOW)] == ["en"]
    approved = texts.Common(**{**draft.__dict__, "checked": {"ha": "speaker 1, 2027-01-02"}})
    monkeypatch.setattr(saved_answers, "COMMON", {"x": approved})
    assert [(answer["language"], answer["english"]) for answer in saved_answers.common_answers(db, NOW)] == [
        ("en", "16 January 2027."), ("ha", "16 January 2027.")]


def test_a_common_answer_stops_when_its_page_changes_or_its_day_has_passed(db):
    both_pages(db)
    after_president = datetime(2027, 1, 16, 23, 30, tzinfo=timezone.utc)  # already the 17th in Nigeria
    assert "president.en" not in [a["id"] for a in saved_answers.common_answers(db, after_president)]
    assert saved_answers.common_answers(db, datetime(2027, 2, 7, 9, tzinfo=timezone.utc)) == []
    add_page(db, texts.CALENDAR, "Presidential election moved", version=2)
    assert [a["id"] for a in saved_answers.common_answers(db, NOW)] == ["fingerprint.en"]


def test_an_older_copy_that_is_still_public_does_not_stop_the_common_answers(db):
    """On the live site the first copy of both pages is still public; only the newest counts."""
    add_page(db, texts.CALENDAR, "An earlier wording")
    add_page(db, texts.CALENDAR, CALENDAR_TEXT, version=2)
    add_page(db, texts.VOTING, VOTING_TEXT)
    assert len(saved_answers.common_answers(db, NOW)) == len(texts.COMMON)


def test_common_answers_say_nothing_about_collecting_a_voter_card():
    said = " ".join(text for common in texts.COMMON.values() for text in common.say.values())
    assert "collect" not in said and "December" not in said


def test_the_two_addresses(db):
    page, _ = both_pages(db)
    app.dependency_overrides[get_db] = lambda: db
    try:
        client, unknown = TestClient(app), str(uuid.uuid4())
        checked = client.post("/api/v1/saved-answers/check", json={"evidence_ids": [str(page.id), unknown]})
        assert checked.status_code == 200
        assert checked.json()["data"]["gone"] == [unknown]
        assert checked.json()["data"]["changed_at"].startswith("2026-12-19")
        assert client.post("/api/v1/saved-answers/check", json={"evidence_ids": ["a question"]}).status_code == 422
        too_many = {"evidence_ids": [str(uuid.uuid4()) for _ in range(501)]}
        assert client.post("/api/v1/saved-answers/check", json=too_many).status_code == 422
        assert client.get("/api/v1/saved-answers/common").status_code == 200
    finally:
        app.dependency_overrides.clear()
