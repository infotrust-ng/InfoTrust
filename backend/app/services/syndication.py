"""Deterministic syndication linking for public document versions.

Exact byte-identical copies across different sources are marked as syndicated and
point at the earliest retrieved original. This does not decide independence by
itself; it gives reviewers and the selection gate the original work to inspect.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, Source


def link_syndicated_documents(db: Session, *, limit: int = 500) -> dict[str, int]:
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.is_public.is_(True), Document.content_hash.is_not(None))
            .order_by(Document.retrieved_at, Document.id)
            .limit(max(1, limit))
        ).all()
    )
    groups: dict[str, list[Document]] = defaultdict(list)
    for document in documents:
        if document.content_hash:
            groups[document.content_hash].append(document)

    updated = 0
    floor = datetime.min.replace(tzinfo=timezone.utc)
    for group in groups.values():
        if len(group) < 2:
            continue
        canonical = min(
            group,
            key=lambda item: (item.retrieved_at or floor, str(item.id)),
        )
        canonical_source = db.get(Source, canonical.source_id) if canonical.source_id else None
        for document in group:
            if document.id == canonical.id or document.source_id == canonical.source_id:
                continue
            if (
                document.is_syndicated
                and document.original_document_id == canonical.id
            ):
                continue
            document.is_syndicated = True
            document.original_document_id = canonical.id
            document.original_publisher = (
                canonical.publisher
                or (canonical_source.publisher if canonical_source else None)
            )
            document.original_url = canonical.canonical_url
            updated += 1
    if updated:
        db.flush()
    return {"documents_scanned": len(documents), "syndicated_documents": updated}
