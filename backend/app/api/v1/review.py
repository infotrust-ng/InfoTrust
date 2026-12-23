"""Reviewer-only claim queue, detail and decisions."""

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.security import Principal, Role
from app.schemas.reports import CorrectionInput, DecisionInput
from app.db.models import AuditEvent, Document, DocumentSupersession, Source, User
from app.services.accounts import AccountInactive, ensure_active
from app.services.document_lifecycle import (
    ReviewedScope,
    approve_document,
    decide_edge,
    reject_document,
    withdraw_document,
    review_digest,
    review_representation,
)
from app.services.embedding_index import index_approved_documents
from app.services.review_ranking import RANKING_VERSION, QUESTIONS, RankInput, rank_pending
from app.services.review_scope import suggest_scope
from app.services.source_registry import _may_list_people
from app.services.report_publication import (
    PublicationError,
    claim_detail,
    decide,
    propose_correction,
    review_queue,
    unextracted_submission_queue,
)

router = APIRouter(prefix="/review", tags=["review"])
Database = Annotated[Session, Depends(get_db)]


def active_reviewer(
    principal: Annotated[Principal, Depends(require_roles(Role.REVIEWER, Role.ADMIN))],
    db: Database,
) -> Principal:
    """A reviewer/admin whose local account has not been disabled.

    Reads and decisions both pass through this dependency, so disabling an
    account stops it immediately rather than when its token happens to expire.
    """
    user = db.scalar(select(User).where(User.external_subject == principal.subject))
    try:
        ensure_active(user)
    except AccountInactive as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return principal


Reviewer = Annotated[Principal, Depends(active_reviewer)]


@router.get("/queue")
def queue(request: Request, principal: Reviewer, db: Database, limit: int = Query(20, ge=1, le=50)):
    return {"data": review_queue(db, limit), "request_id": request.state.request_id}


@router.get("/unextracted")
def unextracted_queue(request: Request, principal: Reviewer, db: Database, limit: int = Query(20, ge=1, le=50)):
    return {"data": unextracted_submission_queue(db, limit), "request_id": request.state.request_id}


@router.get("/claims/{claim_id}")
def detail(claim_id: uuid.UUID, request: Request, principal: Reviewer, db: Database):
    try:
        result = claim_detail(db, claim_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.post("/claims/{claim_id}/corrections", status_code=201)
def correction(claim_id: uuid.UUID, body: CorrectionInput, request: Request,
               principal: Reviewer, db: Database):
    try:
        result = propose_correction(db, claim_id, principal, request.state.request_id,
                                    body.label, body.summary, body.uncertainty, body.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.post("/assessments/{assessment_id}/decision")
def decision(assessment_id: uuid.UUID, body: DecisionInput, request: Request,
             principal: Reviewer, db: Database):
    try:
        result = decide(db, assessment_id, body.decision, principal,
                        request.state.request_id, body.reason, body.final_label)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


def _pending_documents(limit: int):
    """Fetched pages not yet approved or rejected, oldest first: the review queue."""
    return (select(Document).where(Document.source_id.is_not(None),
                                   Document.submission_id.is_(None), Document.reviewed_at.is_(None),
                                   ~select(AuditEvent.id).where(AuditEvent.entity_id == Document.id,
                                                                AuditEvent.event_type == "document.rejected").exists())
            .order_by(Document.created_at, Document.id).limit(limit))


@router.get("/evidence")
def evidence_queue(request: Request, principal: Reviewer, db: Database, limit: int = Query(20, ge=1, le=100)):
    documents = db.scalars(_pending_documents(limit).with_only_columns(Document.id)).all()
    edges = db.scalars(select(DocumentSupersession.id).where(DocumentSupersession.approved_at.is_(None), DocumentSupersession.dismissed_at.is_(None))
                       .order_by(DocumentSupersession.created_at, DocumentSupersession.id).limit(limit)).all()
    conflicts = db.scalars(select(AuditEvent.event_payload_json).where(
        AuditEvent.event_type == "evidence.conflict.opened").order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    return {"data": {"pending_documents": documents, "pending_corrections": edges, "conflicts": conflicts},
            "request_id": request.state.request_id}


def _rank_input(doc: Document, source_type: str | None) -> RankInput:
    return RankInput(id=str(doc.id), text=doc.text_content, source_type=source_type,
                     source_id=str(doc.source_id) if doc.source_id else None, url=doc.canonical_url,
                     series_key=doc.series_key, version_number=doc.version_number, created_at=doc.created_at,
                     may_list_people=bool(doc.canonical_url and _may_list_people(doc.canonical_url)))


@router.get("/evidence/ranking")
def evidence_ranking(request: Request, principal: Reviewer, db: Database, limit: int = Query(50, ge=1, le=100)):
    """Advice on which pending page to read first. Never part of what a reviewer attests to."""
    pending = db.execute(_pending_documents(limit).add_columns(Source.source_type)
                         .outerjoin(Source, Source.id == Document.source_id)).all()
    approved = db.execute(select(Document, Source.source_type).outerjoin(Source, Source.id == Document.source_id)
                          .where(Document.source_id.is_not(None), Document.submission_id.is_(None),
                                 Document.reviewed_at.is_not(None), Document.is_public.is_(True))).all()
    ranked = rank_pending([_rank_input(d, t) for d, t in pending], [_rank_input(d, t) for d, t in approved])
    return {"data": {"version": RANKING_VERSION, "questions_total": len(QUESTIONS),
                     "items": [r.as_dict() for r in ranked]},
            "request_id": request.state.request_id}


class DocumentApproval(BaseModel):
    """A decision on the exact version shown by GET /review/documents/{id}."""
    model_config = ConfigDict(extra="forbid")
    expected_review_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    scope: ReviewedScope | None = None


@router.get("/approved-documents")
def approved_documents(request: Request, principal: Reviewer, db: Database,
                       limit: int = Query(100, ge=1, le=200)):
    """Approved pages, in public use or withdrawn, newest approval first."""
    rows = db.scalars(select(Document).where(
        Document.source_id.is_not(None), Document.submission_id.is_(None), Document.reviewed_at.is_not(None))
        .order_by(Document.reviewed_at.desc(), Document.id).limit(limit)).all()
    return {"data": {"items": [{
        "id": str(doc.id), "title": doc.title, "url": doc.canonical_url, "version_number": doc.version_number,
        "approved_at": doc.reviewed_at.isoformat(), "in_use": doc.is_public, "review_digest": review_digest(doc),
    } for doc in rows]}, "request_id": request.state.request_id}


@router.get("/documents/{document_id}")
def document_detail(document_id: uuid.UUID, request: Request, principal: Reviewer, db: Database):
    doc = db.get(Document, document_id)
    if doc is None or doc.submission_id is not None or doc.source_id is None:
        raise HTTPException(404, "Document not found")
    series = []
    if doc.series_key:
        series = [{"id": str(v.id), "version_number": v.version_number, "content_hash": v.content_hash,
                   "reviewed": v.reviewed_at is not None}
                  for v in db.scalars(select(Document).where(Document.source_id == doc.source_id,
                                      Document.series_key == doc.series_key).order_by(Document.version_number))]
    staged = db.scalars(select(AuditEvent.event_payload_json).where(
        AuditEvent.entity_id == doc.id, AuditEvent.event_type == "document.version.staged")).all()
    source = db.get(Source, doc.source_id)
    # Advice that pre-fills the form; outside the representation, so never attested to.
    suggestion = suggest_scope(title=doc.title, publisher=doc.publisher, source_name=source.name if source else None)
    return {"data": {"representation": review_representation(doc), "review_digest": review_digest(doc),
                     "text_content": doc.text_content, "reviewed": doc.reviewed_at is not None,
                     "series_versions": series, "acquisition": staged[0] if staged else None,
                     "suggested_scope": suggestion.as_dict()},
            "request_id": request.state.request_id}


def _stamp(value: datetime | None) -> str | None:
    """A recorded time as ISO-8601 in UTC; databases that drop the zone store UTC."""
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


@router.post("/documents/{document_id}/approve")
def review_document(document_id: uuid.UUID, body: DocumentApproval, request: Request, principal: Reviewer,
                    db: Database, background: BackgroundTasks):
    try:
        admitted = approve_document(db, document_id, principal, request.state.request_id, body.scope,
                                    expected_review_digest=body.expected_review_digest)
        db.commit()
    except PermissionError as error:
        db.rollback()
        raise HTTPException(403, "Reviewer access required") from error
    except (ValueError, IntegrityError) as error:
        db.rollback()
        raise HTTPException(409, "Incompatible document review") from error
    background.add_task(index_approved_documents)
    # Stamped by the server when approved; the reviewer never types it.
    doc = db.get(Document, document_id)
    approved_at = _stamp(doc.reviewed_at) if doc is not None else None
    return {"data": {"approved": True, "already_approved": not admitted, "approved_at": approved_at},
            "request_id": request.state.request_id}


class DocumentRejection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_review_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason: str = Field(min_length=3, max_length=500)


@router.post("/documents/{document_id}/reject")
def reject_review_document(document_id: uuid.UUID, body: DocumentRejection, request: Request,
                           principal: Reviewer, db: Database):
    try:
        recorded = reject_document(db, document_id, principal, request.state.request_id, body.reason,
                                   expected_review_digest=body.expected_review_digest)
        db.commit()
    except PermissionError as error:
        db.rollback()
        raise HTTPException(403, "Reviewer access required") from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(409, "This document can no longer be rejected") from error
    # Stamped by the server when rejected (the first rejection, if it was already rejected).
    rejected_at = db.scalar(select(AuditEvent.created_at).where(
        AuditEvent.entity_id == document_id, AuditEvent.event_type == "document.rejected")
        .order_by(AuditEvent.created_at).limit(1))
    return {"data": {"rejected": True, "already_rejected": not recorded,
                     "rejected_at": _stamp(rejected_at)},
            "request_id": request.state.request_id}


@router.post("/documents/{document_id}/{action}")
def change_document_use(document_id: uuid.UUID, action: Literal["withdraw", "restore"], body: DocumentRejection,
                        request: Request, principal: Reviewer, db: Database):
    """Withdraw an approved page from public use, or restore it. Both need a reason."""
    try:
        changed = withdraw_document(db, document_id, principal, request.state.request_id, body.reason,
                                    expected_review_digest=body.expected_review_digest, restore=action == "restore")
        db.commit()
    except PermissionError as error:
        db.rollback()
        raise HTTPException(403, "Reviewer access required") from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(409, "This document cannot be changed. Reload the list and try again.") from error
    return {"data": {"in_use": action == "restore", "changed": changed}, "request_id": request.state.request_id}


@router.post("/document-corrections/{edge_id}/{action}")
def review_edge(edge_id: uuid.UUID, action: Literal["approve", "withdraw", "dismiss"], request: Request,
                principal: Reviewer, db: Database):
    try:
        decide_edge(db, edge_id, action, principal, request.state.request_id)
        db.commit()
    except PermissionError as error:
        db.rollback()
        raise HTTPException(403, "Reviewer access required") from error
    except (ValueError, IntegrityError) as error:
        db.rollback()
        raise HTTPException(409, "Correction decision conflicts with the evidence record") from error
    return {"data": {"action": action}, "request_id": request.state.request_id}
