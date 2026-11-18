import base64
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import current_principal, get_db
from app.api.v1.submissions import get_submission_enqueue, get_submission_storage
from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import Assessment, Claim, ClaimCluster, Document, Report, Submission, User
from app.main import app
from app.services.storage import InMemoryObjectStorage
from app.workers import extraction_tasks


@pytest.fixture
def api():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[User.__table__, Submission.__table__, Document.__table__, Claim.__table__, Assessment.__table__, Report.__table__])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    storage = InMemoryObjectStorage()
    queued: list[str] = []
    principal = {"value": Principal(subject="owner-1", role=Role.PUBLIC_USER)}

    def database():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[current_principal] = lambda: principal["value"]
    app.dependency_overrides[get_submission_storage] = lambda: storage
    app.dependency_overrides[get_submission_enqueue] = lambda: queued.append
    try:
        with TestClient(app) as client:
            yield client, storage, queued, principal
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine, tables=[Report.__table__, Assessment.__table__, Claim.__table__, Document.__table__, Submission.__table__, User.__table__])
        engine.dispose()


def test_text_submission_replay_conflict_and_owner_scope(api):
    client, _, queued, principal = api
    headers = {"Idempotency-Key": "mobile-001", "X-Request-ID": "submission-test"}
    response = client.post("/api/v1/submissions", headers=headers, json={"type": "text", "text": "A claim"})
    assert response.status_code == 202
    data = response.json()["data"]
    assert data["status"] == "queued"
    assert data["replayed"] is False
    assert data["status_url"].endswith(f"/api/v1/submissions/{data['id']}")
    assert response.json()["request_id"] == "submission-test"
    assert queued == [data["id"]]

    replay = client.post("/api/v1/submissions", headers=headers, json={"type": "text", "text": "A claim"})
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == data["id"]
    assert replay.json()["data"]["replayed"] is True
    assert queued == [data["id"]]

    conflict = client.post(
        "/api/v1/submissions", headers=headers, json={"type": "text", "text": "Different claim"}
    )
    assert conflict.status_code == 409

    own = client.get(f"/api/v1/submissions/{data['id']}")
    assert own.status_code == 200
    assert own.json()["data"]["text"] == "A claim"
    assert client.get(f"/api/v1/submissions/{data['id']}/result").json()["data"] == {
        "id": data["id"],
        "status": "queued",
        "result": None,
    }

    principal["value"] = Principal(subject="someone-else", role=Role.PUBLIC_USER)
    assert client.get(f"/api/v1/submissions/{data['id']}").status_code == 404
    principal["value"] = Principal(subject="reviewer", role=Role.REVIEWER)
    assert client.get(f"/api/v1/submissions/{data['id']}").status_code == 200


def test_image_is_private_and_has_short_lived_owner_url(api):
    client, storage, queued, _ = api
    image = b"\x89PNG\r\n\x1a\nprivate evidence"
    response = client.post(
        "/api/v1/submissions",
        headers={"Idempotency-Key": "photo-001"},
        json={
            "type": "image",
            "filename": "polling-unit.png",
            "media_type": "image/png",
            "content_base64": base64.b64encode(image).decode(),
        },
    )
    assert response.status_code == 202
    identifier = response.json()["data"]["id"]
    assert queued == [identifier]

    detail = client.get(f"/api/v1/submissions/{identifier}")
    assert detail.status_code == 200
    body = detail.json()["data"]
    assert body["filename"] == "polling-unit.png"
    assert body["media_type"] == "image/png"
    assert body["download_url"].startswith("memory://submissions/")
    assert body["download_url"].endswith("?expires=300")
    object_key = body["download_url"].removeprefix("memory://").split("?", 1)[0]
    assert storage.get_object(object_key) == image


def test_media_spoofing_missing_idempotency_and_auth_are_rejected(api):
    client, _, queued, _ = api
    spoofed = client.post(
        "/api/v1/submissions",
        headers={"Idempotency-Key": "spoof-001"},
        json={
            "type": "image",
            "filename": "claim.png",
            "media_type": "image/png",
            "content_base64": base64.b64encode(b"%PDF-1.7\nnot an image").decode(),
        },
    )
    assert spoofed.status_code == 422
    assert queued == []
    assert client.post("/api/v1/submissions", json={"type": "text", "text": "claim"}).status_code == 422

    app.dependency_overrides.pop(current_principal)
    assert (
        client.post(
            "/api/v1/submissions",
            headers={"Idempotency-Key": "unauthenticated"},
            json={"type": "text", "text": "claim"},
        ).status_code
        == 401
    )


def test_async_extraction_task_advances_submission_idempotently(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[
        User.__table__, Submission.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__,
    ])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        user = User(external_subject="worker-owner", display_name=None)
        db.add(user)
        db.flush()
        submission = Submission(
            user_id=user.id,
            submission_type="text",
            text_input="Queued claim",
            status="queued",
            idempotency_key="worker-001",
            consent_version="mvp-v1",
        )
        db.add(submission)
        db.commit()
        identifier = str(submission.id)

    monkeypatch.setattr(extraction_tasks, "SessionLocal", sessions)
    first = extraction_tasks.extract_submission.run(identifier)
    second = extraction_tasks.extract_submission.run(identifier)
    assert first == {"id": identifier, "status": "awaiting_review", "input_size": 12, "candidate_claims": 0, "new_candidate_claims": 0}
    assert second == {"id": identifier, "status": "awaiting_review"}
    with sessions() as db:
        assert db.get(Submission, submission.id).status == "awaiting_review"
        assert db.query(Document).filter_by(submission_id=submission.id).count() == 1
    engine.dispose()


def test_submission_result_populates_verdict_when_assessed(api):
    client, _, _, principal = api
    headers = {"Idempotency-Key": "result-test-001"}
    response = client.post("/api/v1/submissions", headers=headers, json={"type": "text", "text": "Voting starts at 8am"})
    assert response.status_code == 202
    sub_id = response.json()["data"]["id"]

    # Before assessment: result is None
    assert client.get(f"/api/v1/submissions/{sub_id}/result").json()["data"]["result"] is None

    # Attach claim and assessment
    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        doc = Document(
            submission_id=uuid.UUID(sub_id),
            source_type="user_text",
            language="en",
            raw_content_hash="h1",
            content_length=20,
        )
        db.add(doc)
        db.flush()
        claim = Claim(
            document_id=doc.id,
            submission_id=uuid.UUID(sub_id),
            claim_text="Voting starts at 8am",
            normalised_claim="voting starts at 8am",
            claim_hash="hash001",
            extraction_method="deterministic",
        )
        db.add(claim)
        db.flush()
        assessment = Assessment(
            claim_id=claim.id,
            version=1,
            label="SUPPORTED",
            summary="Official INEC election timetable confirms 8am opening.",
            model_provider="human",
            model_name="reviewer",
            prompt_version="v1",
            status="approved",
        )
        db.add(assessment)
        db.commit()
    finally:
        try:
            next(db_gen)
        except StopIteration:
            pass

    res = client.get(f"/api/v1/submissions/{sub_id}/result")
    assert res.status_code == 200
    res_data = res.json()["data"]
    assert res_data["status"] == "completed"
    assert res_data["result"]["verdict"] == "SUPPORTED"
    assert res_data["result"]["label"] == "SUPPORTED"
    assert "confirms 8am" in res_data["result"]["summary"]
    assert len(res_data["result"]["claims"]) == 1
    assert res_data["result"]["claims"][0]["claim_text"] == "Voting starts at 8am"
