"""Scheduled passage/embedding maintenance for retrieval v2."""

from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Document
from app.db.session import SessionLocal
from app.services.embedding_index import embed_missing_documents
from app.services.embeddings import embedding_configured
from app.services.passages import ensure_document_passages
from app.services.qa_observability import purge_expired_traces
from app.services.syndication import link_syndicated_documents
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="intelligence.sync")
def sync_intelligence(limit: int = 200) -> dict[str, int]:
    """Create passages and (when configured) embeddings for new approved versions."""
    settings = get_settings()
    passages = 0
    with SessionLocal() as db:
        documents = list(
            db.scalars(
                select(Document)
                .where(Document.is_public.is_(True), Document.reviewed_at.is_not(None))
                .order_by(Document.created_at.desc())
                .limit(max(1, limit))
            ).all()
        )
        for document in documents:
            if not document.text_content:
                continue
            try:
                rows = ensure_document_passages(db, document, settings)
                passages += len(rows)
            except Exception as exc:  # noqa: BLE001 - one bad document must not stop the batch
                db.rollback()
                logger.warning(
                    "intelligence.passages.failed",
                    extra={"document_id": str(document.id), "error_type": type(exc).__name__},
                )
        db.commit()
        try:
            syndicated = link_syndicated_documents(db)
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            syndicated = {"documents_scanned": 0, "syndicated_documents": 0}
            logger.warning(
                "intelligence.syndication.failed",
                extra={"error_type": type(exc).__name__},
            )
    embedded = {"documents_embedded": 0, "passages_embedded": 0}
    if embedding_configured(settings):
        with SessionLocal() as db:
            try:
                embedded = embed_missing_documents(db, settings, limit=limit)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "intelligence.embeddings.failed",
                    extra={"error_type": type(exc).__name__},
                )
    return {"passages": passages, **embedded, **syndicated}


@celery_app.task(name="intelligence.purge_traces")
def purge_traces() -> dict[str, int]:
    with SessionLocal() as db:
        return purge_expired_traces(db)
