"""Approved source registry and deterministic fetch persistence."""

import logging
import re
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import Principal
from app.db.models import AuditEvent, Document, Source, SourceFetch, User
from app.schemas.sources import SourceCreate, SourcePatch
from app.services.accounts import ensure_active
from app.services.claim_pipeline import ingest_document
from app.services.fetcher import USER_AGENT, FetchError, FetchResult, canonicalize_url, fetch_source_url

logger = logging.getLogger(__name__)

_INDEPENDENCE_FIELDS = {
    "publisher_owner", "ownership_type", "independence_group", "independence_notes",
}


NORMALISATION_VERSION = "source-v1"
MAX_DISCOVERED_PAGES = 10
MAX_DISCOVERED_PDFS = 10
STARTER_SOURCES = (
    {
        "name": "INEC", "base_url": "https://www.inecnigeria.org/",
        "publisher": "Independent National Electoral Commission", "source_type": "official",
        "jurisdiction": "Nigeria", "allowed_domains": ["www.inecnigeria.org"],
        "publisher_owner": "Independent National Electoral Commission",
        "ownership_type": "statutory_public", "independence_group": "inec",
        "crawl_method": "http", "rate_limit_per_minute": 6,
        "crawl_interval_seconds": 3600,
    },
    {
        "name": "Federal Ministry of Justice", "base_url": "https://justice.gov.ng/",
        "publisher": "Federal Ministry of Justice", "source_type": "official",
        "jurisdiction": "Nigeria", "allowed_domains": ["justice.gov.ng"],
        "publisher_owner": "Federal Ministry of Justice",
        "ownership_type": "statutory_public", "independence_group": "federal-ministry-of-justice",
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

    def __init__(self, source: Source, fetch=fetch_source_url, before_fetch=None):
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
    else:
        ensure_active(user)
    return user


def create_source(db: Session, payload: SourceCreate, principal: Principal) -> Source:
    if db.scalar(select(Source).where(Source.base_url == payload.base_url)) is not None:
        raise ValueError("source URL is already registered")
    values = payload.model_dump(mode="json")
    source = Source(**values)
    if source.is_enabled or any(getattr(source, field) for field in _INDEPENDENCE_FIELDS):
        actor = _actor(db, principal)
        if source.is_enabled:
            source.approved_by = actor.id
            source.approved_at = datetime.now(timezone.utc)
        if any(getattr(source, field) for field in _INDEPENDENCE_FIELDS):
            source.independence_reviewed_by = actor.id
            source.independence_reviewed_at = datetime.now(timezone.utc)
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
    if set(changes) & _INDEPENDENCE_FIELDS:
        actor = _actor(db, principal)
        source.independence_reviewed_by = actor.id
        source.independence_reviewed_at = datetime.now(timezone.utc)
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


_PAGE_FURNITURE = (
    "nav,body > header,body > footer,footer,aside,dialog,[role=navigation],[role=banner],[role=contentinfo],"
    "[role=dialog],[aria-label*=ookie],[id*=cookie],[class*=cookie]")


def _plain_text(body: bytes, content_type: str | None) -> str:
    text = body.decode("utf-8", errors="replace")
    if "html" in (content_type or "").lower():
        from scrapy.selector import Selector

        selector = Selector(text=text)
        for node in selector.css("script,style,noscript,template"):
            node.root.drop_tree()
        full = " ".join(selector.css("body ::text").getall())
        for node in selector.css(_PAGE_FURNITURE):
            if node.root.getparent() is not None:
                node.root.drop_tree()
        # The page's own <main> when it has one; menus and footers often sit outside it
        # in plain <div>s. A short <main> may be an empty shell, so keep the rest then.
        main = " ".join(selector.css("main ::text").getall())
        body_text = " ".join(selector.css("body ::text").getall())
        text = next((part for part in (main, body_text) if len(part.split()) >= 30), full)
    return re.sub(r"\s+", " ", text).strip()


def _latest_fetch(db: Session, source_id: uuid.UUID, url: str) -> SourceFetch | None:
    return db.scalar(select(SourceFetch).where(SourceFetch.source_id == source_id, SourceFetch.requested_url == url).order_by(SourceFetch.fetched_at.desc()).limit(1))


def _record_failure(db: Session, source: Source, requested: str, now: datetime, code: str, message: str) -> SourceFetch:
    source.last_crawled_at = now
    source.last_error_code = code
    fetch_row = SourceFetch(source_id=source.id, requested_url=requested, fetched_at=now, result_status="failed",
                            error_code=code, error_message=message[:255])
    db.add(fetch_row)
    db.commit()
    return fetch_row


NOT_STAGEABLE = frozenset({
    "UNSUPPORTED_MEDIA", "EMPTY_EXTRACTION", "STALE_ACQUISITION", "PDF_UNREADABLE", "PDF_TOO_LONG",
    "PERSONAL_DATA",
})


def _record_not_staged(db: Session, source: Source, requested: str, result: FetchResult, now: datetime,
                       exc) -> SourceFetch:
    # No conditional validators: a feed or stale body must be refetched in full next time
    # so link discovery and staging are not suppressed by a 304.
    if exc.code == "STALE_ACQUISITION":
        logger.warning("stale acquisition for source %s url %s not staged; check crawl worker clocks",
                       source.id, requested)
    source.last_crawled_at = now
    source.last_success_at = now
    source.last_error_code = None
    fetch_row = SourceFetch(
        source_id=source.id, requested_url=requested, final_url=result.final_url, http_status=result.status,
        content_type=result.content_type, etag=None, last_modified_header=None,
        content_hash=result.content_hash if exc.code != "STALE_ACQUISITION" else None, fetched_at=now,
        duration_ms=result.duration_ms, result_status="not_staged", error_code=exc.code, error_message=str(exc)[:255])
    db.add(fetch_row)
    db.commit()
    return fetch_row


def _text_needs_refresh(db: Session, source_id: uuid.UUID, previous: SourceFetch) -> bool:
    """Whether the version in public use was read by an older text extractor.

    Rejected, withdrawn and pending pages are left alone.
    """
    from app.services.document_lifecycle import (
        ACQUISITION_EXTRACTOR, PDF_ACQUISITION_EXTRACTOR, acquisition_series_key,
    )
    latest = db.scalar(select(Document).where(
        Document.source_id == source_id,
        Document.series_key == acquisition_series_key(canonicalize_url(previous.final_url or previous.requested_url)),
    ).order_by(Document.version_number.desc()).limit(1))
    return (latest is not None and latest.is_public
            and latest.normalisation_version not in (ACQUISITION_EXTRACTOR, PDF_ACQUISITION_EXTRACTOR))


def _stage(db: Session, source: Source, requested: str, result: FetchResult, previous: SourceFetch | None,
           now: datetime) -> tuple[SourceFetch, Document | None]:
    """One transaction: fetch receipt, private pending version, review event, source bookkeeping."""
    from app.services.document_lifecycle import register_acquisition

    same_content = previous is not None and previous.content_hash == result.content_hash
    source.last_crawled_at = now
    fetch_row = SourceFetch(
        source_id=source.id, requested_url=requested, final_url=result.final_url,
        http_status=result.status, content_type=result.content_type, etag=result.etag,
        last_modified_header=result.last_modified, content_hash=result.content_hash or (previous.content_hash if previous else None),
        fetched_at=now, duration_ms=result.duration_ms,
        result_status="not_modified" if result.status == 304 or same_content else "changed",
    )
    db.add(fetch_row)
    db.flush()
    document = None
    if result.status == 200 and not same_content:
        staged = register_acquisition(
            db, source_id=source.id, canonical_url=canonicalize_url(result.final_url), raw=result.body,
            content_type=result.content_type, retrieved_at=now, fetch_id=fetch_row.id,
            requested_url=requested, http_status=result.status)
        if staged.created:
            document = staged.document
        else:
            fetch_row.result_status = "duplicate"
    source.last_success_at = now
    source.last_error_code = None
    db.commit()
    return fetch_row, document


def fetch_and_record(db: Session, source: Source, url: str, *, fetch=fetch_source_url, before_fetch=None) -> tuple[SourceFetch, Document | None, FetchResult | None]:
    """Fetch one URL and stage any new representation as a private pending version.

    Returns the new version only when one was created. Staging commits atomically or
    not at all; claim extraction runs afterwards in its own transaction, so its
    failure leaves a recoverable private pending version and never admits it.
    """
    from app.services.document_lifecycle import AcquisitionRejected

    requested = canonicalize_url(url)
    previous = _latest_fetch(db, source.id, requested)
    if previous is not None and _text_needs_refresh(db, source.id, previous):
        previous = None  # fetch in full: "nothing changed" is true of the page, not of our text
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
        now = datetime.now(timezone.utc)  # acquisition instant: after the bytes arrived
    except FetchError as exc:
        return _record_failure(db, source, requested, now, exc.code, str(exc)), None, None
    source_id = source.id
    try:
        try:
            fetch_row, document = _stage(db, source, requested, result, previous, now)
        except IntegrityError:
            # A concurrent writer won the version identity. Reload and resolve once;
            # identical bytes now replay that writer's version.
            db.rollback()
            source = db.get(Source, source_id)
            fetch_row, document = _stage(db, source, requested, result, previous, now)
    except AcquisitionRejected as exc:
        db.rollback()
        try:
            source = db.get(Source, source_id)
            if exc.code in NOT_STAGEABLE:
                # Fetched successfully but not evidence (for example a feed or sitemap).
                # Record it, keep link discovery working, and do not trigger retries.
                return _record_not_staged(db, source, requested, result, now, exc), None, result
            return _record_failure(db, source, requested, now, exc.code, str(exc)), None, None
        except Exception:
            db.rollback()
            logger.exception("could not record rejected acquisition for source %s", source_id)
            raise
    except Exception as exc:
        db.rollback()
        try:
            _record_failure(db, db.get(Source, source_id), requested, now, "STAGING_FAILED", type(exc).__name__)
        except Exception:
            db.rollback()
            logger.exception("could not record staging failure for source %s", source_id)
        raise
    if document is not None:
        document_id = document.id
        try:
            ingest_document(db, document_id)
        except Exception as exc:
            db.rollback()
            logger.warning("claim extraction failed for pending document %s: %s", document_id, type(exc).__name__)
            try:  # durable marker for recovery; the version stays private and pending
                db.add(AuditEvent(actor_type="system", event_type="document.extraction_failed", entity_type="document",
                                  entity_id=document_id, correlation_id=str(fetch_row.id),
                                  event_payload_json={"error": type(exc).__name__}))
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("could not record extraction failure for document %s", document_id)
    return fetch_row, document, result


# Lists of named people are not downloaded at all; document_lifecycle refuses any that slip through.
_PEOPLE_LIST = re.compile(r"candidate|nominat|final-?list|particulars|voters?-?(?:register|list)|ad-?hoc-?staff", re.I)


def _is_pdf_url(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(".pdf")


# Pages whose address matches _PEOPLE_LIST but which list no people. Each was read
# by hand: the page names states and links to per-state PDFs, and those PDFs stay
# refused. Exact host and path only; add one only after reading the page.
_NOT_PEOPLE_LISTS = frozenset({
    # 2027 governorship candidates notice: the 28 state names and download links.
    ("www.inecnigeria.org", "/press/updated-final-list-of-candidates-for-2027-governorship-election"),
})


def _may_list_people(url: str) -> bool:
    parts = urlsplit(url)
    if (parts.hostname, parts.path.rstrip("/")) in _NOT_PEOPLE_LISTS:
        return False
    return bool(_PEOPLE_LIST.search(re.sub(r"[\s_]+|%20", "-", parts.path)))


def _pdfs_to_fetch(db: Session, source_id: uuid.UUID, links: list[str]) -> list[str]:
    """Never-fetched PDFs first, then the ones checked longest ago, so a long list
    is completed over several crawls instead of repeating its first entries."""
    links = [link for link in links if not _may_list_people(link)]
    if not links:
        return []
    checked = dict(db.execute(
        select(SourceFetch.requested_url, func.max(SourceFetch.fetched_at))
        .where(SourceFetch.source_id == source_id, SourceFetch.requested_url.in_(links))
        .group_by(SourceFetch.requested_url)).all())
    fresh = [link for link in links if link not in checked]
    return (fresh + sorted((link for link in links if link in checked), key=checked.get))[:MAX_DISCOVERED_PDFS]


def crawl_source(
    db: Session,
    source_id: uuid.UUID,
    *,
    fetch=fetch_source_url,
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

        spider = SourceSpider(source.allowed_domains, source.allowed_paths)

        def links_in(page: FetchResult | None) -> list[str]:
            if page is None or page.status != 200 or "pdf" in (page.content_type or "").lower():
                return []
            return spider.parse_links(page.final_url, page.body, page.content_type)

        def follow(link: str) -> FetchResult | None:
            nonlocal fetched, changed
            pace(max(1, 60 / source.rate_limit_per_minute))
            _, child_document, child = fetch_and_record(db, source, link, fetch=fetch, before_fetch=validate_access)
            fetched += 1
            changed += int(child_document is not None)
            return child

        links = [link for link in links_in(result) if link != result.final_url]
        pdfs = [link for link in links if _is_pdf_url(link)]
        for link in [link for link in links if not _is_pdf_url(link)][:MAX_DISCOVERED_PAGES]:
            # Notices often hold only a download link, so PDFs are followed one level deeper.
            pdfs += [found for found in links_in(follow(link)) if _is_pdf_url(found)]
        for link in _pdfs_to_fetch(db, source.id, list(dict.fromkeys(pdfs))):
            follow(link)
    return {"source_id": str(source.id), "fetched": fetched, "changed": changed, "status": first.result_status}
