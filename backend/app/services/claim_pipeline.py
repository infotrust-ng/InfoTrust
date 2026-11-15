"""Traceable document/submission to candidate claim persistence."""

import hashlib
import logging
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Claim, Document, Submission
from app.modules.ai import TextInput, TextPipeline
from app.modules.ai.providers.base import ProviderError
from app.services.deduplication import record_cluster
from app.services.extraction import extract_candidate_claims, visible_text
from app.services.fetcher import fetch_url
from app.services.normalisation import NORMALISATION_VERSION, claim_hash, normalise_claim

logger = logging.getLogger(__name__)


def ingest_document(
    db: Session, document_id: uuid.UUID, *, pipeline: TextPipeline | None = None,
) -> list[Claim]:
    """Create candidate claims once per document and hash, preserving provenance."""
    document = db.get(Document, document_id)
    if document is None:
        raise LookupError("document not found")
    if not document.text_content:
        return []
    if db.scalar(select(Claim.id).where(Claim.document_id == document.id).limit(1)) is not None:
        return []
    if db.bind.dialect.name == "postgresql" and db.scalar(select(AuditEvent.id).where(
        AuditEvent.event_type == "document.triaged", AuditEvent.entity_id == document.id,
    ).limit(1)) is not None:
        return []
    candidates = extract_candidate_claims(document.text_content)
    triage = None
    if pipeline is not None and 0 < len(document.text_content) <= 20_000:
        try:
            # One provider call. The model's source spans have already been checked
            # against the original text by TextPipeline.
            triage = pipeline.run_with_metadata(
                TextInput(content_id=document.id, text=document.text_content)
            )
        except (ProviderError, ValueError) as error:
            logger.warning("text triage fallback document_id=%s reason=%s", document.id, type(error).__name__)
    if triage is not None:
        result = triage.result
        document.language = result.triage.language.primary
        candidates = [
            candidate for candidate in result.triage.claims
            if candidate.kind == "factual" and candidate.requires_verification
        ]
        if db.bind.dialect.name == "postgresql":
            metadata = result.metadata
            usage = triage.usage
            db.add(AuditEvent(
                actor_type="system", event_type="document.triaged", entity_type="document",
                entity_id=document.id, correlation_id=str(document.submission_id or document.id),
                event_payload_json={
                    "language": result.triage.language.model_dump(),
                    "topics": result.triage.relevance.topics,
                    "abstained": result.triage.abstained,
                    "provider": metadata.provider, "model": metadata.model,
                    "model_version": metadata.model_version,
                    "prompt_version": metadata.prompt_version,
                    "mock": metadata.mock,
                    "usage": {
                        "prompt_tokens": usage.prompt_tokens if usage else None,
                        "output_tokens": usage.output_tokens if usage else None,
                        "total_tokens": usage.total_tokens if usage else None,
                    },
                },
            ))
    created: list[Claim] = []
    for candidate in candidates:
        text = candidate.original_quote if triage is not None else candidate.text
        normalised = normalise_claim(text)
        digest = claim_hash(text)
        existing = db.scalar(select(Claim).where(
            Claim.document_id == document.id, Claim.claim_hash == digest,
        ))
        if existing is not None:
            continue
        claim = Claim(
            document_id=document.id, submission_id=document.submission_id,
            claim_text=text,
            claim_language=document.language if triage is not None else candidate.language,
            normalised_claim=normalised, claim_hash=digest,
            topic=triage.result.triage.relevance.topics[0] if triage else None,
            impact_level="medium",
            extraction_method="ai-text-triage-v1" if triage else f"rules-{NORMALISATION_VERSION}",
        )
        db.add(claim)
        db.flush()
        record_cluster(db, claim.id, normalised)
        if triage is not None and db.bind.dialect.name == "postgresql":
            metadata = triage.result.metadata
            usage = triage.usage
            db.add(AuditEvent(
                actor_type="system", event_type="claim.triaged", entity_type="claim",
                entity_id=claim.id, correlation_id=str(document.id),
                event_payload_json={
                    "start": candidate.start, "end": candidate.end,
                    "original_quote": candidate.original_quote,
                    "kind": candidate.kind,
                    "requires_verification": candidate.requires_verification,
                    "language": triage.result.triage.language.model_dump(),
                    "topics": triage.result.triage.relevance.topics,
                    "provider": metadata.provider, "model": metadata.model,
                    "model_version": metadata.model_version,
                    "prompt_version": metadata.prompt_version,
                    "mock": metadata.mock,
                    "usage": {
                        "prompt_tokens": usage.prompt_tokens if usage else None,
                        "output_tokens": usage.output_tokens if usage else None,
                        "total_tokens": usage.total_tokens if usage else None,
                    },
                },
            ))
        created.append(claim)
    db.commit()
    return created


def ingest_submission(
    db: Session, submission_id: uuid.UUID, *, pipeline: TextPipeline | None = None,
) -> list[Claim]:
    """Build a private document from text or a safely revalidated public URL."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise LookupError("submission not found")
    document = db.scalar(select(Document).where(Document.submission_id == submission.id))
    if document is None:
        if submission.text_input:
            raw = submission.text_input.encode("utf-8")
            text = submission.text_input
            content_type = "text/plain"
            canonical_url = None
        elif submission.original_url:
            host = urlsplit(submission.original_url).hostname
            if not host:
                raise ValueError("submission URL has no host")
            result = fetch_url(submission.original_url, allowed_domains=[host])
            if result.status != 200:
                raise ValueError("submission URL did not return content")
            raw = result.body
            text = visible_text(raw, result.content_type)
            content_type = result.content_type
            canonical_url = result.final_url
        else:
            # Media extraction needs a separate OCR/PDF parser. Do not invent text.
            return []
        document = Document(
            submission_id=submission.id, canonical_url=canonical_url,
            retrieved_at=datetime.now(timezone.utc), content_type=content_type,
            text_content=text, content_hash=hashlib.sha256(raw).hexdigest(),
            normalisation_version="document-v1", is_public=False,
        )
        db.add(document)
        db.flush()
        db.commit()
    return ingest_document(db, document.id, pipeline=pipeline)
