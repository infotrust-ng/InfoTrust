"""Notification, integrity outbox and private-retention integration tests."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import current_principal, get_db
from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import (
    Assessment,
    Claim,
    Document,
    NotificationDelivery,
    NotificationSubscription,
    OutboxEvent,
    Report,
    ReportVersion,
    Submission,
    User,
)
from app.integrations.blockchain import DeterministicBlockchainAdapter
from app.main import app
from app.schemas.notifications import NotificationPreferenceInput
from app.services.integrity import canonical_hash
from app.services.integrity import build_manifest
from app.services.notification import process_notification_event, update_preferences
from app.services.storage import InMemoryObjectStorage, ObjectNotFound
from app.workers.maintenance_tasks import purge_expired_private_content
from app.workers.notification_tasks import process_anchor_event, sweep_anchor_batches

try:
    from integrity import verify_proof_package
except ImportError:
    from blockchain.integrity import verify_proof_package


@compiles(JSONB, "sqlite")
def _sqlite_jsonb(_type, _compiler, **_kwargs):
    return "JSON"


@pytest.fixture
def database():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield sessions
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _published_report(db):
    reviewer = User(external_subject="reviewer", role="reviewer", status="active")
    document = Document(
        retrieved_at=datetime.now(timezone.utc),
        content_hash="a" * 64,
        normalisation_version="v1",
        is_public=True,
    )
    db.add_all([reviewer, document])
    db.flush()
    claim = Claim(
        document_id=document.id,
        claim_text="Polling centres open tomorrow",
        normalised_claim="polling centres open tomorrow",
        claim_hash="b" * 64,
        topic="polling",
        location_scope="Lagos",
        extraction_method="test",
    )
    db.add(claim)
    db.flush()
    assessment = Assessment(
        claim_id=claim.id,
        version=1,
        label="SUPPORTED",
        summary="Official material supports the claim.",
        model_provider="test",
        model_name="test",
        prompt_version="v1",
        status="approved",
    )
    db.add(assessment)
    db.flush()
    report = Report(
        claim_id=claim.id,
        current_assessment_id=assessment.id,
        visibility="public",
        publication_status="published",
        published_at=datetime.now(timezone.utc),
    )
    db.add(report)
    db.flush()
    payload = {"report_id": str(report.id), "version": 1, "integrity": {"status": "pending"}}
    version = ReportVersion(
        report_id=report.id,
        version_number=1,
        assessment_id=assessment.id,
        public_payload_json=payload,
        canonical_hash=canonical_hash(payload),
        published_by=reviewer.id,
        published_at=datetime.now(timezone.utc),
    )
    db.add(version)
    db.flush()
    return report, version


def test_preferences_history_deduplication_and_rate_limit(database):
    principal = Principal(subject="subscriber", role=Role.PUBLIC_USER)
    with database() as db:
        preferences = update_preferences(db, principal, [
            NotificationPreferenceInput(topic="polling", location_scope="Lagos")
        ])
        assert preferences[0]["channel"] == "in_app"
        report, first_version = _published_report(db)
        first_event = OutboxEvent(
            event_type="notification.requested",
            aggregate_type="report_version",
            aggregate_id=first_version.id,
            payload_json={"private_submission": "must-not-be-used"},
        )
        db.add(first_event)
        db.commit()
        first_event_id = first_event.id
        report_id = report.id

    moment = datetime.now(timezone.utc)
    with database() as db:
        assert process_notification_event(db, first_event_id, now=moment)["deliveries"] == 1
    with database() as db:
        assert process_notification_event(db, first_event_id, now=moment)["status"] == "already_processed"
        assert len(db.scalars(select(NotificationDelivery)).all()) == 1
        report = db.get(Report, report_id)
        assessment = db.get(Assessment, report.current_assessment_id)
        payload = {"report_id": str(report.id), "version": 2, "integrity": {"status": "pending"}}
        second = ReportVersion(
            report_id=report.id,
            version_number=2,
            assessment_id=assessment.id,
            public_payload_json=payload,
            canonical_hash=canonical_hash(payload),
            published_by=assessment.reviewer_id or db.scalar(select(User).where(User.external_subject == "reviewer")).id,
            published_at=moment + timedelta(seconds=1),
        )
        db.add(second)
        db.flush()
        second_event = OutboxEvent(
            event_type="notification.requested",
            aggregate_type="report_version",
            aggregate_id=second.id,
            payload_json={},
        )
        db.add(second_event)
        db.commit()
        second_event_id = second_event.id
    with database() as db:
        process_notification_event(db, second_event_id, now=moment + timedelta(seconds=1))
        statuses = db.scalars(select(NotificationDelivery.status).order_by(NotificationDelivery.created_at)).all()
        assert statuses == ["sent", "rate_limited"]

    current = {"value": principal}

    def get_test_db():
        with database() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[current_principal] = lambda: current["value"]
    try:
        with TestClient(app) as client:
            own = client.get("/api/v1/notifications")
            assert own.status_code == 200
            assert len(own.json()["data"]) == 2
            current["value"] = Principal(subject="different-user", role=Role.PUBLIC_USER)
            assert client.get("/api/v1/notifications").json()["data"] == []
            updated = client.put("/api/v1/preferences/notifications", json={
                "topic": "security", "enabled": True,
            })
            assert updated.status_code == 200, updated.text
    finally:
        app.dependency_overrides.clear()


def test_anchor_confirmation_uses_allowlisted_public_fields(database):
    class CapturingAdapter(DeterministicBlockchainAdapter):
        payload = None

        def anchor(self, request):
            self.payload = request.payload()
            return super().anchor(request)

    with database() as db:
        _, version = _published_report(db)
        event = OutboxEvent(
            event_type="integrity.anchor_requested",
            aggregate_type="report_version",
            aggregate_id=version.id,
            payload_json={"email": "private@example.test", "raw_submission": "secret"},
        )
        db.add(event)
        db.commit()
        event_id = event.id

    adapter = CapturingAdapter()
    with database() as db:
        result = process_anchor_event(db, event_id, adapter)
        assert result["status"] == "confirmed"
        assert set(adapter.payload) == {"report_id", "report_version_id", "version", "canonical_hash"}
        confirmation = db.scalar(select(OutboxEvent).where(
            OutboxEvent.event_type == "integrity.anchor_confirmed"
        ))
        assert confirmation is not None
        assert "email" not in confirmation.payload_json
        assert "raw_submission" not in confirmation.payload_json
        original = db.get(OutboxEvent, event_id)
        assert original.published_at is not None


def test_batch_sweep_waits_submits_and_confirms_proofs(database):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with database() as db:
        report, first = _published_report(db)
        assessment = db.get(Assessment, first.assessment_id)
        second = ReportVersion(
            report_id=report.id, version_number=2, assessment_id=assessment.id,
            public_payload_json={}, canonical_hash="0" * 64,
            published_by=first.published_by, published_at=now,
        )
        db.add(second)
        db.flush()
        for version in (first, second):
            stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            payload = {
                "report_id": str(report.id), "version": version.version_number,
                "claim": f"Polling centres open on day {version.version_number}",
                "label": "SUPPORTED", "summary": "Official schedule",
                "evidence": [], "published_at": stamp, "reviewed_at": stamp,
                "last_checked_at": stamp, "integrity": {"status": "pending"},
            }
            version.public_payload_json = payload
            version.canonical_hash = canonical_hash(build_manifest(payload))
        # Insert in reverse order. The batch must still use version order.
        for version in (second, first):
            db.add(OutboxEvent(
                event_type="integrity.anchor_requested", aggregate_type="report_version",
                aggregate_id=version.id, created_at=now,
                payload_json={"report_id": str(report.id), "report_version": version.version_number,
                              "report_hash": "0x" + version.canonical_hash},
            ))
        db.add(OutboxEvent(
            event_type="integrity.anchor_requested", aggregate_type="report_version",
            aggregate_id=first.id, created_at=now,
            payload_json={"report_id": str(report.id), "report_version": 1,
                          "report_hash": "0x" + first.canonical_hash},
        ))
        db.commit()
        ids = (first.id, second.id)

    class Adapter:
        chain_id = 421614
        contract_address = "0x244353C23f4922D174E6D95995021dc103ff7F5a"
        submitted = []

        def submit(self, batch_id, root, count):
            self.submitted.append((batch_id, root, count))
            return SimpleNamespace(status="SUBMITTED", transaction_hash="0x" + "1" * 64)

        def check(self, transaction_hash):
            return SimpleNamespace(status="CONFIRMED", transaction_hash=transaction_hash,
                                   block_number=123, block_hash="0x" + "2" * 64)

    adapter = Adapter()
    with database() as db:
        assert sweep_anchor_batches(db, adapter, now=now, max_leaves=3)["submitted_batches"] == 0
    with database() as db:
        result = sweep_anchor_batches(db, adapter, now=now + timedelta(seconds=301), max_leaves=3)
        assert result == {"submitted_batches": 1, "confirmed_reports": 0}
        assert adapter.submitted[0][2] == 2
        assert all(db.get(ReportVersion, identifier).public_payload_json["integrity"]["status"] == "SUBMITTED"
                   for identifier in ids)
    with database() as db:
        result = sweep_anchor_batches(db, adapter, now=now + timedelta(seconds=302), max_leaves=3)
        assert result == {"submitted_batches": 0, "confirmed_reports": 2}
        events = db.scalars(select(OutboxEvent).where(
            OutboxEvent.event_type == "integrity.anchor_requested")).all()
        assert all(event.published_at is not None for event in events)
        assert len(db.scalars(select(OutboxEvent).where(
            OutboxEvent.event_type == "integrity.anchor_confirmed")).all()) == 2
        for identifier in ids:
            version = db.get(ReportVersion, identifier)
            integrity = version.public_payload_json["integrity"]
            assert integrity["status"] == "CONFIRMED"
            package = integrity["proof_package"]
            manifest = build_manifest(version.public_payload_json)
            # Package metadata is only meaningful with trusted on-chain evidence.
            assert verify_proof_package(manifest, package, offline=True).value == "INVALID_ANCHOR_METADATA"
            offline_package = {
                key: value for key, value in package.items()
                if key not in {"chain_id", "contract_address", "transaction_hash",
                               "block_number", "block_hash", "confirmations",
                               "confirmation_status", "confirmed_at"}
            }
            assert verify_proof_package(manifest, offline_package, offline=True).value == "OFFLINE_CONSISTENT"
        assert sweep_anchor_batches(db, adapter, now=now + timedelta(seconds=303))["confirmed_reports"] == 0


def test_retention_redacts_expired_private_content(database):
    storage = InMemoryObjectStorage()
    storage.put_object("submissions/old.png", b"private", "image/png")
    with database() as db:
        user = User(external_subject="retention-owner", role="public_user", status="active")
        db.add(user)
        db.flush()
        submission = Submission(
            user_id=user.id,
            submission_type="image",
            object_key="submissions/old.png",
            text_input="private text",
            status="completed",
            idempotency_key="old",
            consent_version="mvp-v1",
            created_at=datetime.now(timezone.utc) - timedelta(days=31),
        )
        db.add(submission)
        db.flush()
        db.add(Document(
            submission_id=submission.id,
            retrieved_at=datetime.now(timezone.utc) - timedelta(days=31),
            text_content="extracted private text",
            object_key="submissions/old.png",
            content_hash="d" * 64,
            normalisation_version="v1",
            is_public=False,
        ))
        db.commit()
        submission_id = submission.id

    with database() as db:
        result = purge_expired_private_content(
            db, storage, datetime.now(timezone.utc) - timedelta(days=30)
        )
        assert result == {"submissions_redacted": 1, "documents_redacted": 1, "objects_deleted": 1}
        scrubbed = db.get(Submission, submission_id)
        assert scrubbed.object_key is scrubbed.text_input is scrubbed.original_url is None
        document = db.scalar(select(Document).where(Document.submission_id == submission_id))
        assert document.object_key is document.text_content is None
    with pytest.raises(ObjectNotFound):
        storage.get_object("submissions/old.png")
