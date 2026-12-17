"""Portable storage type for passage embeddings.

Production PostgreSQL uses `pgvector`; SQLite-backed unit tests use JSON. The
same ORM model and migration can therefore be exercised without forcing a
pgvector extension into every local test.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.types import Float, JSON, TypeDecorator

try:  # pgvector is a production dependency; the fallback keeps unit tooling usable.
    from pgvector.sqlalchemy import Vector
except ImportError:  # pragma: no cover - exercised only in minimal environments
    Vector = None  # type: ignore[assignment]


class EmbeddingVector(TypeDecorator):
    """Stores a fixed-size float vector as pgvector on PostgreSQL, JSON elsewhere."""

    impl = JSON
    cache_ok = True

    class Comparator(TypeDecorator.Comparator):
        def cosine_distance(self, other: Any):
            # The distance is a scalar; leaving the default return type would
            # ask SQLAlchemy to run the vector result processor on a float.
            return self.op("<=>", return_type=Float)(other)

    comparator_factory = Comparator

    def __init__(self, dimensions: int = 1024):
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql" and Vector is not None:
            return dialect.type_descriptor(Vector(self.dimensions))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        values = [float(item) for item in value]
        if dialect.name == "postgresql":
            # pgvector's psycopg adapter expects the textual vector form. The
            # TypeDecorator's JSON fallback would otherwise hand psycopg a list.
            return "[" + ",".join(format(item, ".17g") for item in values) + "]"
        return values

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip("[]").split(",") if value.strip("[]") else []
        return [float(item) for item in value]
