"""Phase 5A.1 regression matrix: crawler admission through private version registration.

Local fixtures only. Every fetch is a stub; no live source, database or queue is used.
Case numbers refer to the Phase 5A.1 regression matrix.
"""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.security import Principal, Role, create_dev_token
from app.db.base import Base
from app.db.models import AuditEvent, Claim, Document, DocumentSupersession, EvidenceItem, Source, SourceFetch, User
from app.main import app
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from app.services import document_lifecycle, source_registry
from app.services.document_lifecycle import (
    AcquisitionRejected,
    ReviewedScope,
    acquisition_series_key,
    approve_document,
    decide_edge,
    propose,
    register_acquisition,
    review_digest,
)
from app.services.evidence import approved_assessment_context
from app.services.fetcher import FetchResult
from app.services.qa_retrieval import retrieve_qa_evidence
from app.services.report_publication import _approved_evidence
from app.services.temporal_eligibility import current_document
from app.services.source_registry import crawl_source, fetch_and_record
from pdf_fixtures import make_pdf, text_at

BASE = "https://commission.example.invalid/notice"
ORIGINAL = (b"<html><head><title>Ward timetable</title></head><body><main><p>The fixture commission "
            b"published the local election timetable for the ward.</p></main></body></html>")
CHANGED = ORIGINAL.replace(b"published the local", b"published a revised local")
REVIEWER = Principal("fixture-reviewer", Role.REVIEWER)


def fetcher(body, *, content_type="text/html; charset=utf-8", final_url=None, calls=None):
    def fetch(url, **kwargs):
        if calls is not None:
            calls.append(url)
        if url.endswith("/robots.txt"):
            data = b"User-agent: *\nAllow: /\n"
            return FetchResult(url, url, 200, "text/plain", None, None, data, hashlib.sha256(data).hexdigest(), 1)
        return FetchResult(url, final_url or url, 200, content_type, None, None, body,
                           hashlib.sha256(body).hexdigest(), 1)
    return fetch


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'admission.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield session


def make_source(db, **overrides):
    values = dict(name="Fixture commission", base_url=BASE, publisher="Fixture publisher",
                  allowed_domains=["commission.example.invalid"], source_type="official", crawl_method="http",
                  rate_limit_per_minute=60, is_enabled=True,
                  approved_at=datetime.now(timezone.utc) - timedelta(days=1))
    values.update(overrides)
    source = Source(**values)
    db.add(source)
    db.commit()
    return source


def crawl(db, source, body, **kwargs):
    return crawl_source(db, source.id, fetch=fetcher(body, **kwargs), pace=lambda _: None)


def docs(db, source):
    return db.scalars(select(Document).where(Document.source_id == source.id)
                      .order_by(Document.version_number)).all()


def scope_for(doc, **overrides):
    values = dict(series_key=doc.series_key, version_number=doc.version_number,
                  jurisdiction="Fixture ward", election_type="fixture")
    values.update(overrides)
    return ReviewedScope(**values)


def approve(db, doc, principal=REVIEWER, **scope):
    approve_document(db, doc.id, principal, "fixture", scope_for(doc, **scope),
                     expected_review_digest=review_digest(doc))
    db.commit()


def qa_digests(db):
    request = RetrievalRequest(question_id=uuid.uuid4(), as_of=datetime.now(timezone.utc),
                               queries=[RetrievalQuery(text="local election timetable ward", language="en",
                                                       origin="original_question")])
    return [item.content_hash for item in retrieve_qa_evidence(db, request)]


def evidence_for(db, doc):
    claim = db.scalars(select(Claim).where(Claim.document_id == doc.id)).first()
    if claim is None:
        claim = Claim(document_id=doc.id, claim_text="fixture", normalised_claim="fixture",
                      claim_hash=hashlib.sha256(doc.id.bytes).hexdigest(), impact_level="medium",
                      extraction_method="fixture")
        db.add(claim)
        db.flush()
    db.add(EvidenceItem(claim_id=claim.id, document_id=doc.id, url=doc.canonical_url, publisher=doc.publisher,
                        source_type="official", retrieved_at=doc.retrieved_at, relevant_excerpt=doc.text_content,
                        evidence_direction="context", content_hash=doc.content_hash))
    db.commit()
    return claim


def staged_events(db, doc=None):
    statement = select(AuditEvent).where(AuditEvent.event_type == "document.version.staged")
    if doc is not None:
        statement = statement.where(AuditEvent.entity_id == doc.id)
    return db.scalars(statement).all()


# 1
def test_first_html_crawl_stages_private_pending_version(db):
    source = make_source(db)
    summary = crawl(db, source, ORIGINAL)
    assert summary["status"] == "changed" and summary["changed"] == 1
    [doc] = docs(db, source)
    assert doc.is_public is False and doc.reviewed_by is None and doc.reviewed_at is None
    assert doc.series_key == acquisition_series_key(BASE) and doc.version_number == 1
    assert doc.content_hash == hashlib.sha256(ORIGINAL).hexdigest()
    assert doc.content_type == "text/html" and doc.title == "Ward timetable"
    assert doc.normalisation_version == document_lifecycle.ACQUISITION_EXTRACTOR
    assert doc.jurisdiction is None and doc.election_type is None
    [staged] = staged_events(db, doc)
    fetch_row = db.scalars(select(SourceFetch).where(SourceFetch.result_status == "changed")).one()
    payload = staged.event_payload_json
    assert payload["source_fetch_id"] == str(fetch_row.id) and payload["review_status"] == "pending"
    assert payload["raw_sha256"] == doc.content_hash and payload["final_url"] == BASE
    assert payload["text_sha256"] == hashlib.sha256(doc.text_content.encode()).hexdigest()
    assert payload["predecessor_document_id"] is None
    assert qa_digests(db) == []


# 2
def test_unchanged_repeat_creates_no_version(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    assert crawl(db, source, ORIGINAL)["status"] == "not_modified"
    assert len(docs(db, source)) == 1 and len(staged_events(db)) == 1


# 3, 13
def test_changed_content_registers_pending_version_and_preserves_approved(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [old] = docs(db, source)
    approve(db, old)
    old_text, old_digest = old.text_content, review_digest(old)
    crawl(db, source, CHANGED)
    crawl(db, source, CHANGED)
    old_doc, new = docs(db, source)
    assert (old_doc.id, old_doc.version_number, new.version_number) == (old.id, 1, 2)
    assert new.series_key == old_doc.series_key
    assert new.is_public is False and new.reviewed_by is None
    assert old_doc.is_public and old_doc.reviewed_by and old_doc.text_content == old_text
    assert review_digest(old_doc) == old_digest
    assert staged_events(db, new)[0].event_payload_json["predecessor_document_id"] == str(old.id)
    assert qa_digests(db) == [old.content_hash]
    assert db.scalar(select(func.count(DocumentSupersession.id))) == 0  # no inferred correction


# 4 (sequential): a second worker reaching the same final URL and bytes resolves to one identity.
def test_duplicate_acquisition_through_alias_reuses_version(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    alias = "https://commission.example.invalid/notice-alias"
    row, document, _ = fetch_and_record(db, source, alias, fetch=fetcher(ORIGINAL, final_url=BASE))
    assert document is None and row.result_status == "duplicate"
    assert len(docs(db, source)) == 1 and len(staged_events(db)) == 1


# 4 (lost race): a concurrent writer commits first; the loser's unique-identity failure retries once.
def test_concurrent_acquisition_lost_race_resolves_to_winner(engine, db, monkeypatch):
    source = make_source(db)
    real_stage = source_registry._stage
    state = {"raced": False}

    def racing_stage(session, *args, **kwargs):
        if not state["raced"]:
            state["raced"] = True
            with sessionmaker(bind=engine, expire_on_commit=False)() as other:
                fetch_and_record(other, other.get(Source, source.id), BASE, fetch=fetcher(ORIGINAL))
            raise IntegrityError("INSERT documents", {}, Exception("uq_document_series_version"))
        return real_stage(session, *args, **kwargs)

    monkeypatch.setattr(source_registry, "_stage", racing_stage)
    row, document, _ = fetch_and_record(db, source, BASE, fetch=fetcher(ORIGINAL))
    assert document is None and row.result_status in ("not_modified", "duplicate")
    assert len(docs(db, source)) == 1 and len(staged_events(db)) == 1


# 5
def test_invalid_source_identity_is_rejected(db):
    source = make_source(db)
    row, document, _ = fetch_and_record(db, source, BASE,
                                        fetch=fetcher(ORIGINAL, final_url="https://elsewhere.example.invalid/x"))
    assert document is None and row.result_status == "failed" and row.error_code == "PROVENANCE_MISMATCH"
    with pytest.raises(AcquisitionRejected):
        register_acquisition(db, source_id=uuid.uuid4(), canonical_url=BASE, raw=ORIGINAL,
                             content_type="text/html", retrieved_at=datetime.now(timezone.utc),
                             fetch_id=uuid.uuid4(), requested_url=BASE, http_status=200)
    db.rollback()
    disabled = make_source(db, base_url=BASE + "-2", is_enabled=False)
    with pytest.raises(ValueError, match="not approved"):
        crawl(db, disabled, ORIGINAL)
    assert db.scalar(select(func.count(Document.id))) == 0


# 6
@pytest.mark.parametrize("body,content_type,code", [
    (b"<html><body><script>var x=1;</script></body></html>", "text/html", "EMPTY_EXTRACTION"),
    (b"%PDF-1.7 fixture", "application/pdf", "PDF_UNREADABLE"),
    (b"<html>not a PDF</html>", "application/pdf", "PDF_UNREADABLE"),
    (b"PK fixture", "application/zip", "UNSUPPORTED_MEDIA"),
    (b"untyped fixture", None, "UNSUPPORTED_MEDIA"),
])
def test_missing_extraction_metadata_stages_nothing(db, body, content_type, code):
    source = make_source(db)
    row, document, result = fetch_and_record(db, source, BASE, fetch=fetcher(body, content_type=content_type))
    assert document is None and row.result_status == "not_staged" and row.error_code == code
    assert result is not None  # link discovery may still use the fetched representation
    assert db.scalar(select(func.count(Document.id))) == 0 and staged_events(db) == []


# 7
def test_missing_or_unauthorized_reviewer_cannot_admit(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [doc] = docs(db, source)
    with pytest.raises(PermissionError):
        approve(db, doc, Principal("citizen", Role.PUBLIC_USER))
    db.rollback()
    db.add(User(external_subject="suspended-reviewer", role="reviewer", status="suspended"))
    db.commit()
    with pytest.raises(PermissionError):
        approve(db, doc, Principal("suspended-reviewer", Role.REVIEWER))
    db.rollback()
    doc.reviewed_at = datetime.now(timezone.utc)  # reviewer time without reviewer identity
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.refresh(doc)
    assert doc.is_public is False and doc.reviewed_by is None


# 8, 19, 20
def test_pending_version_excluded_until_approved_across_readers(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [doc] = docs(db, source)
    claim = evidence_for(db, doc)
    assert qa_digests(db) == []
    assert approved_assessment_context(db, claim.id) == []
    assert _approved_evidence(db, claim.id) == []
    approve(db, doc)
    assert qa_digests(db) == [doc.content_hash]
    assert len(approved_assessment_context(db, claim.id)) == 1
    assert len(_approved_evidence(db, claim.id)) == 1


# 9: no document rejection transition exists; a refused decision must leave the version excluded.
def test_refused_approval_leaves_version_excluded(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [doc] = docs(db, source)
    claim = evidence_for(db, doc)
    with pytest.raises(ValueError, match="scope required"):
        approve_document(db, doc.id, REVIEWER, "no-scope", expected_review_digest=review_digest(doc))
    db.rollback()
    with pytest.raises(ValueError, match="identity"):
        approve(db, doc, series_key="someone-else")
    db.rollback()
    db.refresh(doc)
    assert doc.is_public is False and doc.reviewed_by is None
    assert qa_digests(db) == [] and _approved_evidence(db, claim.id) == []
    assert approved_assessment_context(db, claim.id) == []


# 10, 11, 12, 18 over HTTP
def test_reviewer_http_flow_is_digest_bound(engine, db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    crawl(db, source, CHANGED)
    v1, v2 = docs(db, source)
    settings = get_settings()
    reviewer = {"Authorization": f"Bearer {create_dev_token('fixture-reviewer', Role.REVIEWER, settings)}"}
    citizen = {"Authorization": f"Bearer {create_dev_token('citizen', Role.PUBLIC_USER, settings)}"}
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            url = f"/api/v1/review/documents/{v1.id}"
            assert client.get(url).status_code == 401
            assert client.get(url, headers=citizen).status_code == 403
            assert client.post(url + "/approve", json={"expected_review_digest": "0" * 64},
                               headers=citizen).status_code == 403
            detail = client.get(url, headers=reviewer).json()["data"]
            assert detail["review_digest"] == review_digest(v1) and detail["reviewed"] is False
            assert [v["version_number"] for v in detail["series_versions"]] == [1, 2]
            assert detail["acquisition"]["raw_sha256"] == v1.content_hash
            scope = scope_for(v1).model_dump(mode="json")
            # 11 incorrect digest; 12 digest of a different version
            assert client.post(url + "/approve", json={"expected_review_digest": "0" * 64, "scope": scope},
                               headers=reviewer).status_code == 409
            assert client.post(url + "/approve", json={"expected_review_digest": review_digest(v2),
                                                       "scope": scope}, headers=reviewer).status_code == 409
            assert client.post(url + "/approve", json={"scope": scope}, headers=reviewer).status_code == 422
            # 12 stale: content modified after the reviewer inspected it
            with sessions() as other:
                other.get(Document, v1.id).text_content += " tampered"
                other.commit()
            assert client.post(url + "/approve", json={"expected_review_digest": detail["review_digest"],
                                                       "scope": scope}, headers=reviewer).status_code == 409
            with sessions() as other:
                restored = other.get(Document, v1.id)
                restored.text_content = restored.text_content.removesuffix(" tampered")
                other.commit()
            # 10 authorized approval, then an idempotent retry with no second audit record
            body = {"expected_review_digest": detail["review_digest"], "scope": scope}
            first = client.post(url + "/approve", json=body, headers=reviewer)
            assert first.status_code == 200 and first.json()["data"]["already_approved"] is False
            retry = client.post(url + "/approve", json=body, headers=reviewer)
            assert retry.status_code == 200 and retry.json()["data"]["already_approved"] is True
            # The time is stamped by the server, and a retry reports the first approval's time.
            stamped = first.json()["data"]["approved_at"]
            assert stamped and datetime.fromisoformat(stamped).tzinfo is not None
            assert retry.json()["data"]["approved_at"] == stamped
            assert client.post(url + "/approve", json={**body, "scope": {**scope, "jurisdiction": "Other"}},
                               headers=reviewer).status_code == 409
    finally:
        app.dependency_overrides.clear()
    with sessions() as check:
        approved = check.get(Document, v1.id)
        actor = check.scalar(select(User).where(User.external_subject == "fixture-reviewer"))
        assert approved.is_public and approved.reviewed_by == actor.id and approved.reviewed_at
        recorded = approved.reviewed_at if approved.reviewed_at.tzinfo else approved.reviewed_at.replace(tzinfo=timezone.utc)
        assert datetime.fromisoformat(stamped) == recorded and approved.effective_from is None
        assert approved.jurisdiction == "Fixture ward"
        events = check.scalars(select(AuditEvent).where(AuditEvent.event_type == "document.approved")).all()
        assert len(events) == 1 and events[0].actor_id == actor.id
        assert events[0].event_payload_json["review_digest"] == detail["review_digest"]
        assert events[0].event_payload_json["scope"]["jurisdiction"] == "Fixture ward"
        assert check.get(Document, v2.id).is_public is False


# 14, 15
def test_correction_awaits_review_then_applies(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [old] = docs(db, source)
    approve(db, old)
    crawl(db, source, CHANGED)
    _, new = docs(db, source)
    approve(db, new, replacement_only=True)
    edge = propose(db, old.id, new.id, datetime.now(timezone.utc) - timedelta(minutes=1),
                   "fixture explicit notice", "Revised timetable")
    db.commit()
    assert qa_digests(db) == [old.content_hash]  # 14: pending correction changes nothing
    decide_edge(db, edge.id, "approve", REVIEWER, "edge")
    db.commit()
    # 15: the reviewed relationship applies. QA keeps the predecessor only as a
    # labelled historical candidate; the shared current-evidence predicate drops it.
    request = RetrievalRequest(question_id=uuid.uuid4(), as_of=datetime.now(timezone.utc),
                               queries=[RetrievalQuery(text="local election timetable ward", language="en",
                                                       origin="original_question")])
    labels = {item.content_hash: item.superseded for item in retrieve_qa_evidence(db, request)}
    assert labels == {new.content_hash: False, old.content_hash: True}
    current = db.scalars(select(Document.id).where(current_document(datetime.now(timezone.utc)))).all()
    assert current == [new.id]


# 16
def test_failed_bookkeeping_rolls_back_staged_version(db):
    source = make_source(db)

    def fail_final_flush(session, *_):
        if any(isinstance(obj, Source) and obj.last_success_at is not None for obj in session.dirty):
            raise RuntimeError("controlled fixture failure")

    event.listen(db, "before_flush", fail_final_flush)
    with pytest.raises(RuntimeError, match="controlled fixture"):
        fetch_and_record(db, source, BASE, fetch=fetcher(ORIGINAL))
    event.remove(db, "before_flush", fail_final_flush)
    assert db.scalar(select(func.count(Document.id))) == 0 and staged_events(db) == []
    rows = db.scalars(select(SourceFetch)).all()
    assert [(r.result_status, r.error_code) for r in rows] == [("failed", "STAGING_FAILED")]


# 17 and version-registration failure
@pytest.mark.parametrize("target", ["review_task", "version_insert"])
def test_staging_component_failure_leaves_nothing_public(db, monkeypatch, target):
    source = make_source(db)
    if target == "review_task":
        def fail_review_task(session, *_):
            if any(isinstance(o, AuditEvent) and o.event_type == "document.version.staged" for o in session.new):
                raise RuntimeError("review task store unavailable")
        event.listen(db, "before_flush", fail_review_task)
    else:
        def fail_insert(*args, **kwargs):
            raise RuntimeError("version store unavailable")
        monkeypatch.setattr(document_lifecycle, "_insert_private_version", fail_insert)
    with pytest.raises(RuntimeError, match="unavailable"):
        fetch_and_record(db, source, BASE, fetch=fetcher(ORIGINAL))
    if target == "review_task":
        event.remove(db, "before_flush", fail_review_task)
    assert db.scalar(select(func.count(Document.id))) == 0 and staged_events(db) == []
    assert db.scalar(select(func.count(SourceFetch.id)).where(SourceFetch.result_status == "changed")) == 0
    monkeypatch.undo()
    crawl(db, source, ORIGINAL)  # a later crawl recovers normally
    [doc] = docs(db, source)
    assert doc.is_public is False and doc.version_number == 1


def test_interrupted_extraction_keeps_recoverable_private_version(db, monkeypatch):
    source = make_source(db)

    def interrupted(*args, **kwargs):
        raise RuntimeError("extraction interrupted")

    monkeypatch.setattr(source_registry, "ingest_document", interrupted)
    row, document, _ = fetch_and_record(db, source, BASE, fetch=fetcher(ORIGINAL))
    assert row.result_status == "changed" and document is not None
    [doc] = docs(db, source)
    assert doc.is_public is False and len(staged_events(db, doc)) == 1
    assert db.scalar(select(func.count(Claim.id))) == 0
    marker = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "document.extraction_failed")).one()
    assert marker.entity_id == doc.id
    monkeypatch.undo()
    from app.services.claim_pipeline import ingest_document
    assert ingest_document(db, doc.id)  # recovery path
    assert db.get(Document, doc.id).is_public is False


def test_reverted_content_registers_new_pending_version(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    crawl(db, source, CHANGED)
    assert crawl(db, source, ORIGINAL)["status"] == "changed"
    versions = docs(db, source)
    assert [d.version_number for d in versions] == [1, 2, 3]
    assert versions[2].content_hash == versions[0].content_hash and versions[2].is_public is False
    assert staged_events(db, versions[2])[0].event_payload_json["predecessor_version"] == 2


def test_feed_seed_is_not_staged_but_still_discovers_pages(db):
    source = make_source(db, base_url="https://commission.example.invalid/feed.xml")
    feed = (b'<?xml version="1.0"?><rss><channel><item><link>https://commission.example.invalid/notice</link>'
            b'</item></channel></rss>')

    def fetch(url, **kwargs):
        if url.endswith("/robots.txt"):
            data = b"User-agent: *\nAllow: /\n"
            return FetchResult(url, url, 200, "text/plain", None, None, data, hashlib.sha256(data).hexdigest(), 1)
        body, mime = (feed, "application/rss+xml") if url.endswith("feed.xml") else (ORIGINAL, "text/html")
        return FetchResult(url, url, 200, mime, None, None, body, hashlib.sha256(body).hexdigest(), 1)

    summary = crawl_source(db, source.id, fetch=fetch, pace=lambda _: None)
    assert summary["status"] == "not_staged" and summary["fetched"] == 2 and summary["changed"] == 1
    [doc] = docs(db, source)
    assert doc.canonical_url == BASE and doc.is_public is False


def test_pdfs_linked_from_notices_are_staged_and_unseen_ones_come_first(db, monkeypatch):
    host = "https://commission.example.invalid"
    source = make_source(db, base_url=f"{host}/updates")
    lists = [f"{host}/files/polling-guide-ward-{n}.pdf" for n in "abc"]
    pages = {f"{host}/updates": f'<body>Updates <a href="{BASE}">Notice</a></body>',
             BASE: "<body>Notice " + "".join(f'<a href="{u}">Download</a>' for u in [f"{host}/files/Final_List-senate.pdf", *lists]) + "</body>"}
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        if url.endswith("/robots.txt"):
            body, mime = b"User-agent: *\nAllow: /\n", "text/plain"
        elif url in pages:
            body, mime = pages[url].encode(), "text/html"
        else:
            body, mime = make_pdf([text_at(40, 700, f"Polling guide {url[-5]}")]), "application/pdf"
        return FetchResult(url, url, 200, mime, None, None, body, hashlib.sha256(body).hexdigest(), 1)

    monkeypatch.setattr(source_registry, "MAX_DISCOVERED_PDFS", 2)
    crawl_source(db, source.id, fetch=fetch, pace=lambda _: None)
    assert [u for u in calls if u.endswith(".pdf")] == lists[:2]
    calls.clear()
    crawl_source(db, source.id, fetch=fetch, pace=lambda _: None)
    assert [u for u in calls if u.endswith(".pdf")] == [lists[2], lists[0]]
    staged = [d for d in docs(db, source) if d.content_type == "application/pdf"]
    assert sorted(d.title for d in staged) == [f"Polling Guide Ward {n}" for n in "ABC"]
    assert all(d.is_public is False and d.reviewed_at is None for d in staged)
    assert {d.normalisation_version for d in staged} == {document_lifecycle.PDF_ACQUISITION_EXTRACTOR}


def test_pdf_tables_of_people_are_never_stored(db):
    source = make_source(db)
    body = make_pdf([text_at(40, 700, "NAME OF CANDIDATE | PARTY | AGE | GENDER"),
                     text_at(40, 680, "FIRST PERSON | XYZ | 50 | F")])
    row, document, _ = fetch_and_record(db, source, BASE, fetch=fetcher(body, content_type="application/pdf"))
    assert document is None and row.error_code == "PERSONAL_DATA" and docs(db, source) == []


def test_stale_acquisition_is_not_ordered_before_latest_version(db):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [doc] = docs(db, source)
    with pytest.raises(AcquisitionRejected) as rejected:
        register_acquisition(db, source_id=source.id, canonical_url=BASE, raw=CHANGED, content_type="text/html",
                             retrieved_at=doc.retrieved_at.replace(tzinfo=timezone.utc) - timedelta(seconds=5),
                             fetch_id=uuid.uuid4(), requested_url=BASE, http_status=200)
    assert rejected.value.code == "STALE_ACQUISITION"
    db.rollback()
    assert len(docs(db, source)) == 1


def test_stale_crawl_is_recorded_not_staged_and_refetchable(db, caplog):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    [doc] = docs(db, source)
    doc.retrieved_at = datetime.now(timezone.utc) + timedelta(minutes=5)  # a worker with a fast clock
    db.commit()
    seen = []

    def fetch(url, **kwargs):
        seen.append(kwargs.get("etag"))
        return fetcher(CHANGED)(url, **kwargs)

    row, document, result = fetch_and_record(db, source, BASE, fetch=fetch)
    assert document is None and result is not None
    assert (row.result_status, row.error_code) == ("not_staged", "STALE_ACQUISITION")
    assert row.etag is None and row.content_hash is None and row.last_modified_header is None
    assert "stale acquisition" in caplog.text
    assert len(docs(db, source)) == 1


def test_mixed_case_allowed_domain_matches_canonical_host(db):
    source = make_source(db, allowed_domains=["Commission.Example.Invalid."])
    crawl(db, source, ORIGINAL)
    assert len(docs(db, source)) == 1


def test_legacy_public_row_is_not_auto_approved(db):
    source = make_source(db)
    legacy = Document(source_id=source.id, canonical_url=BASE + "/legacy", publisher="Fixture publisher",
                      retrieved_at=datetime.now(timezone.utc) - timedelta(hours=1), text_content="legacy timetable",
                      content_hash="a" * 64, normalisation_version="source-v1", is_public=True)
    db.add(legacy)
    db.commit()
    crawl(db, source, ORIGINAL)
    db.refresh(legacy)
    assert legacy.reviewed_by is None and qa_digests(db) == []
    with pytest.raises(ValueError, match="scope required"):
        approve_document(db, legacy.id, REVIEWER, "legacy", expected_review_digest=review_digest(legacy))


# --- withdrawing an approved page ---------------------------------------------


@pytest.fixture
def review_client(engine, db):
    db.add_all([User(external_subject="fixture-reviewer", role="reviewer"),
                User(external_subject="fixture-citizen", role="public_user")])
    db.commit()

    def session():
        with sessionmaker(bind=engine, expire_on_commit=False)() as own:
            yield own

    app.dependency_overrides[get_db] = session
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def _headers(subject, role):
    return {"Authorization": f"Bearer {create_dev_token(subject, role, get_settings())}"}


def test_a_withdrawn_page_leaves_public_use_and_can_be_restored(db, review_client):
    source = make_source(db)
    crawl(db, source, ORIGINAL)
    (doc,) = docs(db, source)
    body = {"expected_review_digest": review_digest(doc), "reason": "Shows a wrong countdown"}
    reviewer, url = _headers("fixture-reviewer", Role.REVIEWER), f"/api/v1/review/documents/{doc.id}"

    assert review_client.post(f"{url}/withdraw", json=body, headers=reviewer).status_code == 409  # still pending
    approve(db, doc)
    body["expected_review_digest"] = review_digest(doc)
    assert qa_digests(db)
    listed = review_client.get("/api/v1/review/approved-documents", headers=reviewer).json()["data"]["items"]
    assert [(item["id"], item["in_use"]) for item in listed] == [(str(doc.id), True)]
    assert listed[0]["review_digest"] == body["expected_review_digest"]

    citizen = _headers("fixture-citizen", Role.PUBLIC_USER)
    assert review_client.post(f"{url}/withdraw", json=body, headers=citizen).status_code == 403
    assert review_client.get("/api/v1/review/approved-documents", headers=citizen).status_code == 403
    assert review_client.post(f"{url}/withdraw", json=body).status_code == 401
    assert review_client.post(f"{url}/withdraw", json={**body, "expected_review_digest": "0" * 64},
                              headers=reviewer).status_code == 409
    assert review_client.post(f"{url}/withdraw", json={**body, "reason": " "}, headers=reviewer).status_code == 422
    assert review_client.post(f"{url}/delete", json=body, headers=reviewer).status_code == 422

    first = review_client.post(f"{url}/withdraw", json=body, headers=reviewer)
    assert first.status_code == 200 and first.json()["data"] == {"in_use": False, "changed": True}
    assert review_client.post(f"{url}/withdraw", json=body, headers=reviewer).json()["data"]["changed"] is False
    db.expire_all()
    assert not qa_digests(db)
    kept = db.get(Document, doc.id)
    assert kept.text_content and kept.reviewed_at and kept.reviewed_by
    # An old approval request cannot quietly put it back.
    assert review_client.post(f"{url}/approve", json={"expected_review_digest": body["expected_review_digest"]},
                              headers=reviewer).status_code in (200, 409)
    db.expire_all()
    assert db.get(Document, doc.id).is_public is False

    assert review_client.post(f"{url}/restore", json=body, headers=reviewer).json()["data"]["in_use"] is True
    db.expire_all()
    assert qa_digests(db)
    events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == doc.id, AuditEvent.event_type.in_(
        ["document.withdrawn", "document.restored"])).order_by(AuditEvent.created_at)).all()
    assert [e.event_type for e in events] == ["document.withdrawn", "document.restored"]
    assert events[0].event_payload_json["reason"] == "Shows a wrong countdown" and events[0].actor_id


# --- page text ------------------------------------------------------------------


def test_menus_footers_and_cookie_notices_are_not_saved(db):
    source = make_source(db)
    words = "Polling units open at 8:30 AM and voting ends at 2:30 PM across the ward on election day. " * 3
    page = (f"<html><body><nav>Home News Voters</nav><section><h1>Guide</h1></section><main><p>{words}</p></main>"
            "<div>Quick Links Election Results</div><div role='region' aria-label='Cookie notice'>Accept all</div>"
            "</body></html>").encode()
    crawl(db, source, page)
    (doc,) = docs(db, source)
    assert doc.text_content == words.strip()


def test_a_short_main_does_not_lose_the_page(db):
    source = make_source(db)
    crawl(db, source, b"<html><body><main>Loading</main><div>The commission moved the ward poll.</div></body></html>")
    (doc,) = docs(db, source)
    assert "moved the ward poll" in doc.text_content


@pytest.mark.parametrize("state,versions", [("in use", 2), ("withdrawn", 1), ("pending", 1)])
def test_a_better_extractor_stages_a_page_in_use_for_a_new_review(db, state, versions):
    source = make_source(db)
    db.add(User(external_subject="fixture-reviewer", role="reviewer"))
    crawl(db, source, ORIGINAL)
    (doc,) = docs(db, source)
    crawl(db, source, ORIGINAL)
    assert len(docs(db, source)) == 1  # unchanged page, same extractor
    if state != "pending":
        approve(db, doc)
    doc.normalisation_version = "acquisition-text-v1"
    doc.is_public = state == "in use"
    db.commit()
    crawl(db, source, ORIGINAL)
    crawl(db, source, ORIGINAL)
    found = docs(db, source)
    assert len(found) == versions
    if versions == 2:  # the approved text stays in use until a reviewer approves the new one
        assert found[0].is_public and not found[1].is_public and found[1].reviewed_at is None


def test_a_newly_approved_version_replaces_the_old_one_for_current_questions(db):
    source = make_source(db)
    db.add(User(external_subject="fixture-reviewer", role="reviewer"))
    crawl(db, source, ORIGINAL)
    approve(db, docs(db, source)[0])
    crawl(db, source, CHANGED)

    def versions():
        """Approved versions found, and whether each has been replaced (the gate drops those)."""
        request = RetrievalRequest(
            question_id=uuid.uuid4(), as_of=datetime.now(timezone.utc), entities=[], topics=[],
            queries=[RetrievalQuery(text="local election timetable ward", language="en", origin="original_question")])
        return sorted((item.version_number, item.superseded) for item in retrieve_qa_evidence(db, request))

    assert versions() == [(1, False)]  # the new version is still waiting for a reviewer
    _, new = docs(db, source)
    approve(db, new)
    assert versions() == [(1, True), (2, False)]
    new.is_public = False  # withdrawn: the older approved version is used again
    db.commit()
    assert versions() == [(1, False)]
