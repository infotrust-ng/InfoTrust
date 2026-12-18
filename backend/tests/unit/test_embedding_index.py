from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.base import Base
from app.db.models import Document, DocumentPassage, Source, User
from app.services.embedding_index import embed_document_passages


class _Provider:
    model = "BAAI/bge-m3"
    version = "bge-m3-v1"
    dimensions = 4

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        self.texts = list(texts)
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]


def _db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, Source.__table__, Document.__table__, DocumentPassage.__table__],
    )
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_embedding_is_idempotent_and_versioned():
    db = _db()
    user = User(id=uuid.uuid4(), external_subject="embed-test")
    source = Source(
        id=uuid.uuid4(), name="INEC", base_url="https://inecnigeria.org",
        publisher="INEC", source_type="official", allowed_domains=["inecnigeria.org"],
        crawl_method="http", is_enabled=True, approved_at=None,
    )
    now = datetime.now(timezone.utc)
    document = Document(
        id=uuid.uuid4(), source_id=source.id, canonical_url="https://inecnigeria.org/y",
        title="Calendar", publisher="INEC", retrieved_at=now, content_hash="b" * 64,
        normalisation_version="v1", is_public=True, reviewed_at=now, reviewed_by=user.id,
        text_content="First sentence. Second sentence.",
    )
    db.add_all([user, source, document])
    db.flush()

    provider = _Provider()
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x")
    first = embed_document_passages(db, document, settings, provider=provider)
    second = embed_document_passages(db, document, settings, provider=provider)
    db.commit()

    assert first > 0
    assert second == 0
    rows = db.scalars(select(DocumentPassage).where(DocumentPassage.document_id == document.id)).all()
    assert rows
    assert all(row.embedding_model == "BAAI/bge-m3" for row in rows)
    assert all(row.embedding_version == "bge-m3-v1" for row in rows)
    assert provider.calls == 1
    # Each chunk is embedded with the document it came from.
    assert all(t.startswith("title: Calendar - INEC | text: ") for t in provider.texts)
    assert all("title:" not in row.text for row in rows)


def test_startup_indexes_missed_approvals_only_in_hybrid_mode(monkeypatch):
    import threading

    from fastapi.testclient import TestClient

    from app import main
    from app.services import embedding_index

    called = threading.Event()
    limits = []
    monkeypatch.setattr(main, "index_approved_documents", lambda limit: (limits.append(limit), called.set()))
    with TestClient(main.create_app()):
        assert called.wait(5)
    assert limits == [500]

    # Word-search mode never opens the database or calls the embedding service.
    monkeypatch.setattr(embedding_index, "embed_missing_documents", lambda *a, **k: limits.append("ran"))
    embedding_index.index_approved_documents()
    assert limits == [500]
