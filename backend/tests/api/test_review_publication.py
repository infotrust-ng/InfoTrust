"""Reviewer publication flow, public visibility and transactional evidence."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import current_principal, get_db
from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import Assessment, AuditEvent, Claim, Document, EvidenceItem, OutboxEvent, Report, ReportVersion, Source, User
from app.main import app
from app.services.integrity import canonical_hash
from app.services.report_publication import publish


@compiles(JSONB, "sqlite")
def _sqlite_jsonb(_type, _compiler, **_kwargs):
    return "JSON"


TABLES = [User.__table__, Source.__table__, Document.__table__, Claim.__table__,
          EvidenceItem.__table__, Assessment.__table__, Report.__table__,
          ReportVersion.__table__, AuditEvent.__table__, OutboxEvent.__table__]


@pytest.fixture
def api():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=TABLES)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    principal = {"value": Principal(subject="reviewer-1", role=Role.REVIEWER)}

    def database():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[current_principal] = lambda: principal["value"]
    with sessions() as db:
        source = Source(name="Public source", base_url="https://example.org", publisher="Publisher",
                        source_type="official", allowed_domains=["example.org"], crawl_method="html",
                        is_enabled=True, approved_at=datetime.now(timezone.utc))
        db.add(source)
        db.flush()
        document = Document(source_id=source.id, canonical_url="https://example.org/fact",
                            retrieved_at=datetime.now(timezone.utc), content_hash="a" * 64,
                            normalisation_version="v1", is_public=True)
        db.add(document)
        db.flush()
        claim = Claim(document_id=document.id, claim_text="Polling starts tomorrow",
                      normalised_claim="polling starts tomorrow", claim_hash="b" * 64,
                      extraction_method="test")
        db.add(claim)
        db.flush()
        evidence = EvidenceItem(claim_id=claim.id, document_id=document.id,
                                url="https://example.org/fact", publisher="Publisher",
                                source_type="official", retrieved_at=datetime.now(timezone.utc),
                                relevant_excerpt="Official schedule", evidence_direction="supports",
                                content_hash="a" * 64)
        assessment = Assessment(claim_id=claim.id, version=1, label="SUPPORTED",
                                summary="The published schedule supports this claim.",
                                model_provider="test", model_name="test", prompt_version="v1",
                                status="awaiting_review")
        db.add_all([evidence, assessment])
        db.commit()
        ids = {"claim": str(claim.id), "assessment": str(assessment.id)}
    try:
        with TestClient(app) as client:
            yield client, sessions, principal, ids
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine, tables=list(reversed(TABLES)))
        engine.dispose()


def test_approval_publication_versions_and_feed(api):
    client, sessions, principal, ids = api
    assert client.get("/api/v1/review/queue").json()["data"][0]["assessment_id"] == ids["assessment"]
    assert client.get(f"/api/v1/review/claims/{ids['claim']}").status_code == 200
    principal["value"] = Principal(subject="reader", role=Role.PUBLIC_USER)
    assert client.get("/api/v1/review/queue").status_code == 403
    principal["value"] = Principal(subject="reviewer-1", role=Role.REVIEWER)
    approved = client.post(f"/api/v1/review/assessments/{ids['assessment']}/decision",
                           json={"decision": "approve"})
    assert approved.status_code == 200, approved.text
    report_id = approved.json()["data"]["report_id"]
    assert client.get(f"/api/v1/reports/{report_id}").status_code == 404
    published = client.post(f"/api/v1/reports/{report_id}/publish", json={})
    assert published.status_code == 200, published.text
    first = published.json()["data"]
    assert first["version"] == 1
    assert first["integrity"]["status"] == "pending"
    assert client.get(f"/api/v1/reports/{report_id}").json()["data"] == first
    assert client.get(f"/api/v1/reports/{report_id}/versions").json()["data"] == [first]
    assert len(client.get("/api/v1/feed").json()["data"]["items"]) == 1
    assert client.get("/api/v1/feed?cursor=bad!").status_code == 422
    with sessions() as db:
        versions = db.scalars(select(ReportVersion)).all()
        assert len(versions) == 1
        assert canonical_hash(versions[0].public_payload_json) == versions[0].canonical_hash
        assert len(db.scalars(select(AuditEvent)).all()) == 2
        assert {event.event_type for event in db.scalars(select(OutboxEvent)).all()} == {
            "report.published", "notification.requested", "integrity.anchor_requested"}
    assert client.post(f"/api/v1/reports/{report_id}/publish", json={}).status_code == 409
    proposed = client.post(f"/api/v1/review/claims/{ids['claim']}/corrections", json={
        "label": "CONTRADICTED", "summary": "New official update contradicts it.",
        "reason": "Official schedule changed",
    })
    assert proposed.status_code == 201, proposed.text
    correction_id = proposed.json()["data"]["assessment_id"]
    assert client.post(f"/api/v1/review/assessments/{correction_id}/decision",
                       json={"decision": "approve"}).status_code == 200
    assert client.post(f"/api/v1/reports/{report_id}/publish", json={}).status_code == 409
    corrected = client.post(f"/api/v1/reports/{report_id}/publish",
                            json={"change_reason": "Official schedule changed"})
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["data"]["version"] == 2
    assert client.get(f"/api/v1/reports/{report_id}/versions").json()["data"] == [corrected.json()["data"], first]
    with sessions() as db:
        assert db.scalars(select(ReportVersion).order_by(ReportVersion.version_number)).first().canonical_hash == first["integrity"]["hash"]


def test_feed_cursor_and_updated_since(api):
    client, sessions, _, ids = api
    approved = client.post(f"/api/v1/review/assessments/{ids['assessment']}/decision",
                           json={"decision": "approve"})
    first_id = approved.json()["data"]["report_id"]
    assert client.post(f"/api/v1/reports/{first_id}/publish", json={}).status_code == 200
    with sessions() as db:
        document = db.scalar(select(Document))
        first_report = db.get(Report, uuid.UUID(first_id))
        second_claim = Claim(document_id=document.id, claim_text="Another claim",
                             normalised_claim="another claim", claim_hash="c" * 64,
                             extraction_method="test")
        db.add(second_claim)
        db.flush()
        second_assessment = Assessment(claim_id=second_claim.id, version=1,
                                       label="UNVERIFIED", summary="No determination",
                                       model_provider="test", model_name="test",
                                       prompt_version="v1", status="approved")
        db.add(second_assessment)
        db.flush()
        second_report = Report(claim_id=second_claim.id, current_assessment_id=second_assessment.id,
                               visibility="public", publication_status="published",
                               published_at=datetime.now(timezone.utc),
                               updated_at=first_report.updated_at + timedelta(minutes=1))
        db.add(second_report)
        db.flush()
        payload = {"report_id": str(second_report.id), "version": 1,
                   "integrity": {"status": "pending"}}
        reviewer = db.scalar(select(User).where(User.external_subject == "reviewer-1"))
        db.add(ReportVersion(report_id=second_report.id, version_number=1,
                             assessment_id=second_assessment.id, public_payload_json=payload,
                             canonical_hash=canonical_hash(payload), published_by=reviewer.id,
                             published_at=datetime.now(timezone.utc)))
        since = (first_report.updated_at.replace(tzinfo=timezone.utc) - timedelta(seconds=1)).isoformat()
        db.commit()
        second_id = str(second_report.id)
    first_page = client.get("/api/v1/feed", params={"limit": 1, "updated_since": since})
    assert first_page.status_code == 200, first_page.text
    assert first_page.json()["data"]["items"][0]["report_id"] == first_id
    cursor = first_page.json()["data"]["next_cursor"]
    assert cursor
    next_page = client.get("/api/v1/feed", params={"limit": 1, "updated_since": since,
                                                    "cursor": cursor})
    assert next_page.status_code == 200, next_page.text
    assert next_page.json()["data"]["items"][0]["report_id"] == second_id
    assert next_page.json()["data"]["next_cursor"] is None
    assert client.get("/api/v1/feed", params={"updated_since": "2026-01-01T00:00:00"}).status_code == 422


def test_rejection_and_publication_failure_are_safe(api):
    client, sessions, _, ids = api
    assert client.post(f"/api/v1/review/assessments/{ids['assessment']}/decision",
                       json={"decision": "reject"}).status_code == 409
    rejected = client.post(f"/api/v1/review/assessments/{ids['assessment']}/decision",
                           json={"decision": "reject", "reason": "Needs verification"})
    assert rejected.status_code == 200
    assert rejected.json()["data"]["report_id"] is None
    with sessions() as db:
        assert db.scalars(select(Report)).all() == []
        assert db.scalars(select(OutboxEvent)).all() == []


def test_outbox_insert_failure_rolls_back_publication(api):
    client, sessions, _, ids = api
    approved = client.post(f"/api/v1/review/assessments/{ids['assessment']}/decision",
                           json={"decision": "approve"})
    report_id = approved.json()["data"]["report_id"]

    def fail_outbox(_mapper, _connection, _target):
        raise RuntimeError("outbox unavailable")

    event.listen(OutboxEvent, "before_insert", fail_outbox)
    try:
        with pytest.raises(RuntimeError, match="outbox unavailable"):
            with sessions() as db:
                publish(db, uuid.UUID(report_id),
                        Principal(subject="reviewer-1", role=Role.REVIEWER), "rollback-test")
    finally:
        event.remove(OutboxEvent, "before_insert", fail_outbox)
    with sessions() as db:
        assert db.scalars(select(ReportVersion)).all() == []
        report = db.get(Report, uuid.UUID(report_id))
        assert report.publication_status == "draft"
        assert report.visibility == "private"
        assert db.scalars(select(OutboxEvent)).all() == []
