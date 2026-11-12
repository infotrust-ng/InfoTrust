"""Traceable document/submission to candidate claim persistence."""

import hashlib
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, Document, Submission
from app.services.deduplication import record_cluster
from app.services.extraction import extract_candidate_claims, visible_text
from app.services.fetcher import fetch_url
from app.services.normalisation import NORMALISATION_VERSION


def ingest_document(db: Session, document_id: uuid.UUID) -> list[Claim]:
    """Create candidate claims once per document and hash, preserving provenance."""
    document = db.get(Document, document_id)
    if document is None:
        raise LookupError("document not found")
    if not document.text_content:
        return []
    created: list[Claim] = []
    for candidate in extract_candidate_claims(document.text_content):
        existing = db.scalar(select(Claim).where(
            Claim.document_id == document.id, Claim.claim_hash == candidate.hash,
        ))
        if existing is not None:
            continue
        claim = Claim(
            document_id=document.id, submission_id=document.submission_id,
            claim_text=candidate.text, claim_language=candidate.language,
            normalised_claim=candidate.normalised, claim_hash=candidate.hash,
            impact_level="medium", extraction_method=f"rules-{NORMALISATION_VERSION}",
        )
        db.add(claim)
        db.flush()
        record_cluster(db, claim.id, candidate.normalised)
        created.append(claim)
    db.commit()
    return created


def ingest_submission(db: Session, submission_id: uuid.UUID) -> list[Claim]:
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
    return ingest_document(db, document.id)
