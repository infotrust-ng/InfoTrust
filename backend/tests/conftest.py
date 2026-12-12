import os

os.environ.setdefault("ENABLE_DEV_AUTH", "true")
os.environ.setdefault("JWT_DEV_SECRET", "test-only-secret-do-not-use-in-production")
os.environ["APP_ENV"] = "test"  # forced: see backend/conftest.py

from sqlalchemy.dialects.postgresql import JSONB  # noqa: E402
from sqlalchemy.ext.compiler import compiles  # noqa: E402


@compiles(JSONB, "sqlite")
def _compile_jsonb_as_text(_type, _compiler, **_kwargs):  # noqa: ANN001, ANN002, ANN003
    """Centralised SQLite rendering for JSONB columns.

    Any test may build an in-memory SQLite schema that includes the JSONB
    columns on ``Source``/``ReportVersion``/``AuditEvent``/``OutboxEvent``
    without relying on another test module's global ``@compiles`` registration.
    SQLite stores the value as TEXT; test code reads/writes JSON via SQLAlchemy
    as before. This registration must stay in conftest so test order is never
    required for correctness.
    """
    return "TEXT"
