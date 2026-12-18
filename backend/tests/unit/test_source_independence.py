from __future__ import annotations

import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import Source, User
from app.schemas.sources import SourceCreate, SourcePatch
from app.services.source_registry import (
    STARTER_SOURCES,
    create_source,
    patch_source,
    seed_starter_sources,
)


def _db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[User.__table__, Source.__table__])
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_independence_metadata_is_curated_and_review_actor_is_recorded():
    db = _db()
    actor = User(id=uuid.uuid4(), external_subject="curator", role="admin")
    db.add(actor)
    db.commit()
    principal = Principal("curator", Role.ADMIN)
    source = create_source(
        db,
        SourceCreate(
            name="Registry", base_url="https://registry.example.org",
            publisher="Registry", source_type="official",
            allowed_domains=["registry.example.org"],
            publisher_owner="Example Electoral Commission",
            ownership_type="statutory_public", independence_group="example-ec",
            independence_notes="Ownership checked by editorial curator.",
        ),
        principal,
    )
    assert source.publisher_owner == "Example Electoral Commission"
    assert source.independence_group == "example-ec"
    assert source.independence_reviewed_at is not None
    assert source.independence_reviewed_by == actor.id

    patched = patch_source(db, source, SourcePatch(independence_group="changed-group"), principal)
    assert patched.independence_group == "changed-group"
    assert patched.independence_reviewed_at is not None
    assert db.scalar(select(Source).where(Source.id == source.id)).independence_reviewed_by == actor.id


def test_seed_metadata_has_explicit_official_groups_without_guessing_media_ownership():
    by_name = {item["name"]: item for item in STARTER_SOURCES}
    assert by_name["INEC"]["independence_group"] == "inec"
    assert by_name["INEC"]["ownership_type"] == "statutory_public"
    assert by_name["Federal Ministry of Justice"]["independence_group"] == "federal-ministry-of-justice"
    assert "independence_group" not in by_name["Premium Times"]
    assert "owner" not in by_name["Premium Times"]
