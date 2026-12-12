"""Live PostgreSQL path in CI; local run skips when services are absent."""

import copy
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import AuditEvent, Claim, ClaimCluster, Document, EvidenceItem, Source, Submission, User
from app.db.session import SessionLocal, engine
from app.modules.ai import TextInput, TextPipeline
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.gemini import GeminiResponse, GeminiUsage
from app.modules.ai.providers.mock import MockProvider
from app.modules.ai.schemas import ModelTriage
from app.services.claim_pipeline import ingest_submission
from app.services.evidence import search_and_record_evidence


TEXT_FIXTURES = {
    case["id"]: case
    for case in json.loads(
        (Path(__file__).parents[2] / "app/modules/ai/evaluation/fixtures/text.json").read_text()
    )
}


class UsageFixtureProvider(MockProvider):
    """Metadata-capable deterministic provider that fails on legacy duplicate calls."""

    calls = 0

    def triage(self, request):
        raise AssertionError("legacy triage call would duplicate model execution")

    def triage_with_metadata(self, request):
        self.calls += 1
        if request.text not in self.fixtures:
            raise ProviderError("MOCK_FIXTURE_MISSING")
        return GeminiResponse(
            triage=ModelTriage.model_validate(self.fixtures[request.text]),
            usage=GeminiUsage(
                promptTokenCount=17,
                candidatesTokenCount=11,
                totalTokenCount=28,
                cachedContentTokenCount=3,
                thoughtsTokenCount=2,
                toolUsePromptTokenCount=1,
            ),
            model_version="demo-fixture-20261116",
        )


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


def test_text_triage_uses_one_call_and_records_language_and_topic():
    raw = "voting go start by nine."
    quote = raw
    start = raw.index(quote)
    fixture = {
        "language": {"primary": "pcm", "languages": ["pcm"], "mixed": False,
                     "confidence": 0.95, "uncertain": False},
        "claims": [{"text": quote, "original_quote": quote,
                    "start": start, "end": start + len(quote), "attribution": None,
                    "kind": "factual", "requires_verification": True}],
        "relevance": {"relevant": True, "topics": ["polling_procedure"],
                      "rationale": "Election procedure"},
        "uncertainties": [], "abstained": False,
    }

    class CountingProvider(MockProvider):
        calls = 0

        def triage(self, request):
            self.calls += 1
            return super().triage(request)

    provider = CountingProvider({raw: fixture})
    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(local_engine, tables=[
        User.__table__, Submission.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__,
    ])
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)
    with sessions() as db:
        user = User(external_subject="triage-local", role="public_user", status="active")
        db.add(user)
        db.flush()
        submission = Submission(user_id=user.id, submission_type="text", text_input=raw,
                                status="processing", idempotency_key="triage-local-1",
                                consent_version="mvp-v1")
        db.add(submission)
        db.commit()
        claims = ingest_submission(db, submission.id, pipeline=TextPipeline(provider))
        assert provider.calls == 1
        assert len(claims) == 1
        assert claims[0].claim_text == quote
        assert claims[0].claim_language == "pcm"
        assert claims[0].topic == "polling_procedure"
        assert claims[0].extraction_method == "ai-text-triage-v1"
        assert db.scalar(select(Document).where(Document.submission_id == submission.id)).language == "pcm"
        assert ingest_submission(db, submission.id, pipeline=TextPipeline(provider)) == []
        assert provider.calls == 1
    local_engine.dispose()


@pytest.mark.parametrize(
    "fixture_id,language",
    [
        ("ha-synthetic", "ha"),
        ("yo-synthetic", "yo"),
        ("ig-synthetic", "ig"),
        ("pcm-synthetic", "pcm"),
    ],
)
def test_demo_multilingual_claim_extraction_is_single_call(fixture_id, language):
    case = copy.deepcopy(TEXT_FIXTURES[fixture_id])
    raw = case["text"]
    payload = case["expected"]
    payload["uncertainties"] = []
    if language == "pcm":
        # Keep this demo assertion free of unresolved reporting attribution.
        raw = "Voting go start by nine."
        payload["claims"][0].update(
            text=raw, original_quote=raw, start=0, end=len(raw), attribution=None,
        )
    provider = UsageFixtureProvider({raw: payload})
    pipeline = TextPipeline(provider)
    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(local_engine, tables=[
        User.__table__, Submission.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__,
    ])
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)
    try:
        with sessions() as db:
            user = User(
                external_subject=f"triage-demo-{language}", role="public_user", status="active",
            )
            db.add(user)
            db.flush()
            submission = Submission(
                user_id=user.id, submission_type="text", text_input=raw,
                status="processing", idempotency_key=f"triage-demo-{language}",
                consent_version="mvp-v1",
            )
            db.add(submission)
            db.commit()

            claims = ingest_submission(db, submission.id, pipeline=pipeline)

            assert provider.calls == 1
            assert len(claims) == 1
            assert claims[0].claim_text == raw
            assert claims[0].claim_language == language
            assert ingest_submission(db, submission.id, pipeline=pipeline) == []
            assert provider.calls == 1
    finally:
        local_engine.dispose()


def test_execution_metadata_payload_preserves_all_provider_token_counts():
    case = copy.deepcopy(TEXT_FIXTURES["ha-synthetic"])
    case["expected"]["uncertainties"] = []
    provider = UsageFixtureProvider({case["text"]: case["expected"]})

    execution = TextPipeline(provider).run_with_metadata(
        TextInput(content_id=uuid.uuid4(), text=case["text"])
    )

    assert provider.calls == 1
    assert execution.metadata is execution.result.metadata
    assert execution.event_metadata() == {
        "provider": "fixture",
        "model": "deterministic-fixture-v1",
        "model_version": "demo-fixture-20261116",
        "prompt_version": "text-triage-v2",
        "mock": True,
        "usage": {
            "prompt_tokens": 17,
            "output_tokens": 11,
            "total_tokens": 28,
            "cached_tokens": 3,
            "thought_tokens": 2,
            "tool_prompt_tokens": 1,
        },
    }


@pytest.fixture
def reported_pidgin_triage():
    """Keep the original clipped-report fixture as an unsafe regression case."""
    raw = "Dem say voting go start by nine."
    quote = "voting go start by nine"
    start = raw.index(quote)
    payload = {
        "language": {"primary": "pcm", "languages": ["pcm"], "mixed": False,
                     "confidence": 0.95, "uncertain": False},
        "claims": [{"text": quote, "original_quote": quote,
                    "start": start, "end": start + len(quote), "attribution": None,
                    "kind": "factual", "requires_verification": True}],
        "relevance": {"relevant": True, "topics": ["polling_procedure"],
                      "rationale": "Election procedure"},
        "uncertainties": [], "abstained": False,
    }
    return raw, payload


@pytest.mark.parametrize("method", ["run", "run_with_metadata"])
def test_text_triage_rejects_paraphrased_claim(reported_pidgin_triage, method):
    raw, payload = reported_pidgin_triage
    payload["claims"][0]["text"] = "Voting begins at nine"
    pipeline = TextPipeline(MockProvider({raw: payload}))
    request = TextInput(content_id=uuid.uuid4(), text=raw)

    with pytest.raises(ProviderError, match="^UNGROUNDED_CLAIM_TEXT$"):
        getattr(pipeline, method)(request)


@pytest.mark.parametrize("method", ["run", "run_with_metadata"])
def test_text_triage_abstains_on_clipped_attribution(reported_pidgin_triage, method):
    raw, payload = reported_pidgin_triage
    pipeline = TextPipeline(MockProvider({raw: payload}))
    output = getattr(pipeline, method)(TextInput(content_id=uuid.uuid4(), text=raw))
    result = output.result if method == "run_with_metadata" else output

    assert result.original_text == raw
    assert result.triage.abstained is True
    assert result.requires_human_review is True
    assert result.verification_performed is False
    assert "context_outside_quote" in result.review_reasons
    claim = result.triage.claims[0]
    assert claim.requires_verification is False
    assert claim.attribution is None
    assert claim.text == claim.original_quote == raw[claim.start:claim.end]


def test_clipped_attribution_does_not_persist_a_claim(reported_pidgin_triage):
    raw, payload = reported_pidgin_triage
    pipeline = TextPipeline(MockProvider({raw: payload}))
    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(local_engine, tables=[
        User.__table__, Submission.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__,
    ])
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)
    try:
        with sessions() as db:
            user = User(external_subject="triage-clipped", role="public_user", status="active")
            db.add(user)
            db.flush()
            submission = Submission(
                user_id=user.id, submission_type="text", text_input=raw,
                status="processing", idempotency_key="triage-clipped-1", consent_version="mvp-v1",
            )
            db.add(submission)
            db.commit()

            assert ingest_submission(db, submission.id, pipeline=pipeline) == []
            assert db.scalar(select(Claim).where(Claim.submission_id == submission.id)) is None
            document = db.scalar(select(Document).where(Document.submission_id == submission.id))
            assert document.text_content == raw
            assert document.language == "pcm"
    finally:
        local_engine.dispose()


def test_text_triage_provider_failure_falls_back_to_rules():
    class FailingProvider:
        provider = "test"
        model = "test"
        model_version = None
        mock = True

        def triage(self, request):
            raise ProviderError("PROVIDER_UNAVAILABLE")

    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(local_engine, tables=[
        User.__table__, Submission.__table__, Document.__table__, Claim.__table__, ClaimCluster.__table__,
    ])
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)
    with sessions() as db:
        user = User(external_subject="triage-fallback", role="public_user", status="active")
        db.add(user)
        db.flush()
        submission = Submission(user_id=user.id, submission_type="text",
                                text_input="INEC announced a new polling date for the election.",
                                status="processing", idempotency_key="triage-fallback-1",
                                consent_version="mvp-v1")
        db.add(submission)
        db.commit()
        claims = ingest_submission(db, submission.id, pipeline=TextPipeline(FailingProvider()))
        assert len(claims) == 1
        assert claims[0].extraction_method.startswith("rules-")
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
    user_id = source_id = public_doc_id = factless_doc_id = None
    private_doc_ids = []
    submission_ids = []
    claim_ids = []
    audit_ids = []
    key = None
    try:
        with SessionLocal() as db:
            user = User(external_subject=f"claim-test-{marker}", role="public_user", status="active")
            reviewer = User(external_subject="evidence-review-" + marker, role="reviewer")
            db.add(reviewer)
            db.flush()
            source = Source(
                name=f"Approved source {marker}", base_url=f"https://example.org/{marker}",
                publisher="Official test publisher", source_type="official", allowed_domains=["example.org"],
                crawl_method="http", rate_limit_per_minute=10, crawl_interval_seconds=3600,
                priority=0, is_enabled=True, approved_at=datetime.now(timezone.utc),
            )
            db.add_all([user, source])
            db.flush()
            user_id, source_id = user.id, source.id
            public_text = "In an official notice, INEC fixed Saturday, 4 March 2028 as the polling date."
            public_doc = Document(
                source_id=source.id, canonical_url=f"https://example.org/{marker}/notice",
                publisher=source.publisher, retrieved_at=datetime.now(timezone.utc),
                content_type="text/plain", text_content=public_text,
                content_hash=hashlib.sha256(public_text.encode()).hexdigest(),
                normalisation_version="source-v1", reviewed_by=reviewer.id, reviewed_at=datetime.now(timezone.utc), is_public=True,
            )
            db.add(public_doc)
            # Reviewed and public, but it does not state the date: the evidence gate
            # must not select it (requested fact missing).
            factless_text = "INEC published the polling date in an official notice."
            factless_doc = Document(
                source_id=source.id, canonical_url=f"https://example.org/{marker}/factless",
                publisher=source.publisher, retrieved_at=datetime.now(timezone.utc),
                content_type="text/plain", text_content=factless_text,
                content_hash=hashlib.sha256(factless_text.encode()).hexdigest(),
                normalisation_version="source-v1", reviewed_by=reviewer.id, reviewed_at=datetime.now(timezone.utc), is_public=True,
            )
            db.add(factless_doc)
            db.flush()
            public_doc_id = public_doc.id
            factless_doc_id = factless_doc.id
            db.commit()

            for sequence in (1, 2):
                submitted_text = "INEC changed the polling date to Sunday."
                submission = Submission(
                    user_id=user.id, submission_type="text",
                    text_input=submitted_text,
                    status="processing", idempotency_key=f"{marker}-{sequence}", consent_version="mvp-v1",
                )
                db.add(submission)
                db.flush()
                submission_ids.append(submission.id)
                db.commit()
                triage_fixture = {
                    "language": {"primary": "en", "languages": ["en"], "mixed": False,
                                 "confidence": 0.98, "uncertain": False},
                    "claims": [{"text": submitted_text, "original_quote": submitted_text,
                                "start": 0, "end": len(submitted_text), "attribution": None,
                                "kind": "factual", "requires_verification": True}],
                    "relevance": {"relevant": True, "topics": ["election_schedule"],
                                  "rationale": "Polling date"},
                    "uncertainties": [], "abstained": False,
                }
                provider = UsageFixtureProvider({submitted_text: triage_fixture})
                pipeline = TextPipeline(provider)
                created = ingest_submission(db, submission.id, pipeline=pipeline)
                assert provider.calls == 1
                assert len(created) == 1
                claim_ids.append(created[0].id)
                key = created[0].claim_hash
                private_doc_ids.append(created[0].document_id)
                assert created[0].submission_id == submission.id
                assert ingest_submission(db, submission.id, pipeline=pipeline) == []
                assert provider.calls == 1
                # Read persisted audit metadata, not just the pipeline return value.
                db.expire_all()
                events = db.scalars(select(AuditEvent).where(
                    AuditEvent.entity_id.in_([created[0].document_id, created[0].id]),
                )).all()
                audit_ids.extend(event.id for event in events)
                span = next(event for event in events if event.event_type == "claim.triaged")
                assert span.event_payload_json["original_quote"] == submitted_text
                assert span.event_payload_json["start"] == 0
                assert span.event_payload_json["end"] == len(submitted_text)
                assert span.event_payload_json["kind"] == "factual"
                assert span.event_payload_json["requires_verification"] is True
                assert span.event_payload_json["prompt_version"] == "text-triage-v2"
                execution = next(event for event in events if event.event_type == "document.triaged")
                assert execution.event_payload_json["language"]["languages"] == ["en"]
                assert execution.event_payload_json["topics"] == ["election_schedule"]
                assert execution.event_payload_json["prompt_version"] == "text-triage-v2"
                assert execution.event_payload_json["model_version"] == "demo-fixture-20261116"
                assert execution.event_payload_json["usage"] == {
                    "prompt_tokens": 17,
                    "output_tokens": 11,
                    "total_tokens": 28,
                    "cached_tokens": 3,
                    "thought_tokens": 2,
                    "tool_prompt_tokens": 1,
                }

            cluster = db.scalar(select(ClaimCluster).where(ClaimCluster.cluster_key == key))
            assert cluster is not None and cluster.occurrence_count == 2
            assert cluster.representative_claim_id == claim_ids[0]

            items = search_and_record_evidence(db, claim_ids[0])
            matching = [item for item in items if item.document_id == public_doc_id]
            assert len(matching) == 1
            assert matching[0].url.endswith("/notice")
            assert matching[0].publisher == "Official test publisher"
            assert matching[0].evidence_direction == "context"
            assert not [item for item in items if item.document_id == factless_doc_id]
            assert not [item for item in items if item.document_id in private_doc_ids]
            again = search_and_record_evidence(db, claim_ids[0])
            assert len([item for item in again if item.document_id == public_doc_id]) == 1
    finally:
        with SessionLocal() as db:
            if audit_ids:
                db.execute(delete(AuditEvent).where(AuditEvent.id.in_(audit_ids)))
            if claim_ids:
                db.execute(delete(EvidenceItem).where(EvidenceItem.claim_id.in_(claim_ids)))
            if key:
                db.execute(delete(ClaimCluster).where(ClaimCluster.cluster_key == key))
            if claim_ids:
                db.execute(delete(Claim).where(Claim.id.in_(claim_ids)))
            document_ids = [d for d in (public_doc_id, factless_doc_id) if d is not None] + private_doc_ids
            if document_ids:
                db.execute(delete(Document).where(Document.id.in_(document_ids)))
            if submission_ids:
                db.execute(delete(Submission).where(Submission.id.in_(submission_ids)))
            if source_id:
                db.execute(delete(Source).where(Source.id == source_id))
            if user_id:
                db.execute(delete(User).where(User.id == user_id))
            db.execute(delete(User).where(User.external_subject == "evidence-review-" + marker))
            db.commit()
