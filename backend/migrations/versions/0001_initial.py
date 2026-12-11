"""Initial schema, frozen from the original revision's PostgreSQL output.

Already-stamped databases do not replay this revision. See phase3-audit/MIGRATION.md.
"""
import re
from pathlib import Path

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None
DDL = Path(__file__).resolve().parents[1] / "0001_initial.sql"


def upgrade() -> None:
    for statement in DDL.read_text().split(";"):
        if statement.strip():
            op.execute(statement.strip())


def downgrade() -> None:
    for name in reversed(re.findall(r"^CREATE TABLE (\w+) \(", DDL.read_text(), re.M)):
        op.drop_table(name)
