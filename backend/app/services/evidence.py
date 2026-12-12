"""Retrieve evidence only from approved, public, previously fetched documents."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.temporal_eligibility import current_document
from app.db.models import AuditEvent, Claim, Document, EvidenceItem, Source
from app.schemas.assessment import EvidenceContext
from app.services.normalisation import normalise_text

if TYPE_CHECKING:
    from app.modules.ai import TranslationPipeline

logger = logging.getLogger(__name__)


_TERM = re.compile(r"\w{3,}", re.UNICODE)


def _search_terms(text: str) -> list[str]:
    return list(dict.fromkeys(_TERM.findall(text.casefold())))[:12]


def build_search_statement(claim: Claim, *, limit: int = 10, search_terms: list[str] | None = None):
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    terms = search_terms if search_terms is not None else _search_terms(claim.normalised_claim)
    if not terms:
        return None
    vector = func.to_tsvector("simple", func.coalesce(Document.text_content, ""))
    query = func.to_tsquery("simple", " | ".join(terms))
    rank = func.ts_rank_cd(vector, query).label("relevance")
    return (
        select(Document, Source, rank)
        .join(Source, Document.source_id == Source.id)
        .where(
            Document.id != claim.document_id,
            Document.is_public.is_(True), current_document(datetime.now(timezone.utc)),
            Document.canonical_url.is_not(None),
            Document.text_content.is_not(None),
            Source.is_enabled.is_(True),
            Source.approved_at.is_not(None),
            vector.op("@@")(query),
        )
        .order_by(rank.desc(), Document.retrieved_at.desc(), Document.id)
        .limit(limit)
    )


def _excerpt(text: str, terms: list[str], max_chars: int = 600) -> str:
    cleaned = normalise_text(text)
    lowered = cleaned.casefold()
    positions = [lowered.find(term) for term in terms]
    found = [position for position in positions if position >= 0]
    start = max(0, min(found) - 120) if found else 0
    return cleaned[start:start + max_chars]


def search_and_record_evidence(
    db: Session,
    claim_id: uuid.UUID,
    *,
    limit: int = 10,
    translation_pipeline: TranslationPipeline | None = None,
) -> list[EvidenceItem]:
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise LookupError("claim not found")
    terms = _search_terms(claim.normalised_claim)
    english: str | None = None

    # Connect multilingual translation to evidence retrieval while strictly preserving original claim text
    if translation_pipeline is not None and claim.claim_language and claim.claim_language not in {"en", "und"}:
        if claim.claim_language in {"ha", "yo", "ig", "pcm"}:
            try:
                handoff = translation_pipeline.translate_claim(
                    claim_id=claim.id,
                    original_text=claim.claim_text,
                    source_language=claim.claim_language,
                    target_language="en",
                )
                if db.bind.dialect.name == "postgresql":
                    db.add(AuditEvent(
                        actor_type="system",
                        event_type="claim.translated",
                        entity_type="claim",
                        entity_id=claim.id,
                        correlation_id=str(claim.document_id),
                        event_payload_json=handoff.model_dump(mode="json"),
                    ))
                translated_terms = _search_terms(handoff.translated_text)
                terms = list(dict.fromkeys(terms + translated_terms))[:12]
                english = handoff.translated_text
            except Exception as exc:
                logger.warning("multilingual translation fallback for claim %s: %s", claim.id, exc)

    # Primary path: the QA retrieval stack (approved + current + temporally
    # eligible documents, windowed excerpts) and the deterministic evidence gate.
    from app.services.claim_verification import load_structure, proposition_of, retrieve_for_claim
    from app.services.qa_retrieval import RetrievalError

    try:
        retrieval = retrieve_for_claim(
            db, claim, proposition_of(claim, load_structure(db, claim.id)), english=english,
        )
    except RetrievalError as exc:
        logger.warning("qa retrieval unavailable for claim %s: %s", claim.id, exc.code)
    else:
        return _record_selected(db, claim, retrieval.selection.selected)

    # Fallback only: legacy PostgreSQL full-text path when QA retrieval cannot run.
    if db.bind.dialect.name != "postgresql":
        return []

    statement = build_search_statement(claim, limit=limit, search_terms=terms)
    if statement is None:
        return []
    evidence: list[EvidenceItem] = []
    for document, source, rank in db.execute(statement):
        existing = db.scalar(select(EvidenceItem).where(
            EvidenceItem.claim_id == claim.id,
            EvidenceItem.document_id == document.id,
            EvidenceItem.content_hash == document.content_hash,
        ))
        if existing is not None:
            evidence.append(existing)
            continue
        item = EvidenceItem(
            claim_id=claim.id, document_id=document.id,
            url=document.canonical_url, publisher=document.publisher or source.publisher,
            source_type=source.source_type, published_at=document.published_at,
            retrieved_at=document.retrieved_at,
            relevant_excerpt=_excerpt(document.text_content, terms),
            # Search relevance is not a truth judgement. Direction stays context
            # until a reviewer or grounded assessment determines a stance.
            evidence_direction="context", relevance_score=min(1.0, max(0.0, float(rank))),
            content_hash=document.content_hash,
        )
        db.add(item)
        evidence.append(item)
    db.commit()
    return evidence


def _record_selected(db: Session, claim: Claim, selected) -> list[EvidenceItem]:
    """Record gate-selected candidates; stance stays context until assessment."""
    evidence: list[EvidenceItem] = []
    for rank, candidate in enumerate(selected):
        document = db.get(Document, candidate.evidence_id)
        if document is None or not document.content_hash or not document.canonical_url:
            continue
        existing = db.scalar(select(EvidenceItem).where(
            EvidenceItem.claim_id == claim.id,
            EvidenceItem.document_id == document.id,
            EvidenceItem.content_hash == document.content_hash,
        ))
        if existing is not None:
            evidence.append(existing)
            continue
        source = db.get(Source, document.source_id)
        item = EvidenceItem(
            claim_id=claim.id, document_id=document.id,
            url=document.canonical_url, publisher=(document.publisher or source.publisher)[:255],
            source_type=source.source_type, published_at=document.published_at,
            retrieved_at=document.retrieved_at,
            relevant_excerpt=candidate.excerpt[:1_600],
            # Selection rank, not a truth judgement.
            evidence_direction="context", relevance_score=round(1.0 / (1 + rank), 6),
            content_hash=document.content_hash,
        )
        db.add(item)
        evidence.append(item)
    db.commit()
    return evidence


def approved_assessment_context(
    db: Session, claim_id: uuid.UUID, *, limit: int = 50,
) -> list[EvidenceContext]:
    """Load only current, approved source documents as model context."""
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    rows = db.execute(
        select(EvidenceItem, Document, Source)
        .join(Document, EvidenceItem.document_id == Document.id)
        .join(Source, Document.source_id == Source.id)
        .where(
            EvidenceItem.claim_id == claim_id,
            Document.is_public.is_(True), current_document(datetime.now(timezone.utc)),
            Document.canonical_url.is_not(None),
            Document.text_content.is_not(None),
            Source.is_enabled.is_(True),
            Source.approved_at.is_not(None),
            EvidenceItem.content_hash == Document.content_hash,
            EvidenceItem.url == Document.canonical_url,
        )
        .order_by(EvidenceItem.created_at, EvidenceItem.id)
        .limit(limit)
    ).all()
    return [
        EvidenceContext(
            id=item.id, excerpt=item.relevant_excerpt,
            publisher=item.publisher, url=item.url,
            direction=item.evidence_direction,
            relevance_score=item.relevance_score,
            source_type=item.source_type,
            published_at=item.published_at,
            retrieved_at=item.retrieved_at,
            content_hash=item.content_hash,
        )
        for item, _, _ in rows
    ]
