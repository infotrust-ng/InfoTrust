"""Offline claim verification and result payload on SQLite and opt-in migrated PostgreSQL."""

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import current_principal, get_db
from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import (
    Assessment, AuditEvent, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report,
    ReportVersion, Source, Submission, User,
)
from app.main import app
from app.schemas.assessment import ClaimJudgementOutput, ProviderJudgement, ProviderStatus
from app.workers import assessment_tasks
from tests.integration.test_temporal_postgres import disposable  # noqa: F401 -- opt-in pytest fixture

TABLES = [
    User.__table__, Source.__table__, Submission.__table__, Document.__table__, DocumentSupersession.__table__,
    Claim.__table__, ClaimCluster.__table__, EvidenceItem.__table__, Assessment.__table__, Report.__table__,
    ReportVersion.__table__, AuditEvent.__table__,
]
SCHEDULE = ("The Independent National Electoral Commission (INEC) has fixed Saturday, 20 February 2027 for the "
            "presidential and National Assembly elections. Governorship and State Houses of Assembly elections "
            "will hold on Saturday, 6 March 2027.")
QUOTE = ("The Independent National Electoral Commission (INEC) has fixed Saturday, 20 February 2027 for the "
         "presidential and National Assembly elections.")
SUPPORTED = "The 2027 presidential election will hold on 20 February 2027."
FALSE = "The 2027 presidential election will hold on 13 March 2027."
UNKNOWN = "INEC has banned the use of mobile phones in polling units in 2027."
OPINION = "INEC is the best electoral body in Africa."
ATTRIBUTED = "INEC said governorship elections will hold on Saturday, 6 March 2027."


class FakeJudge:
    provider = "gemini"

    def __init__(self):
        self.calls = []

    def judge(self, request):
        self.calls.append(request.proposition)
        passage = request.passages[0]
        if "13 March" in request.proposition:
            stance, verdict = "contradicts", "false"
        else:
            stance, verdict = "supports", "supported"
        quote = QUOTE if "presidential" in request.proposition else "Governorship and State Houses of Assembly elections will hold on Saturday, 6 March 2027."
        judgement = ProviderJudgement(
            passages=[{"evidence_id": passage.evidence_id, "stance": stance, "quote": quote}],
            verdict=verdict, explanation="The INEC timetable states the date.", confidence=0.9,
        )
        return ClaimJudgementOutput(judgement=judgement, provider="gemini", model_name="fake-gemini",
                                    prompt_version="assessment-v3", provider_status=ProviderStatus.SUCCESS)


@pytest.fixture(params=["sqlite", "postgresql"] if os.getenv("PHASE3_TEST_DATABASE_URL") else ["sqlite"])
def database_engine(request):
    if request.param == "postgresql":
        engine, migrate = request.getfixturevalue("disposable")
        migrate("head")
        yield engine
        return
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=TABLES)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def env(monkeypatch, database_engine):
    engine = database_engine
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(timezone.utc) - timedelta(days=1)
    ids = {}
    with sessions() as db:
        owner = User(external_subject="owner-fc", role="public_user")
        reviewer = User(external_subject="reviewer-fc", role="reviewer")
        db.add_all([owner, reviewer])
        db.flush()
        source = Source(name="Independent National Electoral Commission", base_url="https://inecnigeria.org",
                        publisher="INEC", source_type="official", crawl_method="http", is_enabled=True,
                        approved_at=now)
        db.add(source)
        db.flush()
        official = Document(
            source_id=source.id, canonical_url="https://inecnigeria.org/timetable-2027",
            title="Timetable and schedule of activities for the 2027 general election", publisher="INEC",
            published_at=None, retrieved_at=now, language="en", text_content=SCHEDULE, content_hash="a" * 64,
            normalisation_version="v1", created_at=now, reviewed_by=reviewer.id, reviewed_at=now, is_public=True,
        )
        submission = Submission(user_id=owner.id, submission_type="text", text_input="x", status="awaiting_review",
                                idempotency_key="fc-1", consent_version="v1")
        db.add_all([official, submission])
        db.flush()
        private = Document(source_id=source.id, submission_id=submission.id, retrieved_at=now, text_content="x",
                           content_hash="b" * 64, normalisation_version="v1", is_public=False)
        db.add(private)
        db.flush()
        for key, text in {"supported": SUPPORTED, "false": FALSE, "unknown": UNKNOWN, "opinion": OPINION,
                          "attributed": ATTRIBUTED}.items():
            claim = Claim(document_id=private.id, submission_id=submission.id, claim_text=text,
                          normalised_claim=text.lower(), claim_hash=uuid.uuid4().hex, claim_language="en",
                          impact_level="medium", extraction_method="test")
            db.add(claim)
            db.flush()
            ids[key] = claim.id
        structures = {
            "opinion": {"kind": "opinion", "modality": "opinion", "negated": False, "speaker": None,
                        "proposition": OPINION},
            "attributed": {"kind": "factual", "modality": "asserted", "negated": False, "speaker": "INEC",
                           "attribution": "reported_speech",
                           "proposition": "Governorship elections will hold on Saturday, 6 March 2027."},
        }
        for key, payload in structures.items():
            db.add(AuditEvent(actor_type="system", event_type="claim.structure", entity_type="claim",
                              entity_id=ids[key], event_payload_json={"version": 1, **payload}))
        db.commit()
        ids["submission"] = submission.id
        ids["official"] = official.id

    fake = FakeJudge()
    monkeypatch.setattr(assessment_tasks, "SessionLocal", sessions)
    monkeypatch.setattr(assessment_tasks, "build_adapter", lambda: fake)
    monkeypatch.setattr(assessment_tasks, "build_optional_jev_adapter", lambda: None)
    return {"sessions": sessions, "ids": ids, "fake": fake}


def _assess(env, key):
    return assessment_tasks.assess_claim_task(str(env["ids"][key]))


def _verification(db, claim_id):
    event = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "claim.verification",
                                               AuditEvent.entity_id == claim_id))
    return event.event_payload_json


def test_supported_contradicted_insufficient_and_not_fact_checkable(env):
    assert _assess(env, "supported")["label"] == "SUPPORTED"
    assert _assess(env, "false")["label"] == "CONTRADICTED"
    unknown = _assess(env, "unknown")
    assert unknown["label"] == "INSUFFICIENT_EVIDENCE"  # never "false" without evidence
    opinion = _assess(env, "opinion")
    assert opinion["label"] == "UNVERIFIED" and opinion["status"] == "awaiting_review"
    # Zero model cost when nothing was selected or the claim is not checkable.
    assert env["fake"].calls == [SUPPORTED, FALSE]

    with env["sessions"]() as db:
        ids = env["ids"]
        supported = db.scalar(select(Assessment).where(Assessment.claim_id == ids["supported"]))
        assert supported.prompt_version == "assessment-v3" and supported.status == "assessed"
        item = db.scalar(select(EvidenceItem).where(EvidenceItem.claim_id == ids["supported"]))
        assert item.evidence_direction == "supports" and item.relevant_excerpt == QUOTE
        assert item.document_id == ids["official"]
        contradicted = db.scalar(select(EvidenceItem).where(EvidenceItem.claim_id == ids["false"]))
        assert contradicted.evidence_direction == "contradicts"
        payload = _verification(db, ids["supported"])
        assert payload["verdict_category"] == "supported"
        assert payload["validation"] == {"quotes_verified": 1, "quotes_rejected": 0, "grounding": "agrees"}
        assert _verification(db, ids["false"])["validation"]["grounding"] == "agrees"
        assert _verification(db, ids["unknown"])["model_called"] is False
        opinion_payload = _verification(db, ids["opinion"])
        assert opinion_payload["verdict_category"] == "not_fact_checkable"
        assert "not_fact_checkable" in opinion_payload["reasons"]
        assert db.scalar(select(EvidenceItem).where(EvidenceItem.claim_id == ids["unknown"])) is None


def test_fabricated_quote_from_provider_routes_to_review(env, monkeypatch):
    fake = env["fake"]
    original = fake.judge

    def fabricated(request):
        output = original(request)
        output.judgement.passages[0].quote = "INEC confirmed the presidential election holds on 20 February 2027."
        return output

    monkeypatch.setattr(fake, "judge", fabricated)
    assert _assess(env, "supported")["label"] == "REVIEW_REQUIRED"
    with env["sessions"]() as db:
        payload = _verification(db, env["ids"]["supported"])
        assert payload["validation"]["quotes_rejected"] == 1
        # The verdict is "supported" but no verified quote backs it.
        assert "unsupported_verdict" in payload["reasons"]
        item = db.scalar(select(EvidenceItem).where(EvidenceItem.claim_id == env["ids"]["supported"]))
        assert item.evidence_direction == "context"


def test_provider_failure_falls_back_to_review(env, monkeypatch):
    def broken(_request):
        raise RuntimeError("provider down")

    monkeypatch.setattr(env["fake"], "judge", broken)
    result = _assess(env, "supported")
    assert result["label"] == "REVIEW_REQUIRED" and result["status"] == "awaiting_review"
    with env["sessions"]() as db:
        assert "provider_unavailable" in _verification(db, env["ids"]["supported"])["reasons"]


def test_result_payload_contract_and_attribution(env):
    for key in ("supported", "false", "unknown", "opinion", "attributed"):
        _assess(env, key)
    principal = {"value": Principal(subject="owner-fc", role=Role.PUBLIC_USER)}

    def database():
        with env["sessions"]() as session:
            yield session

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[current_principal] = lambda: principal["value"]
    try:
        with TestClient(app) as client:
            url = f"/api/v1/submissions/{env['ids']['submission']}/result"
            data = client.get(url).json()["data"]
            assert data["result"] is None  # nothing is published automatically
            claims = {item["claim_id"]: item for item in data["analysis"]["claims"]}
            supported = claims[str(env["ids"]["supported"])]
            preliminary = supported["preliminary"]
            assert preliminary["verdict_category"] == "supported"
            assert preliminary["label"] == "supported"
            assert preliminary["validation"]["quotes_verified"] == 1
            # Unattributed claim: no "did they say it?" question is asked.
            assert preliminary["attribution_check"] is None
            assert supported["structure"] is None or supported["structure"].get("speaker") is None
            [evidence] = preliminary["evidence"]
            assert set(evidence) == {"document_id", "title", "source_url", "publisher", "stance", "quote",
                                     "excerpt", "retrieved_at", "published_at"}
            assert evidence["stance"] == "supports" and evidence["quote"] == QUOTE
            assert evidence["published_at"] is None  # unknown dates are never fabricated
            assert evidence["retrieved_at"]
            assert "citations" in preliminary and "summary" in preliminary  # existing fields kept
            assert claims[str(env["ids"]["false"])]["preliminary"]["verdict_category"] == "false"
            unknown = claims[str(env["ids"]["unknown"])]["preliminary"]
            assert unknown["verdict_category"] == "unverified" and unknown["evidence"] == []
            assert claims[str(env["ids"]["opinion"])]["preliminary"]["verdict_category"] == "not_fact_checkable"
            attributed = claims[str(env["ids"]["attributed"])]
            assert attributed["structure"]["speaker"] == "INEC"
            assert attributed["preliminary"]["attribution_check"] == "statement_found_in_source"

            principal["value"] = Principal(subject="someone-else", role=Role.PUBLIC_USER)
            assert client.get(url).status_code == 404  # BOLA: same response as absent
            principal["value"] = Principal(subject="rev", role=Role.REVIEWER)
            assert client.get(url).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_attribution_not_found_for_other_speaker(env):
    from app.services.claim_verification import attribution_check

    with env["sessions"]() as db:
        claim = db.get(Claim, env["ids"]["attributed"])
        structure = {"speaker": "APC", "proposition": "Governorship elections will hold on Saturday, 6 March 2027."}
        assert attribution_check(db, claim, structure) == "not_found"
        assert attribution_check(db, claim, {"speaker": None}) is None
