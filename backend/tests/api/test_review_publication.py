"""Reviewer publication flow, public visibility and transactional evidence."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm.attributes import flag_modified

try:
    from integrity import build_batch, build_proof_package
except ImportError:
    from blockchain.integrity import build_batch, build_proof_package

from app.api.dependencies import current_principal, get_db
from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import ClaimCluster, DocumentSupersession, Assessment, AuditEvent, Claim, Document, EvidenceItem, OutboxEvent, Report, ReportVersion, Source, User
from app.main import app
from app.services.integrity import build_manifest, canonical_hash, canonical_json_bytes
from app.services.report_publication import publish


TABLES = [User.__table__, Source.__table__, Document.__table__, DocumentSupersession.__table__, Claim.__table__, ClaimCluster.__table__,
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
        reviewer = User(external_subject="document-reviewer-" + uuid.uuid4().hex, role="reviewer")
        db.add(reviewer)
        db.flush()
        document = Document(source_id=source.id, canonical_url="https://example.org/fact",
                            retrieved_at=datetime.now(timezone.utc), content_hash="a" * 64,
                            normalisation_version="v1", reviewed_by=reviewer.id, reviewed_at=datetime.now(timezone.utc), is_public=True)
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
    queued = client.get("/api/v1/review/queue").json()["data"][0]
    assert queued["assessment_id"] == ids["assessment"]
    assert queued["priority"]["reasons"] and "not a verdict" in queued["priority"]["notice"]
    detail = client.get(f"/api/v1/review/claims/{ids['claim']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["previous_fact_checks"]["matches"] == []  # nothing published yet
    assert "priority" in detail.json()["data"]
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


def test_public_manifest_and_offline_verification(api):
    client, sessions, _, ids = api
    approved = client.post(f"/api/v1/review/assessments/{ids['assessment']}/decision",
                           json={"decision": "approve"})
    report_id = approved.json()["data"]["report_id"]
    manifest_url = f"/api/v1/reports/{report_id}/manifest"
    verify_url = f"/api/v1/reports/{report_id}/verify"
    assert client.get(manifest_url).status_code == 404
    assert client.post(verify_url, json={"manifest": {}}).status_code == 404
    published = client.post(f"/api/v1/reports/{report_id}/publish", json={})
    assert published.status_code == 200, published.text
    with sessions() as db:
        version = db.scalar(select(ReportVersion))
        expected = canonical_json_bytes(build_manifest(version.public_payload_json))
    response = client.get(manifest_url)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    assert response.content == expected
    assert response.json()["report_id"] == report_id
    assert client.get(manifest_url, params={"version": 2}).status_code == 404
    assert client.get(manifest_url, params={"version": 0}).status_code == 422

    verification = client.post(verify_url, json={"manifest": response.json()})
    assert verification.status_code == 200, verification.text
    result = verification.json()["data"]
    assert result["outcome"] == "ANCHOR_PENDING"
    assert result["hash_matches"] is True
    assert result["independently_verified"] is False
    assert result["expected_report_hash"] == "0x" + published.json()["data"]["integrity"]["hash"]
    altered = response.json()
    altered["summary"] = "Tampered summary"
    mismatch = client.post(verify_url, json={"manifest": altered})
    assert mismatch.json()["data"]["outcome"] == "HASH_MISMATCH"
    assert mismatch.json()["data"]["hash_matches"] is False
    assert client.post(verify_url, json={"manifest": {}}).status_code == 422
    assert client.post(verify_url, json={"manifest": response.json(), "version": 2}).status_code == 404

    manifest = response.json()
    batch = build_batch(["0x" + published.json()["data"]["integrity"]["hash"]])
    package = build_proof_package(
        manifest=manifest, batch=batch, leaf_index=0, chain_id=42161,
        contract_address="0xfa0adCE32c62862027E6eac315C49fB46e7E2899",
        transaction_hash="0x" + "1" * 64, block_number=123,
        block_hash="0x" + "2" * 64,
    )
    with sessions() as db:
        version = db.scalar(select(ReportVersion))
        version.public_payload_json["integrity"] = {"status": "confirmed", "proof_package": package}
        flag_modified(version, "public_payload_json")
        db.commit()
    public = client.get(f"/api/v1/reports/{report_id}").json()["data"]
    assert public["integrity"]["proof_package"] == package
    checked = client.post(verify_url, json={"manifest": manifest}).json()["data"]
    assert checked["outcome"] == "PROOF_VALID_OFFLINE"
    assert checked["independently_verified"] is False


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


def test_review_required_assessment_approval_with_final_label(api):
    client, sessions, _, ids = api
    with sessions() as db:
        claim_id = uuid.UUID(ids["claim"])
        assessment_rr = Assessment(
            claim_id=claim_id, version=2, label="REVIEW_REQUIRED",
            summary="Conflicting evidence requires human determination.",
            model_provider="ai", model_name="gemini-2.0-flash", prompt_version="v1",
            status="awaiting_review"
        )
        db.add(assessment_rr)
        db.commit()
        rr_id = str(assessment_rr.id)

    # 1. Approval without final_label raises 409 Conflict
    resp = client.post(f"/api/v1/review/assessments/{rr_id}/decision", json={"decision": "approve"})
    assert resp.status_code == 409
    assert "A final_label (e.g. SUPPORTED, CONTRADICTED) is required" in resp.text

    # 2. Approval with final_label="REVIEW_REQUIRED" raises 409 Conflict
    resp_same = client.post(
        f"/api/v1/review/assessments/{rr_id}/decision",
        json={"decision": "approve", "final_label": "REVIEW_REQUIRED"}
    )
    assert resp_same.status_code == 409
    assert "A final_label (e.g. SUPPORTED, CONTRADICTED) is required" in resp_same.text

    # 3. Approval with final_label="SUPPORTED" succeeds, updates label to SUPPORTED and status to approved
    approved = client.post(
        f"/api/v1/review/assessments/{rr_id}/decision",
        json={"decision": "approve", "final_label": "SUPPORTED"}
    )
    assert approved.status_code == 200
    data = approved.json()["data"]
    assert data["status"] == "approved"
    assert data["label"] == "SUPPORTED"
    report_id = data["report_id"]

    # 4. Report can now be published with the reviewer-supplied final_label
    pub = client.post(f"/api/v1/reports/{report_id}/publish", json={})
    assert pub.status_code == 200
    assert pub.json()["data"]["label"] == "SUPPORTED"
