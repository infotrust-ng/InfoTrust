"""Exact claim cluster bookkeeping with a PostgreSQL conflict fence."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import ClaimCluster
from app.services.normalisation import claim_hash


def cluster_key(text: str) -> str:
    return claim_hash(text)


def record_cluster(db: Session, claim_id: uuid.UUID, normalised_claim: str) -> None:
    """Count each new claim once. The caller prevents same-document repeats."""
    key = cluster_key(normalised_claim)
    now = datetime.now(timezone.utc)
    if db.get_bind().dialect.name == "postgresql":
        statement = pg_insert(ClaimCluster).values(
            id=uuid.uuid4(), cluster_key=key, representative_claim_id=claim_id,
            status="candidate", first_seen_at=now, last_seen_at=now, occurrence_count=1,
        )
        db.execute(statement.on_conflict_do_update(
            index_elements=[ClaimCluster.cluster_key],
            set_={"last_seen_at": now, "occurrence_count": ClaimCluster.occurrence_count + 1},
        ))
        return
    existing = db.scalar(select(ClaimCluster).where(ClaimCluster.cluster_key == key))
    if existing is None:
        db.add(ClaimCluster(
            cluster_key=key, representative_claim_id=claim_id, status="candidate",
            first_seen_at=now, last_seen_at=now, occurrence_count=1,
        ))
    else:
        existing.last_seen_at = now
        existing.occurrence_count += 1


def cluster_occurrences(db: Session, normalised_claims: list[str]) -> dict[str, int]:
    """Occurrence counts keyed by cluster key (exact duplicate submissions)."""
    keys = {cluster_key(text) for text in normalised_claims if text}
    if not keys:
        return {}
    rows = db.execute(select(ClaimCluster.cluster_key, ClaimCluster.occurrence_count)
                      .where(ClaimCluster.cluster_key.in_(keys))).all()
    return {key: count for key, count in rows}
