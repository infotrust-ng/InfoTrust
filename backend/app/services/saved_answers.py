"""What a phone needs to keep its saved answers honest: no AI call, and no question is sent.

The website keeps answers on the person's own device. When it is online again it sends only
the numbers of the sources behind them, and learns which are no longer in use.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Collection
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.db.models import AuditEvent, Document, DocumentSupersession, Report, ReportVersion, Source
from app.modules.ai.common_answers import COMMON, PAGES, fingerprint
from app.services.temporal_eligibility import current_document
from app.services.temporal_query import LAGOS

logger = logging.getLogger(__name__)


def _pages_in_use(now: datetime):
    """Approved pages that an answer may use today; a newer copy of the same page replaces the older one."""
    newer = aliased(Document)
    replaced = and_(Document.series_key.like("url-sha256:%"), select(newer.id).where(
        newer.source_id == Document.source_id, newer.series_key == Document.series_key,
        newer.version_number > Document.version_number, newer.is_public.is_(True),
        newer.reviewed_by.is_not(None), newer.reviewed_at <= now,
        or_(newer.effective_from.is_(None), newer.effective_from <= now)).exists())
    return select(Document).join(Source, Document.source_id == Source.id).where(
        Document.is_public.is_(True), Source.is_enabled.is_(True), Source.approved_at <= now,
        current_document(now), ~replaced)


def _reports_in_use(now: datetime):
    newer = aliased(ReportVersion)
    replaced = select(newer.id).where(
        newer.report_id == ReportVersion.report_id, newer.version_number > ReportVersion.version_number,
        newer.published_at <= now).exists()
    return select(ReportVersion).join(Report, ReportVersion.report_id == Report.id).where(
        Report.publication_status == "published", Report.visibility == "public",
        ReportVersion.published_at <= now, ~replaced)


def gone(db: Session, wanted: Collection[uuid.UUID], now: datetime) -> list[uuid.UUID]:
    """Those of these sources that were withdrawn, replaced or switched off, or never existed."""
    wanted = set(wanted)
    if not wanted:
        return []
    pages = db.scalars(_pages_in_use(now).where(Document.id.in_(wanted)).with_only_columns(Document.id))
    reports = db.scalars(_reports_in_use(now).where(ReportVersion.id.in_(wanted)).with_only_columns(ReportVersion.id))
    return sorted(wanted - set(pages) - set(reports))


def changed_at(db: Session) -> datetime | None:
    """When a source was last approved, replaced, withdrawn or restored, or a report published."""
    times = [
        db.scalar(select(func.max(Document.reviewed_at)).where(Document.is_public.is_(True))),
        *db.execute(select(func.max(DocumentSupersession.approved_at), func.max(DocumentSupersession.dismissed_at),
                           func.max(DocumentSupersession.withdrawn_at))).one(),
        db.scalar(select(func.max(ReportVersion.published_at))),
        db.scalar(select(func.max(AuditEvent.created_at)).where(
            AuditEvent.event_type.in_(("document.withdrawn", "document.restored")))),
    ]
    known = [time if time.tzinfo else time.replace(tzinfo=timezone.utc) for time in times if time is not None]
    return max(known, default=None)


def common_answers(db: Session, now: datetime) -> list[dict]:
    """The common answers whose pages are in use and still say what the texts were written from."""
    found: dict[str, list[Document]] = {}
    for page in db.scalars(_pages_in_use(now).where(Document.canonical_url.in_(PAGES))):
        found.setdefault(page.canonical_url, []).append(page)
    same = {}
    for url, wanted in PAGES.items():
        pages = found.get(url, [])
        if len(pages) == 1 and fingerprint(pages[0].text_content or "") == wanted:
            same[url] = pages[0]
        else:
            logger.warning("saved_answers.common.source_changed", extra={"qa": {"page": url, "in_use": len(pages)}})
    answers = []
    for name, common in COMMON.items():
        if now.astimezone(LAGOS).date() > common.last_day or any(url not in same for url in common.pages):
            continue
        sources = [{
            "evidence_id": str(page.id), "kind": "official_source", "publisher": page.publisher or "INEC",
            "url": page.canonical_url, "published_at": page.published_at, "retrieved_at": page.retrieved_at,
            "superseded": False, "version_number": page.version_number,
        } for page in (same[url] for url in common.pages)]
        for language in common.languages():
            answers.append({
                "id": f"{name}.{language}", "language": language, "questions": list(common.ask[language]),
                "text": common.say[language], "english": common.say["en"], "sources": sources,
                # The address of a native speaker's approved recording. There are none yet.
                "recording_url": None,
            })
    return answers
