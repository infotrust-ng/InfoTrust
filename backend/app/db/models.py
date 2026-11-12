"""Persistent entities. Migrations are the source of deployed schema changes."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, UUIDPrimaryKey, UpdatedAt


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


Index("ix_documents_public_published", Document.is_public, Document.published_at)
Index("ix_reports_feed", Report.publication_status, Report.updated_at, Report.id)
