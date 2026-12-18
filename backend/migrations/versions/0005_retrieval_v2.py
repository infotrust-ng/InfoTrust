"""Passage-level evidence and hosted-embedding storage for retrieval v2."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0005_retrieval_v2"
down_revision = "0004_evidence_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_available_extensions WHERE name = 'vector'
          ) THEN
            RAISE EXCEPTION
              'pgvector extension is not available; enable it before applying 0005_retrieval_v2';
          END IF;
        END $$
    """)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector SCHEMA public")
    op.create_table(
        "document_passages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column("section_title", sa.String(length=255), nullable=True),
        sa.Column("embedding", Vector(1024), nullable=True),
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
        sa.Column("embedding_version", sa.String(length=64), nullable=True),
        sa.Column("embedded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], ondelete="CASCADE",
            name="fk_document_passages_document_id_documents",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_passages"),
        sa.UniqueConstraint("document_id", "ordinal", name="uq_document_passage_ordinal"),
    )
    op.create_index("ix_document_passages_document_id", "document_passages", ["document_id"])
    op.create_index("ix_document_passages_text_hash", "document_passages", ["text_hash"])
    op.execute(
        "CREATE INDEX ix_document_passages_embedding_hnsw "
        "ON document_passages USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_document_passages_embedding_hnsw")
    op.drop_index("ix_document_passages_text_hash", table_name="document_passages")
    op.drop_index("ix_document_passages_document_id", table_name="document_passages")
    op.drop_table("document_passages")
