"""Database predicates shared by retrieval, assessment and report publication."""
from sqlalchemy import and_, or_, select

from app.db.models import Document, DocumentSupersession as Edge


def known_version(instant):
    return and_(Document.reviewed_by.is_not(None), Document.reviewed_at <= instant, Document.retrieved_at <= instant,
                Document.created_at <= instant, or_(Document.published_at.is_(None), Document.published_at <= instant))


def correction_flags(known, valid):
    approved = and_(Edge.approved_at <= known, Edge.approved_by.is_not(None),
                    Edge.created_at <= known, Edge.effective_at.is_not(None), Edge.dismissed_at.is_(None))
    outgoing = Edge.older_document_id == Document.id
    incoming = Edge.newer_document_id == Document.id
    obsolete = select(Edge.id).where(outgoing, approved, Edge.effective_at <= valid,
        or_(Edge.withdrawn_at.is_(None), Edge.withdrawn_at > known, Edge.withdrawn_at >= Edge.effective_at)).exists()
    withdrawn = select(Edge.id).where(incoming, approved, Edge.withdrawn_at <= known, Edge.withdrawn_at <= valid).exists()
    future = select(Edge.id).where(incoming, approved, Edge.effective_at > valid).exists()
    # A pending incoming replacement is not independently established guidance.
    pending = and_(Document.replacement_only.is_(True), ~select(Edge.id).where(incoming, approved).exists())
    hold = select(Edge.id).where(or_(incoming, outgoing), Edge.legacy_hold.is_(True),
        or_(Edge.dismissed_at.is_(None), Edge.dismissed_at > known),
        or_(Edge.approved_at.is_(None), Edge.approved_at > known)).exists()
    return obsolete, withdrawn, future, or_(pending, hold)


def current_document(instant):
    obsolete, withdrawn, future, pending = correction_flags(instant, instant)
    return and_(known_version(instant), ~obsolete, ~withdrawn, ~future, ~pending,
                or_(Document.effective_from.is_(None), Document.effective_from <= instant),
                or_(Document.effective_until.is_(None), Document.effective_until > instant))
