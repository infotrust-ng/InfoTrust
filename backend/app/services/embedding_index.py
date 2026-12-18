"""Batch passage embedding and backfill for retrieval v2."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Document, DocumentPassage
from app.services.embeddings import EmbeddingProvider, build_embedding_provider, embed_texts, embedding_configured, passage_input
from app.services.passages import ensure_document_passages, passage_context

logger = logging.getLogger(__name__)
_indexing = threading.Lock()  # approvals made close together index one after the other


def _needs_embedding(passage: DocumentPassage, model: str, version: str) -> bool:
    return (
        passage.embedding is None
        or passage.embedding_model != model
        or passage.embedding_version != version
    )


def embed_document_passages(
    db: Session,
    document: Document,
    settings: Settings,
    *,
    provider: EmbeddingProvider | None = None,
) -> int:
    """Embed missing/stale passages for one document version. Returns rows updated."""
    if provider is None:
        provider = build_embedding_provider(settings)
    passages = ensure_document_passages(db, document, settings)
    pending = [
        passage for passage in passages
        if _needs_embedding(passage, provider.model, provider.version)
    ]
    if not pending:
        return 0
    context = passage_context(document)
    vectors = embed_texts(
        provider, [passage_input(passage.text, context) for passage in pending],
        batch_size=settings.embedding_batch_size,
    )
    if len(vectors) != len(pending):
        raise RuntimeError("embedding count did not match passage count")
    now = datetime.now(timezone.utc)
    for passage, vector in zip(pending, vectors):
        passage.embedding = vector
        passage.embedding_model = provider.model
        passage.embedding_version = provider.version
        passage.embedded_at = now
    db.flush()
    return len(pending)


def embed_missing_documents(
    db: Session,
    settings: Settings,
    *,
    limit: int = 100,
    provider: EmbeddingProvider | None = None,
) -> dict[str, int]:
    """Backfill approved public documents; intended for a scheduler/operator run."""
    if not embedding_configured(settings):
        raise RuntimeError("Embedding API is not configured")
    if provider is None:
        provider = build_embedding_provider(settings)
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.is_public.is_(True), Document.reviewed_at.is_not(None))
            .order_by(Document.created_at.desc())
            .limit(limit)
        ).all()
    )
    documents_done = 0
    passages_done = 0
    for document in documents:
        changed = embed_document_passages(db, document, settings, provider=provider)
        if changed:
            documents_done += 1
            passages_done += changed
            db.commit()
    return {"documents_embedded": documents_done, "passages_embedded": passages_done}


def index_approved_documents(limit: int = 25) -> None:
    """Index whatever is approved and not indexed yet. Runs after an approval.

    Word search covers a document at once, so a failure here only delays its
    semantic search until the next approval or scheduled run.
    """
    from app.core.config import get_settings
    from app.db.session import SessionLocal

    settings = get_settings()
    if settings.retrieval_mode != "hybrid" or not embedding_configured(settings):
        return
    try:
        with _indexing, SessionLocal() as db:
            result = embed_missing_documents(db, settings, limit=limit)
        logger.info("intelligence.embeddings.indexed", extra={"embedding": result})
    except Exception as exc:  # noqa: BLE001 - the approval already succeeded
        logger.warning("intelligence.embeddings.failed", extra={"error_type": type(exc).__name__})
