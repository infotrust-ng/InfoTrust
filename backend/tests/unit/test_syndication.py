from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Document, Source, User
from app.services.syndication import link_syndicated_documents


def test_syndicated_copy_points_at_original_document():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[User.__table__, Source.__table__, Document.__table__])
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    now = datetime.now(timezone.utc)
    user = User(id=uuid.uuid4(), external_subject="syndication-test")
    first = Source(
        id=uuid.uuid4(), name="Origin", base_url="https://origin.example",
        publisher="Origin", source_type="official", allowed_domains=["origin.example"],
        crawl_method="http", is_enabled=True, approved_at=now,
    )
    second = Source(
        id=uuid.uuid4(), name="Copy", base_url="https://copy.example",
        publisher="Copy", source_type="media", allowed_domains=["copy.example"],
        crawl_method="http", is_enabled=True, approved_at=now,
    )
    original = Document(
        id=uuid.uuid4(), source_id=first.id, title="Original", publisher="Origin",
        canonical_url="https://origin.example/a", retrieved_at=now - timedelta(hours=1), content_hash="x" * 64,
        normalisation_version="v1", is_public=True, reviewed_at=now, reviewed_by=user.id,
        text_content="same text",
    )
    copy = Document(
        id=uuid.uuid4(), source_id=second.id, title="Copy", publisher="Copy",
        canonical_url="https://copy.example/a", retrieved_at=now,
        content_hash="x" * 64, normalisation_version="v1", is_public=True,
        reviewed_at=now, reviewed_by=user.id, text_content="same text",
    )
    db.add_all([user, first, second, original, copy])
    db.commit()
    result = link_syndicated_documents(db)
    db.commit()
    db.refresh(copy)
    assert result["syndicated_documents"] == 1
    assert copy.is_syndicated is True
    assert copy.original_document_id == original.id
    assert copy.original_publisher == "Origin"
