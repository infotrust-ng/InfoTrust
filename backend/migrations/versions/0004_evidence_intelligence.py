"""Source independence, syndication provenance and QA retrieval observability."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_evidence_intelligence"
down_revision = "0003_temporal_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE sources
        ADD COLUMN publisher_owner varchar(255),
        ADD COLUMN ownership_type varchar(32),
        ADD COLUMN independence_group varchar(160),
        ADD COLUMN independence_notes text,
        ADD COLUMN independence_reviewed_at timestamptz,
        ADD COLUMN independence_reviewed_by uuid REFERENCES users(id),
        ADD CONSTRAINT ck_sources_independence_review_actor
            CHECK ((independence_reviewed_at IS NULL) = (independence_reviewed_by IS NULL))
    """)
    op.create_index("ix_sources_independence_group", "sources", ["independence_group"])
    op.create_index("ix_sources_independence_reviewed_by", "sources", ["independence_reviewed_by"])

    op.execute("""
        ALTER TABLE documents
        ADD COLUMN original_publisher varchar(255),
        ADD COLUMN original_url text,
        ADD COLUMN original_document_id uuid REFERENCES documents(id) ON DELETE SET NULL,
        ADD COLUMN is_syndicated boolean NOT NULL DEFAULT false
    """)
    op.create_index("ix_documents_original_document_id", "documents", ["original_document_id"])

    op.create_table(
        "retrieval_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("question_hash", sa.String(length=64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("retriever", sa.String(length=64), nullable=False, server_default=sa.text("'fts'")),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("selected_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("retrieval_ms", sa.Float(), nullable=True),
        sa.Column("selection_ms", sa.Float(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("diagnostics_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("config_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_retrieval_runs"),
    )
    op.create_index("ix_retrieval_runs_correlation_id", "retrieval_runs", ["correlation_id"])
    op.create_index("ix_retrieval_runs_question_id", "retrieval_runs", ["question_id"])
    op.create_index("ix_retrieval_runs_question_hash", "retrieval_runs", ["question_hash"])
    op.create_index("ix_retrieval_runs_created_at", "retrieval_runs", ["created_at"])

    op.create_table(
        "retrieval_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=True),
        sa.Column("eligible", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("selected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("scores_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("reasons_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["retrieval_runs.id"], ondelete="CASCADE", name="fk_retrieval_candidates_run_id_retrieval_runs"),
        sa.PrimaryKeyConstraint("id", name="pk_retrieval_candidates"),
        sa.UniqueConstraint("run_id", "rank", name="uq_retrieval_candidate_rank"),
    )
    op.create_index("ix_retrieval_candidates_run_id", "retrieval_candidates", ["run_id"])
    op.create_index("ix_retrieval_candidates_evidence_id", "retrieval_candidates", ["evidence_id"])
    op.create_index("ix_retrieval_candidates_created_at", "retrieval_candidates", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_retrieval_candidates_created_at", table_name="retrieval_candidates")
    op.drop_index("ix_retrieval_candidates_evidence_id", table_name="retrieval_candidates")
    op.drop_index("ix_retrieval_candidates_run_id", table_name="retrieval_candidates")
    op.drop_table("retrieval_candidates")

    op.drop_index("ix_retrieval_runs_created_at", table_name="retrieval_runs")
    op.drop_index("ix_retrieval_runs_question_hash", table_name="retrieval_runs")
    op.drop_index("ix_retrieval_runs_question_id", table_name="retrieval_runs")
    op.drop_index("ix_retrieval_runs_correlation_id", table_name="retrieval_runs")
    op.drop_table("retrieval_runs")

    op.drop_index("ix_documents_original_document_id", table_name="documents")
    op.execute("""
        ALTER TABLE documents
        DROP COLUMN is_syndicated,
        DROP COLUMN original_document_id,
        DROP COLUMN original_url,
        DROP COLUMN original_publisher
    """)

    op.drop_index("ix_sources_independence_reviewed_by", table_name="sources")
    op.drop_index("ix_sources_independence_group", table_name="sources")
    op.execute("""
        ALTER TABLE sources
        DROP CONSTRAINT ck_sources_independence_review_actor,
        DROP COLUMN independence_reviewed_by,
        DROP COLUMN independence_reviewed_at,
        DROP COLUMN independence_notes,
        DROP COLUMN independence_group,
        DROP COLUMN ownership_type,
        DROP COLUMN publisher_owner
    """)
