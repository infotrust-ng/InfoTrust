#!/usr/bin/env python3
"""Backfill passages for approved, public document versions.

Run from the backend environment with the application PYTHONPATH:

    python -m scripts.backfill_passages --limit 1000
    python -m scripts.backfill_passages --apply

The script is idempotent. It only reads approved/public documents and never
changes their source text.
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Document
from app.db.session import SessionLocal
from app.services.passages import ensure_document_passages


def run(db: Session, *, apply: bool, limit: int) -> dict[str, int]:
    settings = get_settings()
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.is_public.is_(True), Document.reviewed_at.is_not(None))
            .order_by(Document.created_at.desc())
            .limit(limit)
        ).all()
    )
    processed = 0
    created = 0
    skipped = 0
    for document in documents:
        if not document.text_content:
            skipped += 1
            continue
        existing = ensure_document_passages(db, document, settings)
        if existing:
            created += len(existing) if not apply else 0
        processed += 1
    if apply:
        db.commit()
    else:
        db.rollback()
    return {"documents": processed, "passages_created": created, "skipped": skipped}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="persist passages (default: dry run)")
    parser.add_argument("--limit", type=int, default=1000, help="maximum document versions to inspect")
    args = parser.parse_args()
    with SessionLocal() as db:
        result = run(db, apply=args.apply, limit=max(1, args.limit))
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
