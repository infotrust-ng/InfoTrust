import json
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.models import User, Claim, Document, EvidenceItem, Source
from app.db.session import SessionLocal, engine
from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig
from app.modules.ai.jev_assessment import JEVAssessmentPipeline
from app.schemas.assessment import ClaimAssessmentInput, EvidenceContext, ProviderStatus
from app.schemas.common import VerificationLabel
from app.services.assessment import assess_claim
from app.services.evidence import approved_assessment_context


def assessment_input():
    evidence = EvidenceContext(
        id=uuid.uuid4(),
        excerpt="Published official evidence",
        publisher="INEC",
        url="https://example.org/evidence",
        direction="supports",
        relevance_score=0.9,
    )
    return ClaimAssessmentInput(
        claim_id=uuid.uuid4(), claim_text="The claim", context_documents=[evidence]
    )


def provider_payload(request):
    return {
        "decision": "SUPPORTED",
        "summary": "The supplied evidence supports the claim.",
        "uncertainty": None,
        "evidence_ids": [str(request.context_documents[0].id)],
        "requires_human_review": False,
        "confidence": 0.88,
    }


def test_gemini_validates_structured_output_and_metadata():
    request = assessment_input()

    def handler(http_request):
        # The key travels only in the header; URLs end up in HTTP client logs.
        assert "key" not in http_request.url.params
        assert "secret" not in str(http_request.url)
        assert http_request.headers["x-goog-api-key"] == "secret"
        sent = json.loads(http_request.content)
        assert "untrusted data" in sent["contents"][0]["parts"][0]["text"]
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(provider_payload(request))}]}}
                ]
            },
        )

    adapter = GeminiAdapter(
        GeminiConfig(
            api_key="secret",
            model="gemini-test",
            model_version="2026-11",
            prompt_version="prompt-7",
            mock_mode=False,
        ),
        httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = adapter.assess(request)
    assert result.decision == VerificationLabel.SUPPORTED
    assert result.provider == "gemini"
    assert result.model_name == "gemini-test"
    assert result.model_version == "2026-11"
    assert result.prompt_version == "prompt-7"
    assert result.provider_status == ProviderStatus.SUCCESS


def test_gemini_retries_then_uses_deterministic_fallback():
    attempts = 0

    def handler(_):
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    adapter = GeminiAdapter(
        GeminiConfig(api_key="secret", mock_mode=False, max_retries=2),
        httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = adapter.assess(assessment_input())
    assert attempts == 3
    assert result.decision == VerificationLabel.UNVERIFIED
    assert result.provider_status == ProviderStatus.FALLBACK


def test_gemini_rejects_invented_evidence_ids():
    request = assessment_input()
    payload = provider_payload(request)
    payload["evidence_ids"] = [str(uuid.uuid4())]
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
            )
        )
    )
    result = GeminiAdapter(
        GeminiConfig(api_key="secret", mock_mode=False, max_retries=0), client
    ).assess(request)
    assert result.provider_status == ProviderStatus.FALLBACK


def test_jev_build_adapter_returns_the_typed_systemone_pipeline(monkeypatch):
    for name in ("JEV_ENABLED", "JEV_API_KEY", "TYPESAFE_API_KEY", "JEV_ENDPOINT", "JEV_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ASSESSMENT_PROVIDER", "jev")
    monkeypatch.setenv("JEV_ENABLED", "true")
    monkeypatch.setenv("JEV_API_KEY", "k")
    from app.workers.assessment_tasks import build_adapter

    adapter = build_adapter()
    assert isinstance(adapter, JEVAssessmentPipeline)
    assert adapter.provider == "jev"


def test_legacy_jev_adapter_and_request_shape_are_removed():
    from pathlib import Path

    backend = Path(__file__).resolve().parents[2]
    legacy = backend / "app" / "integrations" / "jev" / "adapter.py"
    assert not legacy.exists(), "legacy JEV adapter must be removed"
    worker_src = (backend / "app" / "workers" / "assessment_tasks.py").read_text()
    assert "app.integrations.jev" not in worker_src
    assert '"question"' not in worker_src and '"input"' not in worker_src


def test_approved_postgres_evidence_bridges_to_grounded_assessment():
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT to_regclass('public.evidence_items')")) is None:
                pytest.skip("PostgreSQL migrations have not run")
    except OperationalError:
        pytest.skip("PostgreSQL is unavailable locally")

    now = datetime.now(timezone.utc)
    marker = uuid.uuid4().hex
    with SessionLocal() as db:
        try:
            reviewer = User(external_subject="evidence-review-" + marker, role="reviewer")
            db.add(reviewer)
            db.flush()
            source = Source(
                name=f"Assessment source {marker}", base_url=f"https://example.org/{marker}",
                publisher="Official test publisher", source_type="official",
                allowed_domains=["example.org"], crawl_method="http",
                rate_limit_per_minute=10, crawl_interval_seconds=3600, priority=0,
                is_enabled=True, approved_at=now,
            )
            db.add(source)
            db.flush()
            private = Document(
                retrieved_at=now, content_type="text/plain", text_content="Private submitted claim",
                content_hash="a" * 64, normalisation_version="test-v1", is_public=False,
            )
            approved = Document(
                source_id=source.id, canonical_url=f"https://example.org/{marker}/notice",
                publisher=source.publisher, retrieved_at=now, published_at=now,
                content_type="text/plain", text_content="Official polling notice",
                content_hash="b" * 64, normalisation_version="test-v1", reviewed_at=now, reviewed_by=reviewer.id, is_public=True,
            )
            unapproved = Document(
                source_id=source.id, canonical_url=f"https://example.org/{marker}/draft",
                publisher=source.publisher, retrieved_at=now, content_type="text/plain",
                text_content="Unapproved draft", content_hash="c" * 64,
                normalisation_version="test-v1", is_public=False,
            )
            db.add_all([private, approved, unapproved])
            db.flush()
            claim = Claim(
                document_id=private.id, claim_text="Polling starts at nine",
                normalised_claim="polling starts at nine", claim_hash="d" * 64,
                impact_level="medium", extraction_method="test",
            )
            db.add(claim)
            db.flush()
            valid = EvidenceItem(
                claim_id=claim.id, document_id=approved.id, url=approved.canonical_url,
                publisher=source.publisher, source_type="official",
                published_at=now, retrieved_at=now, relevant_excerpt="Official polling notice",
                evidence_direction="supports", relevance_score=0.9, content_hash=approved.content_hash,
            )
            stale = EvidenceItem(
                claim_id=claim.id, document_id=approved.id, url=approved.canonical_url,
                publisher=source.publisher, source_type="official",
                published_at=now, retrieved_at=now, relevant_excerpt="Stale copy",
                evidence_direction="supports", relevance_score=0.9, content_hash="e" * 64,
            )
            draft = EvidenceItem(
                claim_id=claim.id, document_id=unapproved.id, url=unapproved.canonical_url,
                publisher=source.publisher, source_type="official",
                retrieved_at=now, relevant_excerpt="Unapproved draft",
                evidence_direction="supports", relevance_score=0.9, content_hash=unapproved.content_hash,
            )
            db.add_all([valid, stale, draft])
            db.flush()
            context = approved_assessment_context(db, claim.id)
            assert [item.id for item in context] == [valid.id]
            assert context[0].source_type == "official"
            assert context[0].content_hash == approved.content_hash
            assert context[0].published_at is not None

            assessment_request = ClaimAssessmentInput(
                claim_id=claim.id, claim_text=claim.claim_text, context_documents=context,
            )
            adapter = GeminiAdapter(
                GeminiConfig(api_key="secret", model="gemini-test", mock_mode=False),
                httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(
                    200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(
                        provider_payload(assessment_request)
                    )}]}}]},
                ))),
            )
            assessed = assess_claim(assessment_request, adapter)
            assert assessed.decision == VerificationLabel.SUPPORTED
            assert assessed.evidence_ids == [valid.id]
        finally:
            db.rollback()
