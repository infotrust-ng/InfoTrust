"""Governed version registration and human decisions, in the caller's transaction."""
import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.security import Principal, Role
from app.db.models import AuditEvent, Document, DocumentSupersession, Source
from app.services.pdf_text import PDF_MEDIA_TYPE, PdfRejected, extract_pdf_text, lists_people, pdf_title
from app.services.report_publication import PublicationError, _audit, _reviewer

# Extraction metadata identity for crawler-acquired versions. Bump on any change to
# the bytes -> text_content derivation so reviewers can see which extractor ran.
ACQUISITION_EXTRACTOR = "acquisition-text-v2"
PDF_ACQUISITION_EXTRACTOR = "acquisition-pdf-v1"
SUPPORTED_MEDIA_TYPES = frozenset({"text/plain", "text/html", PDF_MEDIA_TYPE})


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_id: uuid.UUID
    replacement_only: bool = False
    series_key: str = Field(min_length=1, max_length=160)
    version_number: int = Field(gt=0)
    canonical_url: HttpUrl
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    published_at: AwareDatetime | None = None
    retrieved_at: AwareDatetime
    effective_from: AwareDatetime | None = None
    effective_until: AwareDatetime | None = None
    jurisdiction: str = Field(min_length=1, max_length=120)
    election_type: str = Field(min_length=1, max_length=120)
    fact_key: str | None = Field(default=None, min_length=1, max_length=160)
    fact_value: str | None = Field(default=None, min_length=1, max_length=255)
    content_type: Literal["text/plain", "text/html"] = "text/plain"
    review_status: Literal["pending"] = "pending"

    @model_validator(mode="after")
    def valid(self):
        if self.effective_from and self.effective_until and self.effective_until <= self.effective_from:
            raise ValueError("invalid applicability interval")
        if bool(self.fact_key) != bool(self.fact_value):
            raise ValueError("claim key and value must be supplied together")
        return self


def _insert_private_version(db: Session, source: Source, text: str, *, title: str | None,
                            normalisation_version: str, **identity) -> Document:
    """The one constructor for registered versions: private, unreviewed, pending review."""
    document = Document(**identity, text_content=text, title=title,
                        publisher=source.publisher, normalisation_version=normalisation_version, is_public=False,
                        reviewed_at=None, reviewed_by=None)
    db.add(document)
    db.flush()
    return document


def register_version(db: Session, version: VersionInput, raw: bytes, title: str) -> Document:
    source = db.scalar(select(Source).where(Source.id == version.source_id).with_for_update())
    if not source or not source.approved_at or not source.is_enabled:
        raise ValueError("inactive source")
    if version.canonical_url.host not in (source.allowed_domains or []):
        raise ValueError("source provenance mismatch")
    if version.retrieved_at > datetime.now(timezone.utc) or hashlib.sha256(raw).hexdigest() != version.content_hash:
        raise ValueError("invalid acquisition metadata")
    metadata = version.model_dump(exclude={"review_status"})
    metadata["canonical_url"] = str(version.canonical_url)
    existing = db.scalar(select(Document).where(Document.source_id == source.id,
                         Document.series_key == version.series_key, Document.version_number == version.version_number))
    if existing:
        def comparable(value):
            return _utc(value) if isinstance(value, datetime) else value
        if any(comparable(getattr(existing, key)) != value for key, value in metadata.items()
               if key != "retrieved_at"):
            raise ValueError("version identity collision")
        return existing
    from app.services.source_registry import _plain_text
    text = _plain_text(raw, metadata["content_type"])
    return _insert_private_version(db, source, text, title=title, normalisation_version="verified-ingestion-v1",
                                   **metadata)


class AcquisitionRejected(ValueError):
    """Policy rejection of an acquired representation. Nothing is staged."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class StagedVersion:
    document: Document
    created: bool


def _host(value: str | None) -> str:
    try:
        return (value or "").strip().lower().rstrip(".").encode("idna").decode("ascii")
    except UnicodeError:
        return ""


def media_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def acquisition_series_key(canonical_url: str) -> str:
    """Stable, source-scoped series identity for a crawled URL with no native identifier."""
    return "url-sha256:" + hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()


def _html_title(raw: bytes, media: str) -> str | None:
    if media != "text/html":
        return None
    from scrapy.selector import Selector
    title = Selector(text=raw.decode("utf-8", errors="replace")).css("head > title::text, title::text").get()
    title = " ".join((title or "").split())
    return title[:500] or None


def register_acquisition(db: Session, *, source_id: uuid.UUID, canonical_url: str, raw: bytes,
                         content_type: str | None, retrieved_at: datetime, fetch_id: uuid.UUID,
                         requested_url: str, http_status: int) -> StagedVersion:
    """Stage crawler bytes as a private pending version in the caller's transaction.

    The Source row lock serialises version allocation; uq_document_series_version is
    the final arbiter for writers that do not share the lock. Identical bytes in the
    same series replay the existing version. Source approval never admits a version;
    jurisdiction and election type stay unset until an authorised reviewer attests them.
    """
    source = db.scalar(select(Source).where(Source.id == source_id).with_for_update()
                       .execution_options(populate_existing=True))
    if not source or not source.approved_at or not source.is_enabled:
        raise AcquisitionRejected("SOURCE_INACTIVE", "inactive source")
    parts = urlsplit(canonical_url or "")
    allowed = {_host(d) for d in source.allowed_domains or []} - {""}
    if parts.scheme not in ("http", "https") or not _host(parts.hostname) or _host(parts.hostname) not in allowed:
        raise AcquisitionRejected("PROVENANCE_MISMATCH", "source provenance mismatch")
    media = media_type(content_type)
    if media not in SUPPORTED_MEDIA_TYPES:
        raise AcquisitionRejected("UNSUPPORTED_MEDIA", "unsupported acquisition media type")
    if retrieved_at.tzinfo is None or retrieved_at > datetime.now(timezone.utc):
        raise AcquisitionRejected("INVALID_METADATA", "invalid acquisition metadata")
    if media == PDF_MEDIA_TYPE:
        try:
            text = extract_pdf_text(raw)
        except PdfRejected as exc:
            raise AcquisitionRejected(exc.code, str(exc)) from exc
        if lists_people(text):
            raise AcquisitionRejected("PERSONAL_DATA", "document lists personal details of individuals")
        title, extractor = pdf_title(canonical_url, text), PDF_ACQUISITION_EXTRACTOR
    else:
        from app.services.source_registry import _plain_text
        text, title, extractor = _plain_text(raw, media), _html_title(raw, media), ACQUISITION_EXTRACTOR
    if not text:
        raise AcquisitionRejected("EMPTY_EXTRACTION", "extraction produced no text")
    digest = hashlib.sha256(raw).hexdigest()
    series_key = acquisition_series_key(canonical_url)
    in_series = (Document.source_id == source.id, Document.series_key == series_key)
    predecessor = db.scalar(select(Document).where(*in_series).order_by(Document.version_number.desc()).limit(1))
    # Replay only the current state. A return to earlier bytes is a new observable
    # change and gets a new pending version so reviewers see it.
    # A better text extractor is also a change: reviewers see the new text as a new version.
    if (predecessor is not None and predecessor.content_hash == digest
            and predecessor.normalisation_version == extractor):
        return StagedVersion(predecessor, False)
    if predecessor is not None and _utc(predecessor.retrieved_at) > retrieved_at:
        raise AcquisitionRejected("STALE_ACQUISITION", "acquisition is older than the latest registered version")
    version_number = (predecessor.version_number if predecessor else 0) + 1
    document = _insert_private_version(
        db, source, text, title=title, normalisation_version=extractor,
        source_id=source.id, series_key=series_key, version_number=version_number,
        canonical_url=canonical_url, content_hash=digest, retrieved_at=retrieved_at, content_type=media)
    # The staged-version event is the durable review task and the provenance record.
    db.add(AuditEvent(actor_type="system", actor_id=None, event_type="document.version.staged",
                      entity_type="document", entity_id=document.id, correlation_id=str(fetch_id),
                      event_payload_json={
                          "review_status": "pending", "source_fetch_id": str(fetch_id),
                          "requested_url": requested_url, "final_url": canonical_url, "http_status": http_status,
                          "content_type": content_type, "media_type": media, "raw_sha256": digest,
                          "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                          "extractor": extractor, "series_key": series_key,
                          "version_number": version_number,
                          "predecessor_document_id": str(predecessor.id) if predecessor else None,
                          "predecessor_version": predecessor.version_number if predecessor else None,
                      }))
    db.flush()
    return StagedVersion(document, True)


def _actor(db, principal):
    if principal.role not in (Role.REVIEWER, Role.ADMIN):
        raise PermissionError("reviewer required")
    try:
        actor = _reviewer(db, principal)
    except PublicationError as error:
        raise PermissionError("reviewer account is inactive") from error
    if actor.role not in (Role.REVIEWER.value, Role.ADMIN.value):
        raise PermissionError("reviewer role mismatch")
    return actor


class ReviewedScope(BaseModel):
    """Reviewer-supplied scope for legacy versions lacking a version identity."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    series_key: str = Field(min_length=1, max_length=160)
    version_number: int = Field(gt=0)
    jurisdiction: str = Field(min_length=1, max_length=120)
    election_type: str = Field(min_length=1, max_length=120)
    effective_from: AwareDatetime | None = None
    effective_until: AwareDatetime | None = None
    replacement_only: bool = False


def _iso(value):
    return _utc(value).isoformat() if value is not None else None


def review_representation(doc: Document) -> dict:
    """Everything a reviewer attests to when approving this version."""
    return {
        "document_id": str(doc.id), "source_id": str(doc.source_id) if doc.source_id else None,
        "series_key": doc.series_key, "version_number": doc.version_number,
        "canonical_url": doc.canonical_url, "content_type": doc.content_type, "title": doc.title,
        "publisher": doc.publisher, "content_hash": doc.content_hash,
        "text_sha256": hashlib.sha256((doc.text_content or "").encode("utf-8")).hexdigest(),
        "normalisation_version": doc.normalisation_version, "replacement_only": bool(doc.replacement_only),
        "jurisdiction": doc.jurisdiction, "election_type": doc.election_type,
        "fact_key": doc.fact_key, "fact_value": doc.fact_value,
        "published_at": _iso(doc.published_at), "retrieved_at": _iso(doc.retrieved_at),
        "effective_from": _iso(doc.effective_from), "effective_until": _iso(doc.effective_until),
    }


def review_digest(doc: Document) -> str:
    canonical = json.dumps(review_representation(doc), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _scope_matches(doc: Document, scope: ReviewedScope) -> bool:
    def same(current, value):
        if isinstance(value, datetime) and current is not None:
            return _utc(current) == value
        return current == value
    return all(same(getattr(doc, key), value) for key, value in scope.model_dump().items())


def approve_document(db: Session, doc_id: uuid.UUID, principal: Principal, request_id: str,
                     scope: ReviewedScope | None = None, *, expected_review_digest: str):
    """Admit one exact version. The digest binds the decision to what the reviewer inspected."""
    actor = _actor(db, principal)
    doc = db.scalar(select(Document).where(Document.id == doc_id).with_for_update()
                    .execution_options(populate_existing=True))
    if doc is None or not doc.source_id or not doc.canonical_url or doc.submission_id:
        raise ValueError("ineligible document")
    digest = review_digest(doc)
    if not isinstance(expected_review_digest, str):
        raise ValueError("review digest required")
    if doc.reviewed_at is not None:
        # Retried decision: idempotent only for the exact version this or an earlier
        # approval inspected, and only with the identical attested scope.
        recorded = db.scalars(select(AuditEvent.event_payload_json).where(
            AuditEvent.entity_id == doc.id, AuditEvent.event_type == "document.approved")).all()
        known = [digest] + [p.get("review_digest") for p in recorded if isinstance(p, dict) and p.get("review_digest")]
        if not any(hmac.compare_digest(d, expected_review_digest) for d in known):
            raise ValueError("review digest does not match the current version")
        if scope and not _scope_matches(doc, scope):
            raise ValueError("version identity already assigned")
        return False
    if not hmac.compare_digest(digest, expected_review_digest):
        raise ValueError("review digest does not match the current version")
    source = db.get(Source, doc.source_id)
    if not source or not source.is_enabled or source.approved_at is None:
        raise ValueError("inactive source")
    if scope:
        staged = doc.series_key is not None and doc.jurisdiction is None and doc.election_type is None
        if doc.series_key and not (staged and scope.series_key == doc.series_key
                                   and scope.version_number == doc.version_number):
            raise ValueError("version identity already assigned")
        if scope.effective_from and scope.effective_until and scope.effective_until <= scope.effective_from:
            raise ValueError("invalid applicability interval")
        for key,value in scope.model_dump().items():
            setattr(doc, key, value)
    if doc.reviewed_at is None:
        if not all((doc.series_key, doc.version_number, doc.jurisdiction, doc.election_type)):
            raise ValueError("reviewed scope required before admission")
        doc.reviewed_at, doc.reviewed_by, doc.is_public = datetime.now(timezone.utc), actor.id, True
        _audit(db, actor, "document.approved", "document", doc.id,
               {"review_digest": digest, "content_hash": doc.content_hash, "series_key": doc.series_key,
                "version_number": doc.version_number, "scope_attested": scope is not None,
                "scope": scope.model_dump(mode="json") if scope else None}, request_id)
    db.flush()
    return True


def reject_document(db: Session, doc_id: uuid.UUID, principal: Principal, request_id: str,
                    reason: str, *, expected_review_digest: str) -> bool:
    """Drop one pending version from the review queue. It stays private and on record."""
    actor = _actor(db, principal)
    doc = db.scalar(select(Document).where(Document.id == doc_id).with_for_update()
                    .execution_options(populate_existing=True))
    if doc is None or not doc.source_id or doc.submission_id or doc.reviewed_at is not None:
        raise ValueError("only a pending document can be rejected")
    if not hmac.compare_digest(review_digest(doc), expected_review_digest):
        raise ValueError("review digest does not match the current version")
    if db.scalar(select(AuditEvent.id).where(AuditEvent.entity_id == doc.id,
                                             AuditEvent.event_type == "document.rejected").limit(1)):
        return False
    _audit(db, actor, "document.rejected", "document", doc.id,
           {"review_digest": expected_review_digest, "content_hash": doc.content_hash,
            "series_key": doc.series_key, "version_number": doc.version_number, "reason": reason}, request_id)
    db.flush()
    return True


def withdraw_document(db: Session, doc_id: uuid.UUID, principal: Principal, request_id: str,
                      reason: str, *, expected_review_digest: str, restore: bool = False) -> bool:
    """Take an approved version out of public use, or put a withdrawn one back.

    The approval, the text and every decision stay on record. Nothing is deleted.
    """
    actor = _actor(db, principal)
    doc = db.scalar(select(Document).where(Document.id == doc_id).with_for_update()
                    .execution_options(populate_existing=True))
    if doc is None or not doc.source_id or doc.submission_id or doc.reviewed_at is None:
        raise ValueError("only an approved document can be withdrawn or restored")
    if not hmac.compare_digest(review_digest(doc), expected_review_digest):
        raise ValueError("review digest does not match the current version")
    if doc.is_public is restore:
        return False
    if restore:
        source = db.get(Source, doc.source_id)
        if not source or not source.is_enabled or source.approved_at is None:
            raise ValueError("inactive source")
    doc.is_public = restore
    _audit(db, actor, "document.restored" if restore else "document.withdrawn", "document", doc.id,
           {"review_digest": expected_review_digest, "content_hash": doc.content_hash,
            "series_key": doc.series_key, "version_number": doc.version_number, "reason": reason}, request_id)
    db.flush()
    return True


def _pair(db, older, newer):
    old = db.get(Document, older)
    if old is None or not old.source_id or older == newer:
        raise ValueError("invalid correction endpoints")
    source = db.scalar(select(Source).where(Source.id == old.source_id).with_for_update())
    new = db.get(Document, newer)
    if not source or not source.is_enabled or not source.approved_at or not new:
        raise ValueError("inactive correction source")
    for field in ("source_id", "series_key", "jurisdiction", "election_type"):
        if not getattr(old, field) or getattr(old, field) != getattr(new, field):
            raise ValueError("correction scope mismatch")
    if old.fact_key != new.fact_key or not old.version_number or not new.version_number or new.version_number <= old.version_number:
        raise ValueError("invalid version ordering or fact scope")
    return old, new


def propose(db, older, newer, effective_at, provenance, reason):
    old, new = _pair(db, older, newer)
    if not reason.strip() or not provenance.strip() or len(provenance) > 64:
        raise ValueError("explicit correction provenance required")
    if effective_at is None or effective_at.tzinfo is None:
        raise ValueError("explicit correction instant required")
    if new.effective_from and _utc(new.effective_from) != effective_at:
        raise ValueError("replacement effective date mismatch")
    if old.effective_from and effective_at < _utc(old.effective_from):
        raise ValueError("invalid temporal ordering")
    if db.scalar(select(DocumentSupersession.id).where(DocumentSupersession.older_document_id == older,
                                                       DocumentSupersession.newer_document_id == newer)):
        raise ValueError("duplicate correction")
    edge = DocumentSupersession(older_document_id=older, newer_document_id=newer, effective_at=effective_at,
                                reason=reason, provenance=provenance)
    db.add(edge)
    db.flush()
    return edge


def _utc(t):
    # Normalise aware values too: PostgreSQL returns timestamptz in the session
    # TimeZone, and the review digest must not depend on connection settings.
    return t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)


def decide_edge(db, edge_id, action, principal, request_id):
    actor = _actor(db, principal)
    edge = db.get(DocumentSupersession, edge_id)
    if not edge:
        raise ValueError("unknown correction")
    if action == "dismiss":
        edge = db.scalar(select(DocumentSupersession).where(DocumentSupersession.id == edge_id)
                         .with_for_update().execution_options(populate_existing=True))
        if edge.approved_at:
            raise ValueError("approved correction requires withdrawal")
        if not edge.dismissed_at:
            edge.dismissed_at = datetime.now(timezone.utc)
            _audit(db, actor, "document.correction.dismiss", "document_supersession", edge.id, {}, request_id)
            db.flush()
        return
    old, new = _pair(db, edge.older_document_id, edge.newer_document_id)
    db.refresh(edge, with_for_update=True)
    now = datetime.now(timezone.utc)
    if action == "approve":
        if edge.dismissed_at or edge.withdrawn_at or not edge.effective_at or not edge.provenance or not edge.reason:
            raise ValueError("ineligible correction")
        if edge.approved_at:
            return
        if not all(d.reviewed_by and d.reviewed_at and d.is_public for d in (old, new)):
            raise ValueError("both versions require review")
        active = select(DocumentSupersession).where(
            DocumentSupersession.approved_at.is_not(None), DocumentSupersession.withdrawn_at.is_(None),
            or_(DocumentSupersession.older_document_id.in_([old.id, new.id]),
                DocumentSupersession.newer_document_id.in_([old.id, new.id])))
        for other in db.scalars(active):
            if other.older_document_id == old.id or other.newer_document_id == new.id:
                raise ValueError("competing correction")
            if ((other.newer_document_id == old.id and other.effective_at > edge.effective_at) or
                (other.older_document_id == new.id and other.effective_at < edge.effective_at)):
                raise ValueError("nonmonotonic correction chain")
        edge.approved_by, edge.approved_at = actor.id, now
    elif action == "withdraw" and edge.approved_at:
        if edge.withdrawn_at:
            return
        dependent = select(DocumentSupersession.id).where(
            DocumentSupersession.older_document_id == new.id,
            DocumentSupersession.approved_at.is_not(None), DocumentSupersession.withdrawn_at.is_(None))
        if db.scalar(dependent):
            raise ValueError("resolve dependent replacement before withdrawal")
        edge.withdrawn_at = now
    else:
        raise ValueError("invalid transition")
    _audit(db, actor, "document.correction." + action, "document_supersession", edge.id,
           {"older": str(old.id), "newer": str(new.id)}, request_id)
    db.flush()


def record_conflict(db, decisions):
    """One open review identity for a set of immutable records. Store no user text."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    from app.db.models import AuditEvent

    ids = sorted(d.evidence_id for d in decisions if "contradictory_evidence" in d.reasons)
    if len(ids) < 2:
        return
    ticket = uuid.uuid5(uuid.NAMESPACE_URL, "infotrust:conflict:" + ",".join(ids))
    dialect = db.get_bind().dialect.name
    insert = {"postgresql": pg_insert, "sqlite": sqlite_insert}[dialect]
    db.execute(insert(AuditEvent).values(id=ticket, entity_id=ticket, entity_type="evidence_conflict",
               actor_type="system", event_type="evidence.conflict.opened",
               event_payload_json={"reason": "contradictory_evidence", "evidence_ids": ids})
               .on_conflict_do_nothing(index_elements=["id"]))
