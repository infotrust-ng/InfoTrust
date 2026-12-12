"""Opt-in PostgreSQL acquisition probes (Phase 5A prepared + Phase 5A.1 additions).

Uses the disposable-schema fixture from test_temporal_postgres. Without the explicit
PHASE3_TEST_DATABASE_URL disposable DSN every test skips before touching a database.
The first two tests are the Phase 5A prepared probes, kept verbatim in behaviour.
"""
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.security import Principal, Role
from app.db.models import AuditEvent, Document, DocumentSupersession, Source, SourceFetch
from app.services.document_lifecycle import ReviewedScope, approve_document, decide_edge, propose, review_digest
from app.services.fetcher import FetchResult
from app.services.source_registry import crawl_source, fetch_and_record
from tests.integration.test_temporal_postgres import disposable  # noqa: F401 -- registered pytest fixture

URL = "https://fixture.example.invalid/notice"


def source_id(engine):
    with Session(engine) as db:
        source = Source(name="Local fixture", base_url=URL,
                        source_type="official", publisher="Local fixture", crawl_method="http",
                        allowed_domains=["fixture.example.invalid"],
                        approved_at=datetime.now(timezone.utc) - timedelta(days=1), is_enabled=True)
        db.add(source)
        db.commit()
        return source.id


def fetcher(text, barrier=None):
    def fetch(url, **kwargs):
        body = b"User-agent: *\nAllow: /" if url.endswith("/robots.txt") else text
        if barrier is not None and not url.endswith("/robots.txt"):
            barrier.wait(timeout=10)
        return FetchResult(url, url, 200, "text/plain", None, None, body, hashlib.sha256(body).hexdigest(), 1)
    return fetch


def crawl(db, source, text):
    return crawl_source(db, source, fetch=fetcher(text), pace=lambda _: None)


def test_identical_and_changed_acquisition_remain_private(disposable):
    engine, migrate = disposable
    migrate("head")
    source = source_id(engine)
    with Session(engine) as db:
        first = b"Fixture commission released an election schedule."
        for body in (first, first, first + b" The notice has changed."):
            crawl(db, source, body)
    with Session(engine) as db:
        docs = db.scalars(select(Document).where(Document.source_id == source)).all()
        assert len(docs) == 2
        assert len({doc.content_hash for doc in docs}) == 2
        assert all(not doc.is_public and doc.reviewed_by is None for doc in docs)
        assert all(doc.series_key and doc.version_number for doc in docs)
        assert len({doc.series_key for doc in docs}) == 1
        assert len({doc.version_number for doc in docs}) == 2


def test_failed_success_bookkeeping_rolls_back_content(disposable):
    engine, migrate = disposable
    migrate("head")
    source = source_id(engine)

    def fail_final_flush(session, *_):
        if any(isinstance(obj, Source) and obj.last_success_at is not None for obj in session.dirty):
            raise RuntimeError("controlled fixture failure")

    with Session(engine) as db:
        event.listen(db, "before_flush", fail_final_flush)
        with pytest.raises(RuntimeError, match="controlled fixture"):
            crawl(db, source, b"Fixture commission released an election schedule.")
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(func.count(Document.id)).where(Document.source_id == source)) == 0
        assert db.scalar(select(func.count(SourceFetch.id)).where(
            SourceFetch.source_id == source, SourceFetch.result_status == "changed")) == 0


@pytest.mark.parametrize("bodies", [
    [b"Identical concurrent notice."] * 4,
    [b"Concurrent notice A.", b"Concurrent notice B.", b"Concurrent notice C.", b"Concurrent notice D."],
])
def test_concurrent_acquisitions_allocate_unique_versions(disposable, bodies):
    engine, migrate = disposable
    migrate("head")
    source = source_id(engine)
    barrier = threading.Barrier(len(bodies))

    def worker(body):
        with Session(engine) as db:
            fetch_and_record(db, db.get(Source, source), URL, fetch=fetcher(body, barrier))

    with ThreadPoolExecutor(len(bodies)) as pool:
        list(pool.map(worker, bodies))
    with Session(engine) as db:
        docs = db.scalars(select(Document).where(Document.source_id == source)
                          .order_by(Document.version_number)).all()
        # Contiguous, unique, private versions. A distinct-bytes worker that takes the lock
        # after a later-retrieved version is recorded STALE_ACQUISITION/not_staged by design.
        assert [d.version_number for d in docs] == list(range(1, len(docs) + 1))
        assert 1 <= len(docs) <= len(set(bodies))
        assert len({d.series_key for d in docs}) == 1 and len({d.content_hash for d in docs}) == len(docs)
        assert all(not d.is_public and d.reviewed_by is None for d in docs)
        staged = db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.event_type == "document.version.staged"))
        assert staged == len(docs)
        outcomes = db.scalars(select(SourceFetch.result_status).where(SourceFetch.requested_url == URL)).all()
        assert len(outcomes) == len(bodies) and "failed" not in outcomes
        if len(set(bodies)) == 1:
            assert len(docs) == 1


def test_concurrent_approvals_record_one_decision(disposable):
    engine, migrate = disposable
    migrate("head")
    source = source_id(engine)
    with Session(engine) as db:
        crawl(db, source, b"Fixture approval lock notice.")
        doc = db.scalars(select(Document).where(Document.source_id == source)).one()
        digest, doc_id = review_digest(doc), doc.id
        scope = ReviewedScope(series_key=doc.series_key, version_number=1, jurisdiction="ward", election_type="test")
    barrier = threading.Barrier(2)

    def decide(subject):
        with Session(engine) as db:
            barrier.wait(timeout=10)
            try:
                approve_document(db, doc_id, Principal(subject, Role.REVIEWER), subject, scope,
                                 expected_review_digest=digest)
                db.commit()
                return "ok"
            except ValueError:
                db.rollback()
                return "conflict"

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(decide, ["reviewer-a", "reviewer-b"]))
    with Session(engine) as db:
        approved = db.get(Document, doc_id)
        events = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "document.approved")).all()
        assert approved.is_public and approved.reviewed_by is not None
        assert len(events) == 1 and events[0].actor_id == approved.reviewed_by
        assert "ok" in outcomes


def test_correction_relationship_over_crawled_versions(disposable):
    engine, migrate = disposable
    migrate("head")
    source = source_id(engine)
    reviewer = Principal("pg-reviewer", Role.REVIEWER)
    with Session(engine) as db:
        crawl(db, source, b"Original crawled guidance.")
        crawl(db, source, b"Corrected crawled guidance.")
        old, new = db.scalars(select(Document).where(Document.source_id == source)
                              .order_by(Document.version_number)).all()
        for doc, replacement in ((old, False), (new, True)):
            scope = ReviewedScope(series_key=doc.series_key, version_number=doc.version_number,
                                  jurisdiction="ward", election_type="test", replacement_only=replacement)
            approve_document(db, doc.id, reviewer, "pg", scope, expected_review_digest=review_digest(doc))
        edge = propose(db, old.id, new.id, datetime.now(timezone.utc) - timedelta(minutes=1), "explicit", "fix")
        db.commit()
        decide_edge(db, edge.id, "approve", reviewer, "pg-edge")
        db.commit()
        assert db.get(DocumentSupersession, edge.id).approved_by is not None
