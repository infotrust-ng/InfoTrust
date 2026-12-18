#!/usr/bin/env python3
"""Crawl one approved source from this computer, without Redis or a worker.

Put the database URL in ``backend/.env`` (untracked) under its own name, so that
tests and other tools never pick up the production database by accident:

    CRAWL_DATABASE_URL=postgresql://...

Then, from ``backend/``:

    python -m scripts.crawl_local                          # list sources
    python -m scripts.crawl_local --source "INEC" --max-links 5
    python -m scripts.crawl_local --source "INEC" --page https://www.inecnigeria.org/contact

Uses the same crawler as the worker: only approved and enabled sources, with
robots.txt, allowed domains and the source's rate limit enforced. New pages and PDFs
are stored as private, pending documents; a reviewer must approve each one.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from dotenv import dotenv_values
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Document, Source, SourceFetch
from app.services import source_registry


def database_url() -> str:
    value = (os.environ.get("CRAWL_DATABASE_URL") or dotenv_values(".env").get("CRAWL_DATABASE_URL") or "").strip()
    if not value:
        raise SystemExit("Set CRAWL_DATABASE_URL in backend/.env first.")
    for prefix in ("postgresql://", "postgres://"):
        if value.startswith(prefix):
            return "postgresql+psycopg://" + value[len(prefix):]
    return value


def choose(sources: list[Source], wanted: str) -> Source:
    matches = [s for s in sources if wanted.casefold() in (s.name.casefold(), s.base_url.casefold(), str(s.id))]
    if len(matches) != 1:
        raise SystemExit(f"No single source is named {wanted!r}. Run without --source to list them.")
    source = matches[0]
    if not source.is_enabled or source.approved_at is None:
        raise SystemExit(f"{source.name} is not approved and enabled.")
    return source


def fetch_pages(db: Session, source: Source, pages: list[str], fetch=source_registry.fetch_source_url,
                pace=time.sleep) -> dict[str, int | str]:
    """Fetch exactly these pages, under the source's domain, robots and rate rules."""
    if any(source_registry._may_list_people(page) for page in pages):
        raise SystemExit("A page looks like a list of people. Personal data must not be collected.")
    policy = source_registry.RobotsPolicy(source, fetch=fetch)
    changed, status = 0, "failed"
    for index, page in enumerate(pages):
        if index:
            pace(max(1, 60 / source.rate_limit_per_minute))
        row, document, _ = source_registry.fetch_and_record(db, source, page, fetch=fetch, before_fetch=policy)
        changed += document is not None
        if row.result_status != "failed":
            status = row.result_status
    return {"fetched": len(pages), "changed": changed, "status": status}


def run(db: Session, wanted: str | None, max_links: int, max_pdfs: int = 10, pages: list[str] | None = None) -> int:
    sources = source_registry.list_sources(db, include_disabled=True)
    if wanted is None:
        for s in sources:
            print(f"{'enabled ' if s.is_enabled else 'disabled'}  {s.name}  {s.base_url}")
        return 0
    source = choose(sources, wanted)
    source_id, name = source.id, source.name
    seen = set(db.scalars(select(SourceFetch.id).where(SourceFetch.source_id == source_id)))
    scope = f"{len(pages)} chosen pages" if pages else f"1 page and up to {max_links} links and {max_pdfs} PDFs"
    print(f"Crawling {name}: {scope}, "
          f"{source.rate_limit_per_minute} pages a minute. This can take a few minutes; results print at the end.", flush=True)
    source_registry.MAX_DISCOVERED_PAGES = max_links
    source_registry.MAX_DISCOVERED_PDFS = max_pdfs
    result = fetch_pages(db, source, pages) if pages else source_registry.crawl_source(db, source_id)
    for fetch in db.scalars(select(SourceFetch).where(SourceFetch.source_id == source_id)
                            .order_by(SourceFetch.fetched_at)):
        if fetch.id not in seen:
            print(f"  {fetch.result_status:<12} {fetch.error_code or '':<20} {fetch.requested_url}")
    pending = len(db.scalars(select(Document.id).where(
        Document.source_id == source_id, Document.reviewed_at.is_(None))).all())
    print(f"Fetched {result['fetched']}, new documents {result['changed']}, waiting for review {pending}.")
    return 1 if result["status"] == "failed" else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", help="exact source name, URL or ID (omit to list sources)")
    parser.add_argument("--max-links", type=int, default=5, choices=range(0, 11), metavar="0-10",
                        help="links to follow from the source page (default 5)")
    parser.add_argument("--max-pdfs", type=int, default=10, choices=range(0, 51), metavar="0-50",
                        help="PDFs to fetch, unseen ones first (default 10)")
    parser.add_argument("--page", action="append", metavar="URL",
                        help="fetch only this page or PDF of the source (repeat for more)")
    args = parser.parse_args()
    if args.page and not args.source:
        parser.error("--page needs --source")
    # prepare_threshold=None keeps Supabase's connection pooler working.
    engine = create_engine(database_url(), pool_pre_ping=True,
                           connect_args={"prepare_threshold": None, "connect_timeout": 15})
    try:
        with Session(engine, expire_on_commit=False) as db:
            return run(db, args.source, args.max_links, args.max_pdfs, args.page)
    except SQLAlchemyError as exc:
        # Driver messages can contain the host and user name; show the type only.
        raise SystemExit(f"Database error: {type(exc).__name__}. Check CRAWL_DATABASE_URL.") from None


if __name__ == "__main__":
    sys.exit(main())
