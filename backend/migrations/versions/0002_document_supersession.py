"""Add explicit official-document supersession relationships.

Revision ID: 0002_document_supersession
Revises: 0001_initial

The initial migration creates tables from current metadata. The conditional
``IF NOT EXISTS`` statements make this migration safe for both a fresh
database (table already created by 0001) and an existing production database
that predates the table.
"""

from alembic import op

revision = "0002_document_supersession"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS document_supersessions (
            id UUID PRIMARY KEY,
            older_document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            newer_document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            effective_at TIMESTAMPTZ,
            reason TEXT,
            provenance VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_document_supersession_pair
                UNIQUE (older_document_id, newer_document_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_supersessions_older_document_id "
        "ON document_supersessions (older_document_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_supersessions_newer_document_id "
        "ON document_supersessions (newer_document_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS document_supersessions")
