"""Portable storage type for passage embeddings.

Production PostgreSQL uses `pgvector`; SQLite-backed unit tests use JSON. The
same ORM model and migration can therefore be exercised without forcing a
pgvector extension into every local test.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.types import JSON, TypeDecorator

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
            return self.op("<=>")(other)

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
        return [float(item) for item in value]

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return [float(item) for item in value]
