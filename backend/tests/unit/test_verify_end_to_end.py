"""VERIFY: a compound claim through retrieval, one judge call, persistence and the result payload."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.submissions import _parts
from app.db.base import Base
from app.db.models import (
    Assessment, AuditEvent, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report,
    ReportVersion, Source, Submission, User,
)
from app.schemas.assessment import ClaimAssessmentOutput, ClaimJudgementOutput, ProviderJudgement, ProviderStatus
from app.schemas.common import VerificationLabel
from app.services.claim_verification import Grounding, check_decision, persist_verification, verify_claim
from app.workers.assessment_tasks import build_adapter

TABLES = [
    User.__table__, Source.__table__, Submission.__table__, Document.__table__, DocumentSupersession.__table__,
    Claim.__table__, ClaimCluster.__table__, EvidenceItem.__table__, Assessment.__table__, Report.__table__,
    ReportVersion.__table__, AuditEvent.__table__,
]
TIMETABLE = ("The Commission has fixed Saturday, 4 March 2028 for the senatorial elections. "
             "Governorship elections will hold on Saturday, 18 March 2028.")
MIXED = "The senatorial election will hold on 4 March 2028 and the governorship election will hold on 25 March 2028."


class MisleadingJudge:
    """Simulates the failure seen live: partial stance and a 'misleading' verdict for a mixed claim."""

    provider = "gemini"

    def __init__(self):
        self.requests = []

    def judge(self, request):
        self.requests.append(request)
        passage = request.passages[0]
        judgement = ProviderJudgement(
            passages=[{"evidence_id": passage.evidence_id, "stance": "partial",
                       "quote": "Governorship elections will hold on Saturday, 18 March 2028."}],
            verdict="misleading", explanation="One date is wrong.", confidence=0.9,
        )
        return ClaimJudgementOutput(judgement=judgement, provider="gemini", model_name="fake",
                                    prompt_version="assessment-v3", provider_status=ProviderStatus.SUCCESS)


@pytest.fixture
def sessions():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=TABLES)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def _seed(sessions, text):
    now = datetime.now(timezone.utc) - timedelta(days=1)
    with sessions() as db:
        owner, reviewer = User(external_subject="o-v", role="public_user"), User(external_subject="r-v", role="reviewer")
        db.add_all([owner, reviewer])
        db.flush()
        source = Source(name="Independent National Electoral Commission", base_url="https://inecnigeria.org",
                        publisher="INEC", source_type="official", crawl_method="http", is_enabled=True,
                        approved_at=now)
        db.add(source)
        db.flush()
        official = Document(source_id=source.id, canonical_url="https://inecnigeria.org/timetable-2028",
                            title="Timetable for the 2028 elections", publisher="INEC", retrieved_at=now,
                            language="en", text_content=TIMETABLE, content_hash="d" * 64, normalisation_version="v1",
                            created_at=now, reviewed_by=reviewer.id, reviewed_at=now, is_public=True)
        submission = Submission(user_id=owner.id, submission_type="text", text_input=text, status="awaiting_review",
                                idempotency_key="verify-1", consent_version="v1")
        db.add_all([official, submission])
        db.flush()
        private = Document(source_id=source.id, submission_id=submission.id, retrieved_at=now, text_content=text,
                           content_hash="e" * 64, normalisation_version="v1", is_public=False)
        db.add(private)
        db.flush()
        claim = Claim(document_id=private.id, submission_id=submission.id, claim_text=text,
                      normalised_claim=text.lower(), claim_hash=uuid.uuid4().hex, claim_language="en",
                      impact_level="medium", extraction_method="test")
        db.add(claim)
        db.commit()
        return claim.id


def test_mixed_compound_claim_is_partially_true_not_misleading(sessions):
    claim_id = _seed(sessions, MIXED)
    judge = MisleadingJudge()
    with sessions() as db:
        claim = db.get(Claim, claim_id)
        result = verify_claim(db, claim, judge)
        assert len(judge.requests) == 1  # one bounded judge call for all parts
        assert len(judge.requests[0].parts) == 2
        assert result.label == VerificationLabel.PARTIALLY_SUPPORTED
        assert [p.status for p in result.parts] == ["supported", "contradicted"]
        persist_verification(db, claim, result)
        event = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "claim.verification"))
        payload = event.event_payload_json
        assert payload["verdict_category"] == "partially_true"
        assert [p["status"] for p in payload["parts"]] == ["supported", "contradicted"]
        assert all(p["quote"] and p["quote"] in TIMETABLE for p in payload["parts"])
        citable = {entry["evidence_item_id"] for entry in payload["evidence"]}
        shown = _parts(payload, citable)
        assert [p["status"] for p in shown] == ["supported", "contradicted"] and shown[0]["quote"]
        # A citation whose evidence item is no longer citable is hidden, the status stays.
        hidden = _parts(payload, set())
        assert hidden[0]["quote"] is None and hidden[0]["document_id"] is None and hidden[0]["status"] == "supported"


def test_single_wrong_date_claim_is_not_split_and_misleading_needs_context(sessions):
    claim_id = _seed(sessions, "The governorship election will hold on 25 March 2028.")
    judge = MisleadingJudge()
    with sessions() as db:
        result = verify_claim(db, db.get(Claim, claim_id), judge)
        assert judge.requests[0].parts == []
        # The partial quote is not context for a single wrong date: grounding contradicts it.
        assert result.label != VerificationLabel.MISLEADING_CONTEXT


class DecidingJudge:
    """Returns decisions the way JEV does: a label, a cited excerpt and no quotes."""

    provider = "jev"

    def __init__(self, label, status=ProviderStatus.SUCCESS):
        self.label, self.status, self.requests = label, status, []

    def assess(self, request):
        self.requests.append(request)
        return ClaimAssessmentOutput(
            decision=self.label, summary="JEV decision.", evidence_ids=[request.context_documents[0].id],
            requires_human_review=False, confidence=0.95, provider="jev", model_name="jev-1.14.0",
            prompt_version="jev", provider_status=self.status,
        )


SENATE_RIGHT = "The senatorial election will hold on 4 March 2028."
SENATE_WRONG = "The senatorial election will hold on 11 March 2028."


@pytest.mark.parametrize("text,label,expected,reason", [
    (SENATE_RIGHT, "SUPPORTED", "SUPPORTED", None),
    (SENATE_WRONG, "CONTRADICTED", "CONTRADICTED", None),
    # Plain-code checks still hold back a wrong JEV decision.
    (SENATE_WRONG, "SUPPORTED", "REVIEW_REQUIRED", "grounding_disagreement"),
    (SENATE_RIGHT, "CONTRADICTED", "REVIEW_REQUIRED", "grounding_disagreement"),
    (MIXED, "SUPPORTED", "REVIEW_REQUIRED", "compound_claim"),
])
def test_jev_decides_alone_and_the_code_checks_still_apply(sessions, text, label, expected, reason):
    claim_id = _seed(sessions, text)
    judge = DecidingJudge(VerificationLabel(label))
    with sessions() as db:
        result = verify_claim(db, db.get(Claim, claim_id), judge)
    assert len(judge.requests) == 1
    assert result.label.value == expected, result.reasons
    assert result.provider == "jev"
    assert reason is None or reason in result.reasons


def test_a_jev_failure_goes_to_a_person_and_not_to_gemini(sessions, monkeypatch):
    monkeypatch.setenv("JEV_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.delenv("AI_MOCK_MODE", raising=False)
    claim_id = _seed(sessions, SENATE_RIGHT)
    with sessions() as db:
        result = verify_claim(db, db.get(Claim, claim_id), build_adapter())
    assert result.label == VerificationLabel.REVIEW_REQUIRED and result.requires_human_review
    assert result.provider == "jev"


def test_checks_for_verdicts_without_a_quote():
    def check(claim, label="SUPPORTED", grounding=Grounding(), **extra):
        values = {"negated": False, "parts": 1, "attribution": None, **extra}
        return check_decision(VerificationLabel(label), [], grounding, claim, None, **values)

    assert check("INEC will use BVAS.") == []
    assert check("Voting is on 4 March 2028.")[0] == "date_not_in_evidence"
    assert "number_mismatch" in check("There are 176,846 polling units.")
    assert check("Voting has not moved.", negated=True) == ["negation_unverified"]
    assert check("INEC said so.", attribution="not_found") == ["attribution_unverified"]
    assert check("Voting is on 4 March 2028.", label="INSUFFICIENT_EVIDENCE") == []
