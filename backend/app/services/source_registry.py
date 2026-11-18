"""Approved source registry and deterministic fetch persistence."""

import logging
import re
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import Principal
from app.db.models import Document, Source, SourceFetch, User
from app.schemas.sources import SourceCreate, SourcePatch
from app.services.claim_pipeline import ingest_document
from app.services.fetcher import USER_AGENT, FetchError, FetchResult, canonicalize_url, fetch_url

logger = logging.getLogger(__name__)


NORMALISATION_VERSION = "source-v1"
MAX_DISCOVERED_PAGES = 10
STARTER_SOURCES = (
    {
        "name": "INEC", "base_url": "https://www.inecnigeria.org/",
        "publisher": "Independent National Electoral Commission", "source_type": "official",
        "jurisdiction": "Nigeria", "allowed_domains": ["www.inecnigeria.org"],
        "crawl_method": "http", "rate_limit_per_minute": 6,
        "crawl_interval_seconds": 3600,
    },
    {
        "name": "Federal Ministry of Justice", "base_url": "https://justice.gov.ng/",
        "publisher": "Federal Ministry of Justice", "source_type": "official",
        "jurisdiction": "Nigeria", "allowed_domains": ["justice.gov.ng"],
        "crawl_method": "http", "rate_limit_per_minute": 4, "crawl_interval_seconds": 7200,
    },
    {
        "name": "NigeriaLII", "base_url": "https://nigerialii.org/",
        "publisher": "Nigeria Legal Information Institute", "source_type": "civil_society",
        "jurisdiction": "Nigeria", "allowed_domains": ["nigerialii.org"],
        "crawl_method": "http", "rate_limit_per_minute": 4, "crawl_interval_seconds": 7200,
    },
    {
        "name": "Premium Times", "base_url": "https://www.premiumtimesng.com/",
        "publisher": "Premium Times", "source_type": "media",
        "jurisdiction": "Nigeria", "allowed_domains": ["www.premiumtimesng.com"],
        "crawl_method": "http", "rate_limit_per_minute": 4, "crawl_interval_seconds": 3600,
    },
    {
        "name": "Channels Television", "base_url": "https://www.channelstv.com/",
        "publisher": "Channels Television", "source_type": "media",
        "jurisdiction": "Nigeria", "allowed_domains": ["www.channelstv.com"],
        "crawl_method": "http", "rate_limit_per_minute": 4, "crawl_interval_seconds": 3600,
    },
    {
        "name": "TheCable", "base_url": "https://www.thecable.ng/",
        "publisher": "TheCable", "source_type": "media",
        "jurisdiction": "Nigeria", "allowed_domains": ["www.thecable.ng"],
        "crawl_method": "http", "rate_limit_per_minute": 4, "crawl_interval_seconds": 3600,
    },
    {
        "name": "Africa Check", "base_url": "https://africacheck.org/",
        "publisher": "Africa Check", "source_type": "civil_society",
        "jurisdiction": "Africa", "allowed_domains": ["africacheck.org"],
        "crawl_method": "http", "rate_limit_per_minute": 4, "crawl_interval_seconds": 3600,
    },
)


class RobotsPolicy:
    """Fetch and cache robots.txt rules through the SSRF-safe source fetcher."""

    def __init__(self, source: Source, fetch=fetch_url, before_fetch=None):
        self.source = source
        self.fetch = fetch
        self.before_fetch = before_fetch
        self._parsers: dict[str, RobotFileParser] = {}

    def __call__(self, url: str) -> None:
        target = canonicalize_url(url)
        parts = urlsplit(target)
        origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        parser = self._parsers.get(origin)
        if parser is None:
            robots_url = f"{origin}/robots.txt"
            if self.before_fetch is not None:
                self.before_fetch(robots_url)
            result = self.fetch(
                robots_url,
                allowed_domains=self.source.allowed_domains,
                allowed_paths=None,
            )
            if result.status not in (200, 404, 410):
                raise FetchError("ROBOTS_UNAVAILABLE", "Source robots policy could not be verified")
            parser = RobotFileParser(robots_url)
            if result.status == 200:
                parser.parse(result.body.decode("utf-8", errors="replace").splitlines())
            else:
                parser.parse([])
            self._parsers[origin] = parser
        if not parser.can_fetch(USER_AGENT, target):
            raise FetchError("ROBOTS_DENIED", "Source robots policy denies this crawler path")


def _actor(db: Session, principal: Principal) -> User:
    user = db.scalar(select(User).where(User.external_subject == principal.subject))
    if user is None:
        user = User(external_subject=principal.subject, role=principal.role.value, status="active")
        db.add(user)
        db.flush()
    return user


def create_source(db: Session, payload: SourceCreate, principal: Principal) -> Source:
    if db.scalar(select(Source).where(Source.base_url == payload.base_url)) is not None:
        raise ValueError("source URL is already registered")
    values = payload.model_dump(mode="json")
    source = Source(**values)
    if source.is_enabled:
        source.approved_by = _actor(db, principal).id
        source.approved_at = datetime.now(timezone.utc)
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def patch_source(db: Session, source: Source, payload: SourcePatch, principal: Principal) -> Source:
    changes = payload.model_dump(exclude_unset=True, mode="json")
    if not changes:
        return source
    if changes.get("allowed_domains") is not None:
        changes["allowed_domains"] = SourceCreate.validate_domains(changes["allowed_domains"])
    combined = {key: getattr(source, key) for key in SourceCreate.model_fields}
    combined.update(changes)
    validated = SourceCreate.model_validate(combined)
    for key in changes:
        setattr(source, key, getattr(validated, key))
    if changes.get("is_enabled") is True and source.approved_at is None:
        source.approved_by = _actor(db, principal).id
        source.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(source)
    return source


def seed_starter_sources(db: Session, principal: Principal) -> list[Source]:
    result = []
    for item in STARTER_SOURCES:
        existing = db.scalar(select(Source).where(Source.base_url == canonicalize_url(item["base_url"])))
        if existing is None:
            existing = create_source(db, SourceCreate(**item), principal)
        result.append(existing)
    return result


def list_sources(db: Session, *, include_disabled: bool = False) -> list[Source]:
    statement = select(Source).order_by(Source.priority.desc(), Source.name)
    if not include_disabled:
        statement = statement.where(Source.is_enabled.is_(True))
    return list(db.scalars(statement))


def _plain_text(body: bytes, content_type: str | None) -> str:
    text = body.decode("utf-8", errors="replace")
    if "html" in (content_type or "").lower():
        from scrapy.selector import Selector

        selector = Selector(text=text)
        for node in selector.css("script,style,noscript"):
            node.root.drop_tree()
        text = " ".join(selector.css("body ::text").getall())
    return re.sub(r"\s+", " ", text).strip()


def _latest_fetch(db: Session, source_id: uuid.UUID, url: str) -> SourceFetch | None:
    return db.scalar(select(SourceFetch).where(SourceFetch.source_id == source_id, SourceFetch.requested_url == url).order_by(SourceFetch.fetched_at.desc()).limit(1))


def fetch_and_record(db: Session, source: Source, url: str, *, fetch=fetch_url, before_fetch=None) -> tuple[SourceFetch, Document | None, FetchResult | None]:
    requested = canonicalize_url(url)
    previous = _latest_fetch(db, source.id, requested)
    now = datetime.now(timezone.utc)
    try:
        if before_fetch is not None:
            before_fetch(requested)
        now = datetime.now(timezone.utc)
        source.last_crawled_at = now
        result = fetch(
            requested, allowed_domains=source.allowed_domains, allowed_paths=source.allowed_paths,
            etag=previous.etag if previous else None,
            last_modified=previous.last_modified_header if previous else None,
        )
        if result.status not in (200, 304):
            raise FetchError("HTTP_STATUS", "Source returned a non-success status")
        same_content = previous is not None and previous.content_hash == result.content_hash
        fetch_row = SourceFetch(
            source_id=source.id, requested_url=requested, final_url=result.final_url,
            http_status=result.status, content_type=result.content_type, etag=result.etag,
            last_modified_header=result.last_modified, content_hash=result.content_hash or (previous.content_hash if previous else None),
            fetched_at=now, duration_ms=result.duration_ms,
            result_status="not_modified" if result.status == 304 or same_content else "changed",
        )
        db.add(fetch_row)
        document = None
        if result.status == 200 and not same_content:
            document = db.scalar(select(Document).where(Document.canonical_url == result.final_url, Document.content_hash == result.content_hash))
            if document is None:
                document = Document(
                    source_id=source.id, canonical_url=result.final_url, publisher=source.publisher,
                    retrieved_at=now, content_type=result.content_type, text_content=_plain_text(result.body, result.content_type),
                    content_hash=result.content_hash, normalisation_version=NORMALISATION_VERSION, is_public=True,
                )
                if document.id is None:
                    document.id = uuid.uuid4()
                db.add(document)
                if hasattr(db, "flush"):
                    db.flush()
                try:
                    ingest_document(db, document.id)
                except Exception as exc:
                    logger.warning("auto-extraction failed for document %s: %s", document.id, exc)
        source.last_success_at = now
        source.last_error_code = None
        db.commit()
        return fetch_row, document, result
    except FetchError as exc:
        source.last_crawled_at = now
        source.last_error_code = exc.code
        fetch_row = SourceFetch(source_id=source.id, requested_url=requested, fetched_at=now, result_status="failed", error_code=exc.code, error_message=str(exc)[:255])
        db.add(fetch_row)
        db.commit()
        return fetch_row, None, None


def crawl_source(
    db: Session,
    source_id: uuid.UUID,
    *,
    fetch=fetch_url,
    pace=time.sleep,
    before_fetch=None,
    policy_check=None,
) -> dict[str, int | str]:
    source = db.get(Source, source_id)
    if source is None or not source.is_enabled or source.approved_at is None:
        raise ValueError("source is not approved and enabled")

    policy = policy_check or RobotsPolicy(source, fetch=fetch, before_fetch=before_fetch)

    def validate_access(url: str) -> None:
        policy(url)
        if before_fetch is not None:
            before_fetch(url)

    first, document, result = fetch_and_record(db, source, source.base_url, fetch=fetch, before_fetch=validate_access)
    changed = int(document is not None)
    fetched = 1
    if result and result.status == 200 and source.crawl_method in ("rss", "sitemap", "http"):
        from crawler.spiders.source_spider import SourceSpider

        links = SourceSpider(source.allowed_domains, source.allowed_paths).parse_links(result.final_url, result.body, result.content_type)
        for link in links[:MAX_DISCOVERED_PAGES]:
            if link == result.final_url:
                continue
            pace(max(1, 60 / source.rate_limit_per_minute))
            _, child_document, _ = fetch_and_record(db, source, link, fetch=fetch, before_fetch=validate_access)
            fetched += 1
            changed += int(child_document is not None)
    return {"source_id": str(source.id), "fetched": fetched, "changed": changed, "status": first.result_status}
