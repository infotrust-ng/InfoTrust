import uuid
import hashlib
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.api.dependencies import get_db
from app.api.v1 import sources as sources_api
from app.core.config import get_settings
from app.core.security import Role, create_dev_token
from app.db.base import Base
from app.db.models import AuditEvent, Claim, ClaimCluster, Document, Source, SourceFetch, User
from app.main import app
from app.services.fetcher import FetchError, FetchResult
from app.services.source_registry import STARTER_SOURCES, RobotsPolicy, crawl_source, fetch_and_record
from crawler.spiders.source_spider import SourceSpider


class MemorySession:
    def __init__(self, source):
        self.source = source
        self.fetches = []
        self.documents = []

    def get(self, model, key):
        return self.source if model is Source and key == self.source.id else None

    def scalar(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity is SourceFetch:
            return self.fetches[-1] if self.fetches else None
        if entity is Document:
            return self.documents[-1] if self.documents else None
        return None

    def add(self, value):
        if isinstance(value, SourceFetch):
            self.fetches.append(value)
        if isinstance(value, Document):
            self.documents.append(value)

    def commit(self):
        pass


def source():
    return Source(
        id=uuid.uuid4(), name="Official test", base_url="https://news.example.org/",
        publisher="Test publisher", source_type="official", allowed_domains=["news.example.org"],
        crawl_method="http", rate_limit_per_minute=60, crawl_interval_seconds=60,
        priority=0, is_enabled=True, approved_at=datetime.now(timezone.utc),
    )


def test_seed_registry_contains_all_approved_nigerian_sources():
    assert {item["name"] for item in STARTER_SOURCES} == {
        "INEC",
        "Federal Ministry of Justice",
        "NigeriaLII",
        "Premium Times",
        "Channels Television",
        "TheCable",
        "Africa Check",
    }
    assert len({item["base_url"] for item in STARTER_SOURCES}) == 7
    assert all(item["rate_limit_per_minute"] <= 6 for item in STARTER_SOURCES)


def test_robots_policy_is_fetched_once_and_blocks_disallowed_paths():
    item = source()
    calls = []

    def fetch(url, **kwargs):
        calls.append((url, kwargs))
        body = b"User-agent: *\nDisallow: /private\nAllow: /press\n"
        return FetchResult(url, url, 200, "text/plain", None, None, body, hashlib.sha256(body).hexdigest(), 1)

    policy = RobotsPolicy(item, fetch=fetch)
    policy("https://news.example.org/press/results")
    policy("https://news.example.org/press/more")
    with pytest.raises(FetchError, match="denies this crawler path"):
        policy("https://news.example.org/private/draft")

    assert len(calls) == 1
    assert calls[0][0] == "https://news.example.org/robots.txt"
    assert calls[0][1]["allowed_domains"] == ["news.example.org"]
    assert calls[0][1]["allowed_paths"] is None


def test_conditional_fetch_and_hash_suppress_duplicate_documents():
    # Real SQLite: version staging needs locks, aggregates and audit rows that the
    # in-memory fake cannot model. Original assertions are preserved.
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    seen = []

    def fetch(url, **kwargs):
        seen.append(kwargs)
        body = b"official result"
        return FetchResult(url, url, 200, "text/plain", '"v1"', None, body, hashlib.sha256(body).hexdigest(), 12)

    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        item = source()
        db.add(item)
        db.commit()
        first, document, _ = fetch_and_record(db, item, item.base_url, fetch=fetch)
        second, duplicate, _ = fetch_and_record(db, item, item.base_url, fetch=fetch)
        assert first.result_status == "changed"
        assert second.result_status == "not_modified"
        assert document is not None and duplicate is None
        assert db.scalar(select(func.count(Document.id))) == 1
        assert db.scalar(select(func.count(SourceFetch.id))) == 2
        assert seen[1]["etag"] == '"v1"'
        assert document.is_public is False and document.reviewed_by is None
        assert document.series_key and document.version_number == 1
    engine.dispose()


def test_scrapy_parser_discovers_only_approved_links():
    spider = SourceSpider(["news.example.org"], ["/press"])
    links = spider.parse_links(
        "https://news.example.org/press", b'<a href="/press/a">A</a><a href="https://attacker.invalid/a">B</a><a href="/private">C</a>',
        "text/html",
    )
    assert links == ["https://news.example.org/press/a"]


def test_crawl_requires_approval_and_records_failure():
    item = source()
    db = MemorySession(item)
    item.approved_at = None
    with pytest.raises(ValueError):
        crawl_source(db, item.id, fetch=lambda *args, **kwargs: None, pace=lambda _: None)
    item.approved_at = datetime.now(timezone.utc)

    def fail(*args, **kwargs):
        raise FetchError("FETCH_FAILURE", "Source could not be fetched")

    summary = crawl_source(db, item.id, fetch=fail, pace=lambda _: None)
    assert summary["status"] == "failed"
    assert len(db.fetches) == 1 and db.fetches[0].error_code == "FETCH_FAILURE"
    assert not db.documents


def test_admin_auth_and_crawl_trigger(monkeypatch):
    item = source()
    db = MemorySession(item)
    app.dependency_overrides[get_db] = lambda: db
    queued = []
    monkeypatch.setattr(sources_api.crawl_source_task, "apply_async", lambda args, **_: queued.extend(args))
    monkeypatch.setattr(sources_api, "list_sources", lambda db, include_disabled=False: [item])
    try:
        with TestClient(app) as client:
            assert client.post(f"/api/v1/admin/sources/{item.id}/crawl").status_code == 401
            user_token = create_dev_token("public", Role.PUBLIC_USER, get_settings())
            assert client.post(f"/api/v1/admin/sources/{item.id}/crawl", headers={"Authorization": f"Bearer {user_token}"}).status_code == 403
            admin_token = create_dev_token("admin", Role.ADMIN, get_settings())
            headers = {"Authorization": f"Bearer {admin_token}"}
            assert client.get("/api/v1/sources").json()["data"][0]["id"] == str(item.id)
            response = client.post(f"/api/v1/admin/sources/{item.id}/crawl", headers=headers)
            assert response.status_code == 202
            assert response.json()["data"]["status"] == "queued"
            assert queued == [str(item.id)]
            assert client.get(f"/api/v1/admin/sources/{item.id}", headers=headers).json()["data"]["id"] == str(item.id)
    finally:
        app.dependency_overrides.clear()


def test_crawl_auto_extracts_candidate_claims():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[
        Source.__table__, SourceFetch.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__, User.__table__,
        AuditEvent.__table__,
    ])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        src = source()
        db.add(src)
        db.commit()

        body = b"INEC announced a new voting schedule for all registered polling units across Lagos state."

        def fetch(url, **kwargs):
            return FetchResult(url, url, 200, "text/plain", None, None, body, hashlib.sha256(body).hexdigest(), 15)

        summary = crawl_source(db, src.id, fetch=fetch, pace=lambda _: None)
        assert summary["status"] == "changed"
        assert summary["changed"] == 1

        doc = db.scalar(select(Document).where(Document.source_id == src.id))
        assert doc is not None

        # Auto-extraction should have populated claims table!
        claims = db.scalars(select(Claim).where(Claim.document_id == doc.id)).all()
        assert len(claims) >= 1
        assert "INEC announced" in claims[0].claim_text
    engine.dispose()


def test_crawl_reports_unavailable_queue_quickly_and_readably(monkeypatch):
    """A dead broker must give the browser a CORS-readable 503, not a long hang."""
    import time
    from types import SimpleNamespace

    from celery import Celery

    broken = Celery("broken", broker="redis://127.0.0.1:1/0", backend="redis://127.0.0.1:1/0")

    @broken.task(name="sources.crawl")
    def unreachable_crawl(source_id):
        raise AssertionError("must never run")

    monkeypatch.setattr(sources_api, "crawl_source_task", unreachable_crawl)
    item = source()
    origin = get_settings().parsed_cors_origins()[0]
    app.dependency_overrides[get_db] = lambda: MemorySession(item)
    app.dependency_overrides[sources_api.active_admin] = lambda: SimpleNamespace(subject="admin")
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            started = time.monotonic()
            response = client.post(f"/api/v1/admin/sources/{item.id}/crawl", headers={"Origin": origin})
            elapsed = time.monotonic() - started
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(sources_api.active_admin, None)
    assert response.status_code == 503
    assert "Crawl queue is unavailable" in response.json()["error"]["message"]
    assert response.headers["access-control-allow-origin"] == origin
    assert elapsed < 12  # kombu itself retries the connection for ~6 s
