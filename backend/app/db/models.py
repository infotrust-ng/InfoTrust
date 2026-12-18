"""Persistent entities. Migrations are the source of deployed schema changes."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, false, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, UUIDPrimaryKey, UpdatedAt
from app.db.types import EmbeddingVector


def fk(table: str, *, nullable: bool = False, ondelete: str = "RESTRICT"):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=True)


class User(UUIDPrimaryKey, UpdatedAt, Base):
    __tablename__ = "users"
    external_subject: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="public_user", index=True)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Source(UUIDPrimaryKey, UpdatedAt, Base):
    __tablename__ = "sources"
    name: Mapped[str] = mapped_column(String(255))
    base_url: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(String(255))
    source_type: Mapped[str] = mapped_column(String(32))
    jurisdiction: Mapped[str | None] = mapped_column(String(255))
    allowed_domains: Mapped[list[str]] = mapped_column(JSONB, default=list)
    allowed_paths: Mapped[list[str] | None] = mapped_column(JSONB)
    crawl_method: Mapped[str] = mapped_column(String(32))
    robots_policy_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terms_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, default=10)
    crawl_interval_seconds: Mapped[int] = mapped_column(Integer, default=3600)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    approved_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_crawled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    # Editorial/ownership metadata. These fields are curated and audited; they are
    # not inferred from page content. `independence_group` identifies sources
    # under the same control; sources without one are not counted as independent
    # corroboration.
    publisher_owner: Mapped[str | None] = mapped_column(String(255))
    ownership_type: Mapped[str | None] = mapped_column(String(32))
    independence_group: Mapped[str | None] = mapped_column(String(160), index=True)
    independence_notes: Mapped[str | None] = mapped_column(Text)
    independence_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    independence_reviewed_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)


class SourceFetch(UUIDPrimaryKey, Base):
    __tablename__ = "source_fetches"
    source_id: Mapped[uuid.UUID] = fk("sources")
    requested_url: Mapped[str] = mapped_column(Text)
    final_url: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(255))
    etag: Mapped[str | None] = mapped_column(Text)
    last_modified_header: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    result_status: Mapped[str] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)


class Submission(UUIDPrimaryKey, UpdatedAt, Base):
    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key"),)
    user_id: Mapped[uuid.UUID] = fk("users")
    submission_type: Mapped[str] = mapped_column(String(32))
    original_url: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str | None] = mapped_column(Text)
    text_input: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(255))
    consent_version: Mapped[str] = mapped_column(String(32))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Document(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("source_id", "series_key", "version_number", name="uq_document_series_version"),
        CheckConstraint("(reviewed_at IS NULL) = (reviewed_by IS NULL)", name="review_actor"),
        CheckConstraint("version_number IS NULL OR version_number > 0", name="positive_version"),
        CheckConstraint("effective_until IS NULL OR effective_from IS NULL OR effective_until > effective_from", name="valid_period"),
    )
    replacement_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    series_key: Mapped[str | None] = mapped_column(String(160))
    version_number: Mapped[int | None] = mapped_column(Integer)
    jurisdiction: Mapped[str | None] = mapped_column(String(120))
    election_type: Mapped[str | None] = mapped_column(String(120))
    fact_key: Mapped[str | None] = mapped_column(String(160))
    fact_value: Mapped[str | None] = mapped_column(String(255))
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    source_id: Mapped[uuid.UUID | None] = fk("sources", nullable=True)
    submission_id: Mapped[uuid.UUID | None] = fk("submissions", nullable=True)
    canonical_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(255))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    language: Mapped[str | None] = mapped_column(String(32))
    content_type: Mapped[str | None] = mapped_column(String(255))
    text_content: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    normalisation_version: Mapped[str] = mapped_column(String(32))
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # Syndication provenance. A republished article keeps its own Document row
    # for the source that fetched it, but points at the original work so
    # independence-aware selection does not count copies as corroboration.
    original_publisher: Mapped[str | None] = mapped_column(String(255))
    original_url: Mapped[str | None] = mapped_column(Text)
    original_document_id: Mapped[uuid.UUID | None] = fk("documents", nullable=True, ondelete="SET NULL")
    is_syndicated: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class DocumentPassage(UUIDPrimaryKey, CreatedAt, Base):
    """An immutable, offset-addressed chunk of one Document version.

    Passages are derived data: deleting/recreating the derived row must never
    mutate the source text. The embedding columns belong to a specific model
    version so a change of embedding model can be backfilled safely.
    """

    __tablename__ = "document_passages"
    __table_args__ = (
        UniqueConstraint("document_id", "ordinal", name="uq_document_passage_ordinal"),
    )
    document_id: Mapped[uuid.UUID] = fk("documents", ondelete="CASCADE")
    ordinal: Mapped[int] = mapped_column(Integer)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    text_hash: Mapped[str] = mapped_column(String(64), index=True)
    language: Mapped[str | None] = mapped_column(String(16))
    section_title: Mapped[str | None] = mapped_column(String(255))
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(1024), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    embedding_version: Mapped[str | None] = mapped_column(String(64))
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentSupersession(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "document_supersessions"
    __table_args__ = (
        UniqueConstraint("older_document_id", "newer_document_id"),
        CheckConstraint("older_document_id <> newer_document_id", name="distinct_versions"),
        CheckConstraint("withdrawn_at IS NULL OR (approved_at IS NOT NULL AND withdrawn_at >= approved_at)", name="withdrawal_order"),
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    legacy_hold: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    older_document_id: Mapped[uuid.UUID] = fk("documents", ondelete="CASCADE")
    newer_document_id: Mapped[uuid.UUID] = fk("documents", ondelete="CASCADE")
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    provenance: Mapped[str] = mapped_column(String(64))


class Claim(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "claims"
    document_id: Mapped[uuid.UUID] = fk("documents")
    submission_id: Mapped[uuid.UUID | None] = fk("submissions", nullable=True)
    claim_text: Mapped[str] = mapped_column(Text)
    claim_language: Mapped[str | None] = mapped_column(String(32))
    normalised_claim: Mapped[str] = mapped_column(Text)
    claim_hash: Mapped[str] = mapped_column(String(64), index=True)
    topic: Mapped[str | None] = mapped_column(String(255))
    location_scope: Mapped[str | None] = mapped_column(String(255))
    time_sensitivity: Mapped[str | None] = mapped_column(String(32))
    impact_level: Mapped[str | None] = mapped_column(String(32))
    extraction_method: Mapped[str] = mapped_column(String(64))


class ClaimCluster(UUIDPrimaryKey, Base):
    __tablename__ = "claim_clusters"
    cluster_key: Mapped[str] = mapped_column(String(64), unique=True)
    representative_claim_id: Mapped[uuid.UUID] = fk("claims")
    status: Mapped[str] = mapped_column(String(32))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1)


class EvidenceItem(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "evidence_items"
    claim_id: Mapped[uuid.UUID] = fk("claims")
    document_id: Mapped[uuid.UUID | None] = fk("documents", nullable=True)
    url: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(String(255))
    source_type: Mapped[str] = mapped_column(String(32))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    relevant_excerpt: Mapped[str] = mapped_column(Text)
    evidence_direction: Mapped[str] = mapped_column(String(32))
    relevance_score: Mapped[float | None] = mapped_column(Float)
    content_hash: Mapped[str] = mapped_column(String(64))


class Assessment(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "assessments"
    __table_args__ = (UniqueConstraint("claim_id", "version"),)
    claim_id: Mapped[uuid.UUID] = fk("claims")
    version: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float | None] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text)
    reasoning_summary: Mapped[str | None] = mapped_column(Text)
    uncertainty: Mapped[str | None] = mapped_column(Text)
    evidence_coverage: Mapped[str | None] = mapped_column(Text)
    model_provider: Mapped[str] = mapped_column(String(64))
    model_name: Mapped[str] = mapped_column(String(128))
    model_version: Mapped[str | None] = mapped_column(String(128))
    prompt_version: Mapped[str] = mapped_column(String(64))
    jev_version: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), index=True)
    reviewer_id: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(UUIDPrimaryKey, UpdatedAt, Base):
    __tablename__ = "reports"
    claim_id: Mapped[uuid.UUID] = fk("claims")
    current_assessment_id: Mapped[uuid.UUID | None] = fk("assessments", nullable=True)
    visibility: Mapped[str] = mapped_column(String(32), index=True)
    publication_status: Mapped[str] = mapped_column(String(32), index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class ReportVersion(UUIDPrimaryKey, Base):
    __tablename__ = "report_versions"
    __table_args__ = (UniqueConstraint("report_id", "version_number"),)
    report_id: Mapped[uuid.UUID] = fk("reports")
    version_number: Mapped[int] = mapped_column(Integer)
    assessment_id: Mapped[uuid.UUID] = fk("assessments")
    public_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    canonical_hash: Mapped[str] = mapped_column(String(64))
    change_reason: Mapped[str | None] = mapped_column(Text)
    published_by: Mapped[uuid.UUID] = fk("users")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AuditEvent(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "audit_events"
    actor_type: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    event_type: Mapped[str] = mapped_column(String(128), index=True)
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    correlation_id: Mapped[str | None] = mapped_column(String(128))
    event_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)


class NotificationSubscription(UUIDPrimaryKey, UpdatedAt, Base):
    __tablename__ = "notification_subscriptions"
    user_id: Mapped[uuid.UUID] = fk("users")
    topic: Mapped[str] = mapped_column(String(255))
    location_scope: Mapped[str | None] = mapped_column(String(255))
    channel: Mapped[str] = mapped_column(String(32))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class NotificationDelivery(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "notification_deliveries"
    user_id: Mapped[uuid.UUID] = fk("users")
    report_id: Mapped[uuid.UUID] = fk("reports")
    channel: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), index=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OutboxEvent(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "outbox_events"
    event_type: Mapped[str] = mapped_column(String(128), index=True)
    aggregate_type: Mapped[str] = mapped_column(String(64))
    aggregate_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)


class RetrievalRun(UUIDPrimaryKey, CreatedAt, Base):
    """One QA retrieval attempt, persisted for observability and replay.

    Raw question text is opt-in (`QA_TRACE_STORE_TEXT`); the hash is always
    present. Diagnostics contain IDs, scores and gate decisions, never excerpts.
    """

    __tablename__ = "retrieval_runs"
    correlation_id: Mapped[str | None] = mapped_column(String(128), index=True)
    question_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    question_hash: Mapped[str] = mapped_column(String(64), index=True)
    question_text: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(16))
    outcome: Mapped[str | None] = mapped_column(String(32))
    retriever: Mapped[str] = mapped_column(String(64), default="fts")
    candidate_count: Mapped[int] = mapped_column(Integer, default=0)
    selected_count: Mapped[int] = mapped_column(Integer, default=0)
    retrieval_ms: Mapped[float | None] = mapped_column(Float)
    selection_ms: Mapped[float | None] = mapped_column(Float)
    error_code: Mapped[str | None] = mapped_column(String(64))
    diagnostics_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    config_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class RetrievalCandidate(UUIDPrimaryKey, CreatedAt, Base):
    """A candidate considered by one retrieval run, with its gate decision."""

    __tablename__ = "retrieval_candidates"
    __table_args__ = (UniqueConstraint("run_id", "rank", name="uq_retrieval_candidate_rank"),)
    run_id: Mapped[uuid.UUID] = fk("retrieval_runs", ondelete="CASCADE")
    evidence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    rank: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str | None] = mapped_column(String(32))
    eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[float | None] = mapped_column(Float)
    scores_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    reasons_json: Mapped[list[str] | None] = mapped_column(JSONB)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


Index("ix_document_claim_scope", Document.jurisdiction, Document.election_type, Document.fact_key)
_active_edge = DocumentSupersession.approved_at.is_not(None) & DocumentSupersession.withdrawn_at.is_(None)
for _endpoint in ("older", "newer"):
    Index(f"uq_live_edge_{_endpoint}", getattr(DocumentSupersession, f"{_endpoint}_document_id"),
          unique=True, sqlite_where=_active_edge, postgresql_where=_active_edge)
Index("ix_documents_public_published", Document.is_public, Document.published_at)
Index("ix_reports_feed", Report.publication_status, Report.updated_at, Report.id)
