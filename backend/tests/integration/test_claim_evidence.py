"""Live PostgreSQL path in CI; local run skips when services are absent."""

import hashlib
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Claim, ClaimCluster, Document, EvidenceItem, Source, Submission, User
from app.db.session import SessionLocal, engine
from app.services.claim_pipeline import ingest_submission
from app.services.evidence import search_and_record_evidence


def test_local_document_pipeline_is_idempotent():
    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(local_engine, tables=[
        User.__table__, Submission.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__,
    ])
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)
    with sessions() as db:
        user = User(external_subject="pipeline-local", role="public_user", status="active")
        db.add(user)
        db.flush()
        submission = Submission(
            user_id=user.id, submission_type="text", text_input="INEC announced a new polling date for the election.",
            status="processing", idempotency_key="pipeline-local-1", consent_version="mvp-v1",
        )
        db.add(submission)
        db.commit()
        created = ingest_submission(db, submission.id)
        assert len(created) == 1
        assert created[0].submission_id == submission.id
        assert ingest_submission(db, submission.id) == []
        assert db.scalar(select(ClaimCluster).where(ClaimCluster.cluster_key == created[0].claim_hash)).occurrence_count == 1
        assert db.scalar(select(Document).where(Document.submission_id == submission.id)).is_public is False
    local_engine.dispose()


def _require_database():
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT to_regclass('public.claims')")) is None:
                pytest.skip("PostgreSQL migrations have not run")
    except OperationalError:
        pytest.skip("PostgreSQL is unavailable locally")


def test_submission_claim_cluster_and_approved_evidence():
    _require_database()
    marker = uuid.uuid4().hex
    user_id = source_id = public_doc_id = None
    private_doc_ids = []
    submission_ids = []
    claim_ids = []
    key = None
    try:
        with SessionLocal() as db:
            user = User(external_subject=f"claim-test-{marker}", role="public_user", status="active")
            source = Source(
                name=f"Approved source {marker}", base_url=f"https://example.org/{marker}",
                publisher="Official test publisher", source_type="official", allowed_domains=["example.org"],
                crawl_method="http", rate_limit_per_minute=10, crawl_interval_seconds=3600,
                priority=0, is_enabled=True, approved_at=datetime.now(timezone.utc),
            )
            db.add_all([user, source])
            db.flush()
            user_id, source_id = user.id, source.id
            public_text = "INEC published the polling date for Saturday in an official notice."
            public_doc = Document(
                source_id=source.id, canonical_url=f"https://example.org/{marker}/notice",
                publisher=source.publisher, retrieved_at=datetime.now(timezone.utc),
                content_type="text/plain", text_content=public_text,
                content_hash=hashlib.sha256(public_text.encode()).hexdigest(),
                normalisation_version="source-v1", is_public=True,
            )
            db.add(public_doc)
            db.flush()
            public_doc_id = public_doc.id
            db.commit()

            for sequence in (1, 2):
                submission = Submission(
                    user_id=user.id, submission_type="text",
                    text_input="INEC changed the polling date to Sunday.",
                    status="processing", idempotency_key=f"{marker}-{sequence}", consent_version="mvp-v1",
                )
                db.add(submission)
                db.flush()
                submission_ids.append(submission.id)
                db.commit()
                created = ingest_submission(db, submission.id)
                assert len(created) == 1
                claim_ids.append(created[0].id)
                key = created[0].claim_hash
                private_doc_ids.append(created[0].document_id)
                assert created[0].submission_id == submission.id
                assert ingest_submission(db, submission.id) == []

            cluster = db.scalar(select(ClaimCluster).where(ClaimCluster.cluster_key == key))
            assert cluster is not None and cluster.occurrence_count == 2
            assert cluster.representative_claim_id == claim_ids[0]

            items = search_and_record_evidence(db, claim_ids[0])
            matching = [item for item in items if item.document_id == public_doc_id]
            assert len(matching) == 1
            assert matching[0].url.endswith("/notice")
            assert matching[0].publisher == "Official test publisher"
            assert matching[0].evidence_direction == "context"
            again = search_and_record_evidence(db, claim_ids[0])
            assert len([item for item in again if item.document_id == public_doc_id]) == 1
    finally:
        with SessionLocal() as db:
            if claim_ids:
                db.execute(delete(EvidenceItem).where(EvidenceItem.claim_id.in_(claim_ids)))
            if key:
                db.execute(delete(ClaimCluster).where(ClaimCluster.cluster_key == key))
            if claim_ids:
                db.execute(delete(Claim).where(Claim.id.in_(claim_ids)))
            document_ids = ([public_doc_id] if public_doc_id is not None else []) + private_doc_ids
            if document_ids:
                db.execute(delete(Document).where(Document.id.in_(document_ids)))
            if submission_ids:
                db.execute(delete(Submission).where(Submission.id.in_(submission_ids)))
            if source_id:
                db.execute(delete(Source).where(Source.id == source_id))
            if user_id:
                db.execute(delete(User).where(User.id == user_id))
            db.commit()
