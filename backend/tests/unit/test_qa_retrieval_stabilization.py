"""Regression tests for retrieval stabilisation: stopwords, ranking,
multilingual query normalization and correction supersession.
"""

import datetime
import hashlib
import json
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

import app.services.qa_retrieval as retrieval_module
from app.db.base import Base
from app.db.models import Assessment, Claim, Document, DocumentSupersession, Report, ReportVersion, Source, User
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from types import SimpleNamespace

from app.services.qa_retrieval import (
    RetrievalTimeout,
    RetrievalUnavailable,
    _begin_retrieval,
    retrieve_qa_evidence,
    retrieve_qa_evidence_resilient,
)


def _db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[
        Source.__table__, Document.__table__, DocumentSupersession.__table__,
        Claim.__table__, Assessment.__table__, Report.__table__,
        ReportVersion.__table__, User.__table__,
    ])
    return sessionmaker(bind=engine, expire_on_commit=False)()


def _source(db, name="INEC"):
    row = Source(
        name=name, base_url="https://inecnigeria.org", publisher=name,
        source_type="official", crawl_method="http", is_enabled=True,
        approved_at=datetime.datetime.now(datetime.timezone.utc),
    )
    db.add(row)
    db.flush()
    return row


def _doc(db, source, title, text, retrieved_at, content_hash=None):
    reviewer = User(external_subject="document-reviewer-" + uuid.uuid4().hex, role="reviewer")
    db.add(reviewer)
    db.flush()
    row = Document(
        source_id=source.id, canonical_url=f"https://inecnigeria.org/{uuid.uuid4()}",
        title=title, publisher=source.publisher, published_at=retrieved_at,
        retrieved_at=retrieved_at, language="en", content_type="text/html",
        text_content=text,
        content_hash=content_hash or hashlib.sha256(text.encode()).hexdigest(),
        normalisation_version="test", reviewed_by=reviewer.id, reviewed_at=retrieved_at, is_public=True,
    )
    db.add(row)
    db.flush()
    return row


def _request(*queries, as_of=None):
    return RetrievalRequest(
        question_id=uuid.uuid4(),
        queries=list(queries),
        scopes=["official_source", "published_report"],
        include_review_status=True,
        as_of=as_of or datetime.datetime.now(datetime.timezone.utc),
    )


def test_stopwords_and_recent_noise_do_not_displace_relevant_evidence():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    relevant = _doc(
        db, source, "Polling hours",
        "Polling units open at 8:30 AM and close at 2:30 PM on election day.",
        now - datetime.timedelta(days=1),
    )
    for index in range(8):
        _doc(
            db, source, f"Logistics notice {index}",
            "INEC held a logistics meeting for polling unit officials and election materials.",
            now - datetime.timedelta(minutes=index),
        )
    db.commit()

    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(text="What time do polling units open on election day?",
                       language="en", origin="original_question"),
        RetrievalQuery(text="polling units opening time election day",
                       language="en", origin="model_rewrite"),
    ))

    keys = [str(item.evidence_id) for item in items]
    assert str(relevant.id) in keys
    assert keys[0] == str(relevant.id)
    db.close()


def test_english_retrieval_rewrite_is_used_for_non_english_question():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    relevant = _doc(
        db, source, "Polling hours",
        "Polling units open at 8:30 AM and close at 2:30 PM on election day.",
        now,
    )
    db.commit()

    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(
            text="Kedu mgbe ebe ịtụ vootu na-emeghe n'ụbọchị ntuli aka?",
            language="ig", origin="original_question",
        ),
        RetrievalQuery(text="polling units opening time election day",
                       language="en", origin="model_rewrite"),
    ))

    assert [str(item.evidence_id) for item in items][0] == str(relevant.id)
    db.close()


def test_newer_report_version_is_current_and_older_is_superseded():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    doc = _doc(db, source, "Source", "The 2027 presidential election date.", now)
    user = User(external_subject="auditor")
    db.add(user)
    claim = Claim(
        document_id=doc.id, claim_text="When is the 2027 presidential election?",
        normalised_claim="when is the 2027 presidential election?",
        claim_hash="claim", topic="audit", extraction_method="test",
    )
    db.add(claim)
    db.flush()
    old_assessment = Assessment(
        claim_id=claim.id, version=1, label="SUPPORTED",
        summary="The election is on 20 February 2027.", status="approved",
        model_provider="test", model_name="fixture", prompt_version="test",
    )
    new_assessment = Assessment(
        claim_id=claim.id, version=2, label="SUPPORTED",
        summary="Correction: the election is on 16 January 2027.", status="approved",
        model_provider="test", model_name="fixture", prompt_version="test",
    )
    db.add_all([old_assessment, new_assessment])
    db.flush()
    report = Report(
        claim_id=claim.id, current_assessment_id=new_assessment.id,
        visibility="public", publication_status="published", published_at=now,
    )
    db.add(report)
    db.flush()
    old_version = ReportVersion(
        report_id=report.id, version_number=1, assessment_id=old_assessment.id,
        public_payload_json={"label": "SUPPORTED",
                             "summary": "The election is on 20 February 2027."},
        canonical_hash="old", published_by=user.id,
        published_at=now - datetime.timedelta(days=14),
    )
    new_version = ReportVersion(
        report_id=report.id, version_number=2, assessment_id=new_assessment.id,
        public_payload_json={"label": "SUPPORTED",
                             "summary": "Correction: the election is on 16 January 2027."},
        canonical_hash="new", published_by=user.id, published_at=now,
    )
    db.add_all([old_version, new_version])
    db.commit()

    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(text="What is the current 2027 presidential election date?",
                       language="en", origin="original_question"),
    ))
    by_id = {item.evidence_id: item for item in items}
    assert new_version.id in by_id
    assert by_id[new_version.id].superseded is False
    assert old_version.id in by_id
    assert by_id[old_version.id].superseded is True
    assert items.index(by_id[new_version.id]) < items.index(by_id[old_version.id])
    earlier = _request(RetrievalQuery(text="2027 presidential election", language="en", origin="original_question"),
                       as_of=now - datetime.timedelta(days=1))
    earlier_items = {item.evidence_id: item for item in retrieve_qa_evidence(db, earlier)}
    assert not earlier_items[old_version.id].superseded and new_version.id not in earlier_items
    db.close()


def test_unpublished_report_is_not_returned():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    doc = _doc(db, source, "Source", "Draft material.", now)
    user = User(external_subject="auditor")
    db.add(user)
    claim = Claim(
        document_id=doc.id, claim_text="Draft verdict about the election",
        normalised_claim="draft verdict about the election",
        claim_hash="draft", topic="audit", extraction_method="test",
    )
    db.add(claim)
    db.flush()
    assessment = Assessment(
        claim_id=claim.id, version=1, label="CONTRADICTED", summary="Draft",
        status="draft", model_provider="test", model_name="fixture",
        prompt_version="test",
    )
    db.add(assessment)
    db.flush()
    report = Report(
        claim_id=claim.id, current_assessment_id=assessment.id,
        visibility="public", publication_status="draft", published_at=None,
    )
    db.add(report)
    db.flush()
    draft_version = ReportVersion(
        report_id=report.id, version_number=1, assessment_id=assessment.id,
        public_payload_json={"label": "CONTRADICTED", "summary": "Draft"},
        canonical_hash="draft", published_by=user.id, published_at=now,
    )
    db.add(draft_version)
    db.commit()

    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(text="draft verdict election", language="en",
                       origin="original_question"),
    ))
    assert draft_version.id not in {item.evidence_id for item in items}
    db.close()


def test_retrieval_timeout_is_sanitized(monkeypatch):
    db = _db()

    def timeout(*args, **kwargs):
        raise TimeoutError("private database detail")

    monkeypatch.setattr(retrieval_module, "retrieve_qa_evidence", timeout)
    with pytest.raises(RetrievalTimeout) as caught:
        retrieve_qa_evidence_resilient(db, _request(
            RetrievalQuery(text="polling units", language="en",
                           origin="original_question"),
        ))
    assert "private database detail" not in str(caught.value)
    db.close()


def test_transient_database_error_retries_then_returns_unavailable(monkeypatch):
    db = _db()
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(1)
        raise OperationalError("SELECT 1", {}, Exception("connection lost"))

    monkeypatch.setattr(retrieval_module, "retrieve_qa_evidence", unavailable)
    with pytest.raises(RetrievalUnavailable):
        retrieve_qa_evidence_resilient(db, _request(
            RetrievalQuery(text="polling units", language="en",
                           origin="original_question"),
        ), max_attempts=2)
    assert len(calls) == 2
    db.close()


def test_title_only_official_document_is_retrieved():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    titled = _doc(
        db, source, "Revised 2027 Presidential Timetable",
        "The current election date is published in this notice.", now,
    )
    db.commit()
    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(text="revised 2027 presidential timetable", language="en",
                       origin="original_question"),
    ))
    assert str(titled.id) in {str(item.evidence_id) for item in items}
    db.close()


def test_official_document_supersession_is_marked():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    old = _doc(db, source, "Polling hours 2023",
               "Polling stations open at 8:00am and close at 2:00pm.",
               now - datetime.timedelta(days=700))
    new = _doc(db, source, "Polling hours 2026",
               "Polling units open at 8:30am and close at 2:30pm.", now)
    db.add(DocumentSupersession(
        older_document_id=old.id, newer_document_id=new.id,
        approved_at=now, approved_by=uuid.uuid4(), effective_at=now, reason="explicit official correction",
        provenance="test",
    ))
    db.commit()
    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(text="current polling hours", language="en",
                       origin="original_question"),
    ))
    by_id = {item.evidence_id: item for item in items}
    assert by_id[old.id].superseded is True
    assert by_id[new.id].superseded is False
    db.close()


def test_duplicate_documents_are_deduplicated_by_content_hash():
    db = _db()
    source = _source(db)
    now = datetime.datetime.now(datetime.timezone.utc)
    digest = "duplicate-hash"
    first = _doc(db, source, "Polling hours A",
                 "Polling units open at 8:30am.", now, content_hash=digest)
    second = _doc(db, source, "Polling hours B",
                  "Polling units open at 8:30am.", now, content_hash=digest)
    db.commit()
    items = retrieve_qa_evidence(db, _request(
        RetrievalQuery(text="polling units open 8:30am", language="en",
                       origin="original_question"),
    ))
    ids = {item.evidence_id for item in items}
    assert len([value for value in (first.id, second.id) if value in ids]) == 1
    db.close()


def test_pooler_rejecting_isolation_falls_back_instead_of_failing():
    """Supabase/Supavisor transaction mode may reject session isolation changes.

    Retrieval is read-only: falling back to the pooler's default isolation must
    not fail the request; the per-transaction statement timeout still applies.
    """
    class Bind:
        dialect = SimpleNamespace(name="postgresql")

    class PoolerSession:
        def __init__(self):
            self.rolled_back = False
            self.statements = []

        def get_bind(self):
            return Bind()

        def in_transaction(self):
            return False

        def connection(self, **kwargs):
            raise OperationalError("SET SESSION CHARACTERISTICS", {}, Exception("pooler rejected SET"))

        def rollback(self):
            self.rolled_back = True

        def execute(self, statement, params=None):
            self.statements.append(str(statement))
            return None

    db = PoolerSession()
    _begin_retrieval(db, 5000)
    assert db.rolled_back is True
    assert any("set_config" in statement for statement in db.statements)


# --- sanitized retrieval diagnostics -----------------------------------------


class _SQLStateError(Exception):
    """Stands in for a psycopg exception carrying a SQLSTATE."""

    def __init__(self, sqlstate):
        super().__init__("raw provider message must never be logged")
        self.sqlstate = sqlstate


def _db_error(sqlstate=None, message="SELECT secret FROM documents; postgresql://user:pass@host/db"):
    from sqlalchemy.exc import ProgrammingError

    orig = _SQLStateError(sqlstate) if sqlstate else Exception("raw provider detail")
    return ProgrammingError(message, {}, orig)


def test_error_metadata_is_sanitized_and_classifies_retryability():
    from app.services.qa_retrieval import _error_metadata, _is_retryable, _mark_stage

    for state, retryable in [
        ("42P01", False), ("42703", False), ("42501", False), ("25001", False),
        ("08006", True), ("40001", True), ("57P01", True), ("55P03", True),
    ]:
        error = _db_error(state)
        assert _is_retryable(error) is retryable
    assert _is_retryable(_db_error(None)) is False

    error = _db_error("42703")
    _mark_stage(error, "retrieval")
    metadata = _error_metadata(error, "setup")
    assert metadata["error_type"] == "ProgrammingError"
    assert metadata["orig_type"] == "_SQLStateError"
    assert metadata["sqlstate"] == "42703"
    assert metadata["stage"] == "retrieval"
    assert metadata["retryable"] is False
    serialized = json.dumps(metadata)
    assert "secret" not in serialized.lower()
    assert "SELECT" not in serialized and "postgresql://" not in serialized


def test_retrieval_unavailable_logs_sanitized_metadata_and_preserves_cause(monkeypatch, caplog):
    import logging

    db = _db()
    error = _db_error("42703")

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(retrieval_module, "retrieve_qa_evidence", fail)
    with caplog.at_level(logging.WARNING, logger="app.services.qa_retrieval"):
        with pytest.raises(RetrievalUnavailable) as caught:
            retrieve_qa_evidence_resilient(db, _request(
                RetrievalQuery(text="polling units", language="en",
                               origin="original_question"),
            ), max_attempts=2)
    db.close()

    assert caught.value.__cause__ is error  # original exception preserved internally
    assert caught.value.sqlstate == "42703"
    assert caught.value.stage == "retrieval"
    assert caught.value.retryable is False

    records = [r for r in caplog.records if r.getMessage() in {
        "qa.retrieval.retry", "qa.retrieval.unavailable"}]
    assert [r.getMessage() for r in records] == ["qa.retrieval.retry", "qa.retrieval.unavailable"]
    for record in records:
        assert record.retrieval["error_type"] == "ProgrammingError"
        assert record.retrieval["sqlstate"] == "42703"
        assert record.retrieval["stage"] == "retrieval"
        assert record.retrieval["retryable"] is False
    assert "raw provider message" not in caplog.text
    assert "postgresql://" not in caplog.text
    assert "SELECT secret" not in caplog.text


def test_json_formatter_emits_only_allowlisted_retrieval_fields():
    import json as jsonlib
    import logging

    from app.core.logging import JSONFormatter

    record = logging.LogRecord(
        "app.services.qa_retrieval", logging.WARNING, __file__, 1,
        "qa.retrieval.retry", (), None,
    )
    record.retrieval = {
        "attempt": 1, "max_attempts": 2, "error_type": "ProgrammingError",
        "sqlstate": "42703", "stage": "retrieval", "retryable": False,
        "raw_exception": "SELECT secret FROM documents",
        "connection_string": "postgresql://user:pass@host/db",
    }
    payload = jsonlib.loads(JSONFormatter().format(record))
    assert payload["retrieval"] == {
        "attempt": 1, "max_attempts": 2, "error_type": "ProgrammingError",
        "sqlstate": "42703", "stage": "retrieval", "retryable": False,
    }
    rendered = jsonlib.dumps(payload)
    assert "secret" not in rendered.lower() and "postgresql://" not in rendered


def test_isolation_fallback_logs_safe_stage_and_sqlstate(caplog):
    import logging
    from sqlalchemy.exc import OperationalError

    class Bind:
        dialect = SimpleNamespace(name="postgresql")

    class PoolerSession:
        def get_bind(self):
            return Bind()

        def in_transaction(self):
            return False

        def connection(self, **kwargs):
            raise OperationalError("SET SESSION CHARACTERISTICS", {}, _SQLStateError("0A000"))

        def rollback(self):
            return None

        def execute(self, statement, params=None):
            return None

    with caplog.at_level(logging.WARNING, logger="app.services.qa_retrieval"):
        _begin_retrieval(PoolerSession(), 5000)
    records = [r for r in caplog.records if r.getMessage() == "qa.retrieval.isolation_fallback"]
    assert len(records) == 1
    assert records[0].retrieval["stage"] == "isolation"
    assert records[0].retrieval["sqlstate"] == "0A000"
    assert records[0].retrieval["retryable"] is False
    assert "raw provider message" not in caplog.text
