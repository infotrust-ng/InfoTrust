"""Endpoint-level language routing and translation wiring tests.

These use deterministic fixture providers; they do not prove live Gemini
language or translation quality.
"""

import datetime
import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.v1.qa as qa_api
from app.api.dependencies import get_db
from app.core.config import Settings
from app.db.base import Base
from app.db.models import User, Document, Source
from app.main import app
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.providers.language import MockLanguageProvider
from app.modules.ai.providers.qa import MockQAProvider
from app.modules.ai.providers.translation import MockTranslationProvider
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.tests.qa_fixtures import (
    EXCERPT,
    Q_TIME,
    STATEMENT,
    model_answer,
    understanding,
)
from app.modules.ai.translation import TranslationPipeline
from app.services.qa_retrieval import RetrievalTimeout, RetrievalUnavailable


class _FakeQAProvider:
    provider = "gemini"
    model = "test-model"
    mock = False

    def understand(self, request):
        raise AssertionError("not called")

    def answer(self, request):
        raise AssertionError("not called")


class _FakeLanguageProvider:
    provider = "gemini"
    model = "test-model"
    mock = False

    def identify(self, request):
        raise AssertionError("not called")


class _FakeTranslationProvider:
    provider = "gemini"
    model = "test-model"
    mock = False

    def translate(self, request):
        raise AssertionError("not called")


def _settings() -> Settings:
    return Settings(
        app_env="test",
        enable_dev_auth=True,
        jwt_dev_secret="test-only-secret",
        gemini_api_key="test-key",
        ai_mock_mode=False,
    )


def _db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    now = datetime.datetime.now(datetime.timezone.utc)
    source = Source(
        name="Independent National Electoral Commission",
        base_url="https://inecnigeria.org",
        publisher="INEC",
        source_type="official",
        crawl_method="http",
        is_enabled=True,
        approved_at=now,
    )
    db.add(source)
    db.flush()
    reviewer = User(external_subject="document-reviewer", role="reviewer")
    db.add(reviewer)
    db.flush()
    db.add(Document(
        source_id=source.id,
        canonical_url="https://inecnigeria.org/audit-fixture",
        title="Audit fixture",
        publisher="INEC",
        published_at=now,
        retrieved_at=now,
        language="en",
        content_type="text/html",
        text_content=EXCERPT,
        content_hash=hashlib.sha256(EXCERPT.encode()).hexdigest(),
        normalisation_version="test",
        reviewed_by=reviewer.id, reviewed_at=now, is_public=True,
    ))
    db.commit()
    return db


def test_get_qa_pipeline_wires_language_and_translation(monkeypatch):
    monkeypatch.setattr(qa_api, "create_gemini_qa_provider", lambda cfg, **limits: _FakeQAProvider())
    monkeypatch.setattr(qa_api, "GeminiLanguageProvider", lambda cfg: _FakeLanguageProvider())
    monkeypatch.setattr(qa_api, "GeminiTranslationProvider", lambda cfg: _FakeTranslationProvider())

    pipeline = qa_api.get_qa_pipeline(_settings())

    assert isinstance(pipeline.language_pipeline, LanguagePipeline)
    assert isinstance(pipeline.translation_pipeline, TranslationPipeline)
    assert pipeline.translation_pipeline.language_pipeline is pipeline.language_pipeline


def _client_with(pipeline, db):
    original = qa_api.get_qa_pipeline
    qa_api.get_qa_pipeline = lambda settings: pipeline
    app.dependency_overrides[get_db] = lambda: (yield db)
    return original


def _restore(original):
    qa_api.get_qa_pipeline = original
    app.dependency_overrides.clear()


def test_english_question_without_selected_language_reaches_retrieval(monkeypatch):
    detector = LanguagePipeline(MockLanguageProvider({Q_TIME: {
        "primary": "en", "languages": ["en"], "mixed": False,
        "confidence": 0.97, "uncertain": False,
    }}))
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(
        provider, language_pipeline=detector, allow_mock=True,
    )
    db = _db_session()
    original = _client_with(pipeline, db)
    try:
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/qa/ask", json={"text": Q_TIME},
        )
        body = response.json()["data"]
        assert response.status_code == 200
        assert body["outcome"] == "answered"
        assert body["language_source"] == "detected"
        assert body["original_language"] == "en"
        assert body["diagnostics"]["evidence_sent_to_model"]
    finally:
        _restore(original)
        db.close()


def _yoruba_translation():
    return {
        "source_language": "en",
        "target_language": "yo",
        "translated_text": "Àwọn ibùdó ìdìbò ní Kano máa ṣí ní 8:30 ní 20 February 2027.",
        "confidence": 0.9,
        "uncertain": False,
        "ambiguity_flags": [],
        "preservation": dict.fromkeys(
            ["names", "locations", "dates", "numbers", "negation", "attribution",
             "modality", "no_added_information"], "preserved",
        ),
        "abstained": False,
    }


def test_selected_language_gets_translated_answer_through_endpoint():
    translator = TranslationPipeline(
        MockTranslationProvider({(STATEMENT, "en", "yo"): _yoruba_translation()})
    )
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(
        provider, translation_pipeline=translator, allow_mock=True,
    )
    db = _db_session()
    original = _client_with(pipeline, db)
    try:
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/qa/ask", json={"text": Q_TIME, "selected_language": "yo"},
        )
        body = response.json()["data"]
        assert response.status_code == 200
        assert body["outcome"] == "answered"
        assert body["original_language"] == "yo"
        assert body["statements"][0]["translation"]["lang"] == "yo"
        assert "machine_translation" in [c["key"] for c in body["caveats"]]
    finally:
        _restore(original)
        db.close()


def test_detected_language_gets_translated_answer_through_endpoint():
    detector = LanguagePipeline(MockLanguageProvider({Q_TIME: {
        "primary": "yo", "languages": ["yo"], "mixed": False,
        "confidence": 0.95, "uncertain": False,
    }}))
    translator = TranslationPipeline(
        MockTranslationProvider({(STATEMENT, "en", "yo"): _yoruba_translation()})
    )
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(
        provider, language_pipeline=detector, translation_pipeline=translator,
        allow_mock=True,
    )
    db = _db_session()
    original = _client_with(pipeline, db)
    try:
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/qa/ask", json={"text": Q_TIME},
        )
        body = response.json()["data"]
        assert response.status_code == 200
        assert body["outcome"] == "answered"
        assert body["original_language"] == "yo"
        assert body["language_source"] == "detected"
        assert body["statements"][0]["translation"]["lang"] == "yo"
        assert "machine_translation" in [c["key"] for c in body["caveats"]]
    finally:
        _restore(original)
        db.close()


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (RetrievalTimeout("private timeout detail"), "RETRIEVAL_TIMEOUT"),
        (RetrievalUnavailable("private database detail"), "RETRIEVAL_UNAVAILABLE"),
        (RuntimeError("private unexpected detail"), "RETRIEVAL_UNAVAILABLE"),
    ],
)
def test_retrieval_failure_is_structured_and_never_answers(monkeypatch, error, code):
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(provider, allow_mock=True)
    db = _db_session()
    original = _client_with(pipeline, db)

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(qa_api, "retrieve_qa_evidence_resilient", fail)
    try:
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/qa/ask",
            json={"text": Q_TIME, "selected_language": "en"},
        )
        body = response.json()
        assert response.status_code == 503
        assert body["error"]["code"] == code
        assert "private" not in response.text
        assert provider.answer_requests == []
    finally:
        _restore(original)
        db.close()


def test_conflicting_reviewed_values_abstain_and_reach_reviewer_queue():
    from sqlalchemy import select
    from app.api.dependencies import current_principal
    from app.core.security import Principal, Role

    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(provider,allow_mock=True)
    db = _db_session()
    first = db.scalars(select(Document)).one()
    first.fact_key,first.fact_value = "polls.open","08:30"
    first.jurisdiction,first.election_type = "kano","general"
    second = Document(source_id=first.source_id, canonical_url=first.canonical_url+"/other",
        title=first.title, text_content=first.text_content.replace("8:30","9:00"),content_hash="f"*64,
        normalisation_version="test", is_public=True, reviewed_at=first.reviewed_at,reviewed_by=first.reviewed_by,
        published_at=first.published_at,retrieved_at=first.retrieved_at, fact_key="polls.open",fact_value="09:00",
        jurisdiction="kano",election_type="general")
    db.add(second)
    db.commit()
    original = _client_with(pipeline,db)
    try:
        with TestClient(app) as client:
            for _ in range(2):
                answer=client.post("/api/v1/qa/ask",json={"text":Q_TIME,"selected_language":"en"}).json()["data"]
                assert not answer["statements"] and not answer["diagnostics"]["evidence_sent_to_model"]
                assert "contradictory_evidence" in answer["diagnostics"]["evidence_gate"]["reasons"]
            app.dependency_overrides[current_principal]=lambda: Principal("reader",Role.PUBLIC_USER)
            assert client.get("/api/v1/review/evidence").status_code==403
            assert client.post(f"/api/v1/review/documents/{first.id}/approve").status_code==403
            app.dependency_overrides[current_principal]=lambda: Principal("reviewer",Role.REVIEWER)
            tickets=client.get("/api/v1/review/evidence").json()["data"]["conflicts"]
            assert len(tickets)==1 and len(tickets[0]["evidence_ids"])==2
    finally:
        _restore(original)
        db.close()


def test_groq_backup_is_wired_only_when_configured():
    from app.modules.ai.providers.groq import BackupLanguageProvider, BackupQAProvider

    plain = qa_api.get_qa_pipeline(_settings())
    assert not isinstance(plain.provider, BackupQAProvider)
    backed = qa_api.get_qa_pipeline(_settings().model_copy(update={"groq_api_key": "test-key"}))
    assert isinstance(backed.provider, BackupQAProvider)
    assert isinstance(backed.language_pipeline.provider, BackupLanguageProvider)


def test_rejected_document_leaves_the_queue_and_stays_private():
    from app.api.dependencies import current_principal
    from app.core.security import Principal, Role
    from app.db.models import AuditEvent

    db = _db_session()
    approved = db.query(Document).one()
    pending = Document(source_id=approved.source_id, canonical_url="https://inecnigeria.org/pending", title="Pending",
                       text_content="Menu", content_hash="e" * 64, normalisation_version="test", is_public=False,
                       series_key="s", version_number=1, retrieved_at=approved.retrieved_at)
    db.add(pending)
    db.commit()
    app.dependency_overrides[get_db] = lambda: (yield db)
    url = f"/api/v1/review/documents/{pending.id}"
    try:
        with TestClient(app) as client:
            app.dependency_overrides[current_principal] = lambda: Principal("reader", Role.PUBLIC_USER)
            body = {"expected_review_digest": "0" * 64, "reason": "Only download links"}
            assert client.post(url + "/reject", json=body).status_code == 403
            app.dependency_overrides[current_principal] = lambda: Principal("document-reviewer", Role.REVIEWER)
            queue = lambda: client.get("/api/v1/review/evidence").json()["data"]["pending_documents"]  # noqa: E731
            assert queue() == [str(pending.id)]
            assert client.post(url + "/reject", json=body).status_code == 409
            detail = client.get(url).json()["data"]
            assert detail["suggested_scope"]["jurisdiction"] == "nigeria"
            assert detail["suggested_scope"]["election_type"] == "general"
            assert "suggested_scope" not in detail["representation"]
            body["expected_review_digest"] = detail["review_digest"]
            assert client.post(url + "/reject", json={**body, "reason": "  "}).status_code == 422
            first = client.post(url + "/reject", json=body).json()["data"]
            again = client.post(url + "/reject", json=body).json()["data"]
            assert (first["already_rejected"], again["already_rejected"]) == (False, True)
            # The rejection time is stamped by the server; repeating it keeps the first time.
            assert first["rejected_at"] and again["rejected_at"] == first["rejected_at"]
            assert queue() == []
        db.refresh(pending)
        assert pending.is_public is False and pending.reviewed_at is None
        events = db.query(AuditEvent).filter_by(event_type="document.rejected").all()
        assert [e.event_payload_json["reason"] for e in events] == ["Only download links"]
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_ranking_scores_the_review_queue_for_reviewers_only():
    from app.api.dependencies import current_principal
    from app.core.security import Principal, Role

    db = _db_session()
    approved = db.query(Document).one()
    page = lambda url, text, h: Document(  # noqa: E731
        source_id=approved.source_id, canonical_url=url, title=url, text_content=text, content_hash=h * 64,
        normalisation_version="test", is_public=False, series_key=url, version_number=1,
        retrieved_at=approved.retrieved_at)
    useful = page("https://inecnigeria.org/faqs",
                  "Who is eligible to vote? Any Nigerian citizen who is 18 years of age or older and is "
                  "registered as a voter can vote in the 2027 elections.", "a")
    thin = page("https://inecnigeria.org/menu", "Home Menu Download", "b")
    db.add_all([thin, useful])
    db.commit()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        with TestClient(app) as client:
            app.dependency_overrides[current_principal] = lambda: Principal("reader", Role.PUBLIC_USER)
            assert client.get("/api/v1/review/evidence/ranking").status_code == 403
            app.dependency_overrides[current_principal] = lambda: Principal("document-reviewer", Role.REVIEWER)
            data = client.get("/api/v1/review/evidence/ranking").json()["data"]
            queue = client.get("/api/v1/review/evidence").json()["data"]["pending_documents"]
        items = data["items"]
        assert sorted(i["document_id"] for i in items) == sorted(queue)
        assert [i["document_id"] for i in items] == [str(useful.id), str(thin.id)]
        assert [i["rank"] for i in items] == [1, 2]
        assert items[0]["score"] > items[1]["score"]
        assert {"question": "Who can vote?", "new": True} in items[0]["covers"]
        assert "Answers none of the common voter questions." in items[1]["flags"]
        assert data["version"] == "review-rank-v2" and data["questions_total"] > 20
        # Advice only: the ranking never changes what a reviewer attests to.
        db.refresh(useful)
        assert useful.reviewed_at is None and useful.is_public is False
    finally:
        app.dependency_overrides.clear()
        db.close()
