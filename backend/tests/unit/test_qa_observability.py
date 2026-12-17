"""Phase 1: QA retrieval observability persistence contract."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.base import Base
from app.db.models import RetrievalCandidate, RetrievalRun
from app.modules.ai.qa_schemas import QAEvidence
from app.services.qa_observability import question_hash, record_retrieval_run


def _settings(**overrides) -> Settings:
    values = dict(
        app_env="test",
        enable_dev_auth=True,
        jwt_dev_secret="test-secret",
        qa_trace_enabled=True,
        qa_trace_store_text=False,
    )
    values.update(overrides)
    return Settings(**values)


def _session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine, tables=[RetrievalRun.__table__, RetrievalCandidate.__table__]
    )
    return sessionmaker(bind=engine, expire_on_commit=False)()


def _evidence() -> QAEvidence:
    return QAEvidence(
        evidence_id=uuid.uuid4(),
        kind="official_source",
        review_status="approved_source",
        publisher="INEC",
        url="https://www.inecnigeria.org/example",
        excerpt="Polls open at 8:30 am.",
        retrieved_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        content_hash="a" * 64,
        series_key="inec-calendar",
        version_number=2,
    )


class _Selection:
    def __init__(self, evidence: QAEvidence):
        self.selected = (evidence,)
        self.decisions = [
            SimpleNamespace(
                eligible=True,
                score=7.5,
                reasons=("matched",),
                to_dict=lambda: {
                    "evidence_id": str(evidence.evidence_id),
                    "eligible": True,
                    "reasons": ["matched"],
                    "score": 7.5,
                },
            )
        ]

    def to_dict(self):
        return {
            "selected": [str(self.selected[0].evidence_id)],
            "sufficient": True,
            "reasons": [],
        }


def test_trace_persists_candidates_without_question_or_excerpt():
    db = _session()
    evidence = _evidence()
    settings = _settings()
    run_id = record_retrieval_run(
        db,
        settings=settings,
        correlation_id="corr-1",
        question_id=uuid.uuid4(),
        question_text="When do polls open?",
        language="en",
        outcome="answered",
        candidates=[evidence],
        selection=_Selection(evidence),
        retrieval_ms=12.5,
        selection_ms=3.25,
        retriever="fts",
    )

    assert run_id is not None
    run = db.get(RetrievalRun, run_id)
    assert run is not None
    assert run.question_text is None
    assert run.question_hash == question_hash("When do polls open?")
    assert run.retriever == "fts"
    assert run.candidate_count == 1
    assert run.selected_count == 1
    candidate = db.scalars(
        select(RetrievalCandidate).where(RetrievalCandidate.run_id == run.id)
    ).one()
    assert candidate.evidence_id == evidence.evidence_id
    assert candidate.selected is True
    assert candidate.eligible is True
    assert candidate.metadata_json["content_hash"] == "a" * 64
    assert "excerpt" not in (candidate.metadata_json or {})
    assert candidate.scores_json["gate"]["score"] == 7.5


def test_trace_stores_question_text_only_when_opted_in():
    db = _session()
    evidence = _evidence()
    run_id = record_retrieval_run(
        db,
        settings=_settings(qa_trace_store_text=True),
        correlation_id="corr-2",
        question_id=uuid.uuid4(),
        question_text="When do polls open?",
        language="en",
        outcome="answered",
        candidates=[evidence],
        selection=_Selection(evidence),
    )
    run = db.get(RetrievalRun, run_id)
    assert run is not None
    assert run.question_text == "When do polls open?"


def test_disabled_trace_writes_nothing():
    db = _session()
    evidence = _evidence()
    run_id = record_retrieval_run(
        db,
        settings=_settings(qa_trace_enabled=False),
        correlation_id=None,
        question_id=None,
        question_text="x",
        language="en",
        outcome="unavailable",
        candidates=[],
        selection=None,
    )
    assert run_id is None
    assert db.scalars(select(RetrievalRun)).all() == []


def test_trace_failure_never_raises():
    class BrokenSession:
        def add(self, _value):
            raise RuntimeError("database went away")

        def flush(self):
            raise RuntimeError("database went away")

        def commit(self):
            raise RuntimeError("database went away")

        def rollback(self):
            pass

    assert record_retrieval_run(
        BrokenSession(),
        settings=_settings(),
        correlation_id="corr-3",
        question_id=None,
        question_text="x",
        language="en",
        outcome="unavailable",
        candidates=[],
        selection=None,
    ) is None
