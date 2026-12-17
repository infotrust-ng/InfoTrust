#!/usr/bin/env python3
"""Backfill hosted embeddings for approved document passages.

This is idempotent and safe to run repeatedly. It does not store excerpts in
logs and does not call the model for passages whose model/version already match.

    python -m scripts.backfill_embeddings --limit 1000 --apply
"""
from __future__ import annotations

import argparse
import sys

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.embedding_index import embed_missing_documents


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="persist embeddings (default: dry run)")
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args()
    with SessionLocal() as db:
        if not args.apply:
            from sqlalchemy import func, select

            from app.db.models import DocumentPassage

            count = db.scalar(
                select(func.count()).select_from(DocumentPassage).where(
                    DocumentPassage.embedding.is_(None)
                )
            )
            print({"passages_missing_embedding": int(count or 0), "dry_run": True})
            return 0
        result = embed_missing_documents(db, get_settings(), limit=max(1, args.limit))
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
