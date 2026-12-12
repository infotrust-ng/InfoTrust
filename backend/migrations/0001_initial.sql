-- PostgreSQL DDL emitted at e3e2768, in original table order.
CREATE TABLE outbox_events (
    event_type VARCHAR(128) NOT NULL,
    aggregate_type VARCHAR(64) NOT NULL,
    aggregate_id UUID NOT NULL,
    payload_json JSONB NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE,
    attempt_count INTEGER NOT NULL,
    last_error TEXT,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_outbox_events PRIMARY KEY (id)
);

CREATE INDEX ix_outbox_events_published_at ON outbox_events (published_at);

CREATE INDEX ix_outbox_events_event_type ON outbox_events (event_type);

CREATE TABLE users (
    external_subject VARCHAR(255) NOT NULL,
    display_name VARCHAR(255),
    role VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL,
    last_seen_at TIMESTAMP WITH TIME ZONE,
    id UUID NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_users PRIMARY KEY (id),
    CONSTRAINT uq_users_external_subject UNIQUE (external_subject)
);

CREATE INDEX ix_users_status ON users (status);

CREATE INDEX ix_users_role ON users (role);

CREATE TABLE audit_events (
    actor_type VARCHAR(32) NOT NULL,
    actor_id UUID,
    event_type VARCHAR(128) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id UUID NOT NULL,
    correlation_id VARCHAR(128),
    event_payload_json JSONB NOT NULL,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_audit_events PRIMARY KEY (id),
    CONSTRAINT fk_audit_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_audit_events_actor_id ON audit_events (actor_id);

CREATE INDEX ix_audit_events_event_type ON audit_events (event_type);

CREATE TABLE notification_subscriptions (
    user_id UUID NOT NULL,
    topic VARCHAR(255) NOT NULL,
    location_scope VARCHAR(255),
    channel VARCHAR(32) NOT NULL,
    is_enabled BOOLEAN NOT NULL,
    id UUID NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_notification_subscriptions PRIMARY KEY (id),
    CONSTRAINT fk_notification_subscriptions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_notification_subscriptions_user_id ON notification_subscriptions (user_id);

CREATE TABLE sources (
    name VARCHAR(255) NOT NULL,
    base_url TEXT NOT NULL,
    publisher VARCHAR(255) NOT NULL,
    source_type VARCHAR(32) NOT NULL,
    jurisdiction VARCHAR(255),
    allowed_domains JSONB NOT NULL,
    allowed_paths JSONB,
    crawl_method VARCHAR(32) NOT NULL,
    robots_policy_checked_at TIMESTAMP WITH TIME ZONE,
    terms_reviewed_at TIMESTAMP WITH TIME ZONE,
    rate_limit_per_minute INTEGER NOT NULL,
    crawl_interval_seconds INTEGER NOT NULL,
    priority INTEGER NOT NULL,
    is_enabled BOOLEAN NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMP WITH TIME ZONE,
    last_crawled_at TIMESTAMP WITH TIME ZONE,
    last_success_at TIMESTAMP WITH TIME ZONE,
    last_error_code VARCHAR(64),
    id UUID NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_sources PRIMARY KEY (id),
    CONSTRAINT fk_sources_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_sources_is_enabled ON sources (is_enabled);

CREATE INDEX ix_sources_approved_by ON sources (approved_by);

CREATE TABLE submissions (
    user_id UUID NOT NULL,
    submission_type VARCHAR(32) NOT NULL,
    original_url TEXT,
    object_key TEXT,
    text_input TEXT,
    status VARCHAR(32) NOT NULL,
    idempotency_key VARCHAR(255) NOT NULL,
    consent_version VARCHAR(32) NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    id UUID NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_submissions PRIMARY KEY (id),
    CONSTRAINT uq_submissions_user_id UNIQUE (user_id, idempotency_key),
    CONSTRAINT fk_submissions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_submissions_user_id ON submissions (user_id);

CREATE INDEX ix_submissions_status ON submissions (status);

CREATE TABLE documents (
    source_id UUID,
    submission_id UUID,
    canonical_url TEXT,
    title TEXT,
    publisher VARCHAR(255),
    published_at TIMESTAMP WITH TIME ZONE,
    retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL,
    language VARCHAR(32),
    content_type VARCHAR(255),
    text_content TEXT,
    object_key TEXT,
    content_hash VARCHAR(64) NOT NULL,
    normalisation_version VARCHAR(32) NOT NULL,
    is_public BOOLEAN NOT NULL,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_documents PRIMARY KEY (id),
    CONSTRAINT fk_documents_source_id_sources FOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE RESTRICT,
    CONSTRAINT fk_documents_submission_id_submissions FOREIGN KEY(submission_id) REFERENCES submissions (id) ON DELETE RESTRICT
);

CREATE INDEX ix_documents_retrieved_at ON documents (retrieved_at);

CREATE INDEX ix_documents_submission_id ON documents (submission_id);

CREATE INDEX ix_documents_content_hash ON documents (content_hash);

CREATE INDEX ix_documents_source_id ON documents (source_id);

CREATE INDEX ix_documents_is_public ON documents (is_public);

CREATE INDEX ix_documents_public_published ON documents (is_public, published_at);

CREATE TABLE source_fetches (
    source_id UUID NOT NULL,
    requested_url TEXT NOT NULL,
    final_url TEXT,
    http_status INTEGER,
    content_type VARCHAR(255),
    etag TEXT,
    last_modified_header TEXT,
    content_hash VARCHAR(64),
    fetched_at TIMESTAMP WITH TIME ZONE NOT NULL,
    duration_ms INTEGER,
    result_status VARCHAR(32) NOT NULL,
    error_code VARCHAR(64),
    error_message TEXT,
    id UUID NOT NULL,
    CONSTRAINT pk_source_fetches PRIMARY KEY (id),
    CONSTRAINT fk_source_fetches_source_id_sources FOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE RESTRICT
);

CREATE INDEX ix_source_fetches_fetched_at ON source_fetches (fetched_at);

CREATE INDEX ix_source_fetches_source_id ON source_fetches (source_id);

CREATE TABLE claims (
    document_id UUID NOT NULL,
    submission_id UUID,
    claim_text TEXT NOT NULL,
    claim_language VARCHAR(32),
    normalised_claim TEXT NOT NULL,
    claim_hash VARCHAR(64) NOT NULL,
    topic VARCHAR(255),
    location_scope VARCHAR(255),
    time_sensitivity VARCHAR(32),
    impact_level VARCHAR(32),
    extraction_method VARCHAR(64) NOT NULL,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_claims PRIMARY KEY (id),
    CONSTRAINT fk_claims_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE RESTRICT,
    CONSTRAINT fk_claims_submission_id_submissions FOREIGN KEY(submission_id) REFERENCES submissions (id) ON DELETE RESTRICT
);

CREATE INDEX ix_claims_claim_hash ON claims (claim_hash);

CREATE INDEX ix_claims_submission_id ON claims (submission_id);

CREATE INDEX ix_claims_document_id ON claims (document_id);

CREATE TABLE assessments (
    claim_id UUID NOT NULL,
    version INTEGER NOT NULL,
    label VARCHAR(32) NOT NULL,
    confidence FLOAT,
    summary TEXT NOT NULL,
    reasoning_summary TEXT,
    uncertainty TEXT,
    evidence_coverage TEXT,
    model_provider VARCHAR(64) NOT NULL,
    model_name VARCHAR(128) NOT NULL,
    model_version VARCHAR(128),
    prompt_version VARCHAR(64) NOT NULL,
    jev_version VARCHAR(64),
    status VARCHAR(32) NOT NULL,
    reviewer_id UUID,
    reviewed_at TIMESTAMP WITH TIME ZONE,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_assessments PRIMARY KEY (id),
    CONSTRAINT uq_assessments_claim_id UNIQUE (claim_id, version),
    CONSTRAINT fk_assessments_claim_id_claims FOREIGN KEY(claim_id) REFERENCES claims (id) ON DELETE RESTRICT,
    CONSTRAINT fk_assessments_reviewer_id_users FOREIGN KEY(reviewer_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_assessments_reviewer_id ON assessments (reviewer_id);

CREATE INDEX ix_assessments_claim_id ON assessments (claim_id);

CREATE INDEX ix_assessments_status ON assessments (status);

CREATE TABLE claim_clusters (
    cluster_key VARCHAR(64) NOT NULL,
    representative_claim_id UUID NOT NULL,
    status VARCHAR(32) NOT NULL,
    first_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
    occurrence_count INTEGER NOT NULL,
    id UUID NOT NULL,
    CONSTRAINT pk_claim_clusters PRIMARY KEY (id),
    CONSTRAINT uq_claim_clusters_cluster_key UNIQUE (cluster_key),
    CONSTRAINT fk_claim_clusters_representative_claim_id_claims FOREIGN KEY(representative_claim_id) REFERENCES claims (id) ON DELETE RESTRICT
);

CREATE INDEX ix_claim_clusters_representative_claim_id ON claim_clusters (representative_claim_id);

CREATE TABLE evidence_items (
    claim_id UUID NOT NULL,
    document_id UUID,
    url TEXT NOT NULL,
    publisher VARCHAR(255) NOT NULL,
    source_type VARCHAR(32) NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE,
    retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL,
    relevant_excerpt TEXT NOT NULL,
    evidence_direction VARCHAR(32) NOT NULL,
    relevance_score FLOAT,
    content_hash VARCHAR(64) NOT NULL,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_evidence_items PRIMARY KEY (id),
    CONSTRAINT fk_evidence_items_claim_id_claims FOREIGN KEY(claim_id) REFERENCES claims (id) ON DELETE RESTRICT,
    CONSTRAINT fk_evidence_items_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE RESTRICT
);

CREATE INDEX ix_evidence_items_document_id ON evidence_items (document_id);

CREATE INDEX ix_evidence_items_claim_id ON evidence_items (claim_id);

CREATE TABLE reports (
    claim_id UUID NOT NULL,
    current_assessment_id UUID,
    visibility VARCHAR(32) NOT NULL,
    publication_status VARCHAR(32) NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE,
    id UUID NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_reports PRIMARY KEY (id),
    CONSTRAINT fk_reports_claim_id_claims FOREIGN KEY(claim_id) REFERENCES claims (id) ON DELETE RESTRICT,
    CONSTRAINT fk_reports_current_assessment_id_assessments FOREIGN KEY(current_assessment_id) REFERENCES assessments (id) ON DELETE RESTRICT
);

CREATE INDEX ix_reports_claim_id ON reports (claim_id);

CREATE INDEX ix_reports_visibility ON reports (visibility);

CREATE INDEX ix_reports_publication_status ON reports (publication_status);

CREATE INDEX ix_reports_published_at ON reports (published_at);

CREATE INDEX ix_reports_feed ON reports (publication_status, updated_at, id);

CREATE INDEX ix_reports_current_assessment_id ON reports (current_assessment_id);

CREATE TABLE notification_deliveries (
    user_id UUID NOT NULL,
    report_id UUID NOT NULL,
    channel VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL,
    provider_message_id VARCHAR(255),
    attempt_count INTEGER NOT NULL,
    last_error_code VARCHAR(64),
    sent_at TIMESTAMP WITH TIME ZONE,
    id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_notification_deliveries PRIMARY KEY (id),
    CONSTRAINT fk_notification_deliveries_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_notification_deliveries_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE RESTRICT
);

CREATE INDEX ix_notification_deliveries_status ON notification_deliveries (status);

CREATE INDEX ix_notification_deliveries_report_id ON notification_deliveries (report_id);

CREATE INDEX ix_notification_deliveries_user_id ON notification_deliveries (user_id);

CREATE TABLE report_versions (
    report_id UUID NOT NULL,
    version_number INTEGER NOT NULL,
    assessment_id UUID NOT NULL,
    public_payload_json JSONB NOT NULL,
    canonical_hash VARCHAR(64) NOT NULL,
    change_reason TEXT,
    published_by UUID NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE NOT NULL,
    id UUID NOT NULL,
    CONSTRAINT pk_report_versions PRIMARY KEY (id),
    CONSTRAINT uq_report_versions_report_id UNIQUE (report_id, version_number),
    CONSTRAINT fk_report_versions_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE RESTRICT,
    CONSTRAINT fk_report_versions_assessment_id_assessments FOREIGN KEY(assessment_id) REFERENCES assessments (id) ON DELETE RESTRICT,
    CONSTRAINT fk_report_versions_published_by_users FOREIGN KEY(published_by) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX ix_report_versions_published_at ON report_versions (published_at);

CREATE INDEX ix_report_versions_assessment_id ON report_versions (assessment_id);

CREATE INDEX ix_report_versions_report_id ON report_versions (report_id);

CREATE INDEX ix_report_versions_published_by ON report_versions (published_by);
