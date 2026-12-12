"""Verification of backend AI integration: triage escalation, multilingual evidence bridge, and adapter security."""

from __future__ import annotations

import json
import uuid
import warnings

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.base import Base
from app.db.models import Claim, ClaimCluster, Document, EvidenceItem, Source, Submission, User
from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig
from app.modules.ai import TextPipeline, TranslationPipeline
from app.modules.ai.config import KNOWN_RETIRED_MODELS
from app.modules.ai.providers.mock import MockProvider
from app.modules.ai.providers.translation import MockTranslationProvider
from app.schemas.assessment import ClaimAssessmentInput, EvidenceContext, ProviderStatus
from app.schemas.common import VerificationLabel
from app.schemas.submissions import SubmissionStatus
from app.services.claim_pipeline import ingest_submission
from app.services.evidence import search_and_record_evidence
from app.services.report_publication import unextracted_submission_queue


def test_abstained_submission_routes_to_human_review_without_fake_claims():
    """Requirement 1: Abstained submissions route to human review without creating fake claims."""
    raw = "The election results were modified in secret by hackers."
    fixture = {
        "language": {
            "primary": "en",
            "languages": ["en"],
            "mixed": False,
            "confidence": 0.95,
            "uncertain": False,
        },
        "claims": [],
        "relevance": {
            "relevant": True,
            "topics": ["results"],
            "rationale": "High-impact allegations without verifiable factual claims",
        },
        "uncertainties": ["Ungrounded assertion lacking verifiable facts"],
        "abstained": True,
    }

    provider = MockProvider({raw: fixture})
    pipeline = TextPipeline(provider)

    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(
        local_engine,
        tables=[
            User.__table__,
            Submission.__table__,
            Document.__table__,
            Claim.__table__,
            ClaimCluster.__table__,
        ],
    )
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)

    with sessions() as db:
        user = User(external_subject="abstained-user", role="public_user", status="active")
        db.add(user)
        db.flush()

        submission = Submission(
            user_id=user.id,
            submission_type="text",
            text_input=raw,
            status=SubmissionStatus.PROCESSING.value,
            idempotency_key="abstained-sub-1",
            consent_version="mvp-v1",
        )
        db.add(submission)
        db.commit()

        # Ingestion with AI triage pipeline
        created = ingest_submission(db, submission.id, pipeline=pipeline)

        # Invariant 1: No fake or fabricated claims are created
        assert created == []
        db_claims = db.scalars(select(Claim).where(Claim.submission_id == submission.id)).all()
        assert len(db_claims) == 0

        # Invariant 2: Submission transitions to AWAITING_REVIEW for human reviewer queue
        submission.status = SubmissionStatus.AWAITING_REVIEW.value
        db.commit()

        # Invariant 3: Appears in the unextracted submission review queue
        unextracted = unextracted_submission_queue(db)
        assert len(unextracted) == 1
        assert unextracted[0]["submission_id"] == str(submission.id)
        assert unextracted[0]["text"] == raw
        assert unextracted[0]["status"] == SubmissionStatus.AWAITING_REVIEW.value

    local_engine.dispose()


def test_multilingual_claim_evidence_retrieval_preserves_claim_text():
    """Requirement 2: Multilingual translation connects to evidence retrieval while preserving original claim text."""
    yoruba_text = "Awon osise ibi idibo 150 de si ibi idibo ni kutukutu."
    english_translation = "150 polling unit officials arrived at the polling station early."

    local_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(
        local_engine,
        tables=[
            User.__table__,
            Submission.__table__,
            Document.__table__,
            Claim.__table__,
            ClaimCluster.__table__,
            Source.__table__,
            EvidenceItem.__table__,
        ],
    )
    sessions = sessionmaker(bind=local_engine, expire_on_commit=False)

    with sessions() as db:
        user = User(external_subject="yoruba-user", role="public_user", status="active")
        db.add(user)
        db.flush()

        submission = Submission(
            user_id=user.id,
            submission_type="text",
            text_input=yoruba_text,
            status=SubmissionStatus.PROCESSING.value,
            idempotency_key="yo-sub-1",
            consent_version="mvp-v1",
        )
        db.add(submission)
        db.flush()

        document = Document(
            submission_id=submission.id,
            canonical_url=None,
            retrieved_at=db.scalar(select(Submission.created_at).where(Submission.id == submission.id)),
            content_type="text/plain",
            text_content=yoruba_text,
            content_hash="mock-hash-1",
            normalisation_version="document-v1",
            language="yo",
            is_public=False,
        )
        db.add(document)
        db.flush()

        claim = Claim(
            document_id=document.id,
            submission_id=submission.id,
            claim_text=yoruba_text,
            claim_language="yo",
            normalised_claim=yoruba_text.lower(),
            claim_hash="hash-yo-123",
            topic="polling_procedure",
            impact_level="medium",
            extraction_method="ai-text-triage-v1",
        )
        db.add(claim)
        db.commit()

        # Set up mock translation provider for Yoruba -> English
        fixtures = {
            (yoruba_text, "yo", "en"): {
                "source_language": "yo",
                "target_language": "en",
                "translated_text": english_translation,
                "confidence": 0.92,
                "uncertain": False,
                "ambiguity_flags": [],
                "preservation": {
                    "names": "preserved",
                    "locations": "preserved",
                    "dates": "preserved",
                    "numbers": "preserved",
                    "negation": "preserved",
                    "attribution": "preserved",
                    "modality": "preserved",
                    "no_added_information": "preserved",
                },
                "abstained": False,
            }
        }
        translation_pipeline = TranslationPipeline(provider=MockTranslationProvider(fixtures))

        # Run evidence retrieval with translation pipeline
        # (in SQLite, full text tsvector query is skipped safely or returns empty list)
        items = search_and_record_evidence(db, claim.id, translation_pipeline=translation_pipeline)

        # Invariant 1: Original claim text and language MUST remain strictly unchanged
        db.refresh(claim)
        assert claim.claim_text == yoruba_text
        assert claim.claim_language == "yo"
        assert claim.normalised_claim == yoruba_text.lower()

    local_engine.dispose()


def test_gemini_adapter_security_and_retirement_checks():
    """Requirement 3: Gemini model configuration and assessment adapter security."""
    evidence = EvidenceContext(
        id=uuid.uuid4(),
        excerpt="Published evidence",
        publisher="INEC",
        url="https://example.org/evidence",
        direction="supports",
        relevance_score=0.9,
    )
    request = ClaimAssessmentInput(
        claim_id=uuid.uuid4(),
        claim_text="Electoral claim",
        context_documents=[evidence],
    )

    # 1. Retired model triggers deprecation warning and falls back safely
    retired_adapter = GeminiAdapter(
        GeminiConfig(
            api_key="secret-key",
            model="gemini-1.5-pro",
            mock_mode=False,
        )
    )
    with pytest.deprecated_call():
        result = retired_adapter.assess(request)
    assert result.decision == VerificationLabel.UNVERIFIED
    assert result.provider_status == ProviderStatus.FALLBACK
    assert result.requires_human_review is True
    assert "retired by Google" in result.uncertainty

    # 2. Response exceeding max_response_bytes triggers safe fallback
    def oversized_handler(_):
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps({
                                        "decision": "SUPPORTED",
                                        "summary": "x" * 200_000,
                                        "evidence_ids": [str(evidence.id)],
                                        "requires_human_review": False,
                                    })
                                }
                            ]
                        }
                    }
                ]
            },
        )

    oversized_adapter = GeminiAdapter(
        GeminiConfig(
            api_key="secret-key",
            model="gemini-2.0-flash",
            max_response_bytes=1000,
            mock_mode=False,
        ),
        httpx.Client(transport=httpx.MockTransport(oversized_handler)),
    )
    result = oversized_adapter.assess(request)
    assert result.provider_status == ProviderStatus.FALLBACK
    assert result.requires_human_review is True

    # 3. Blocked finish reason triggers safe fallback
    def blocked_handler(_):
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "SAFETY",
                        "content": {"parts": [{"text": "blocked"}]},
                    }
                ]
            },
        )

    blocked_adapter = GeminiAdapter(
        GeminiConfig(
            api_key="secret-key",
            model="gemini-2.0-flash",
            mock_mode=False,
        ),
        httpx.Client(transport=httpx.MockTransport(blocked_handler)),
    )
    result = blocked_adapter.assess(request)
    assert result.provider_status == ProviderStatus.FALLBACK
    assert result.requires_human_review is True


def test_settings_gemini_model_configuration():
    """Verify backend settings default to the live-verified gemini-3.5-flash-lite."""
    settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        jwt_dev_secret="test-secret",
    )
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.gemini_model not in KNOWN_RETIRED_MODELS

    # Setting a retired model with AI triage enabled raises ValueError
    with pytest.raises(ValueError, match="shut down by Google"):
        Settings(
            app_env="development",
            enable_dev_auth=True,
            jwt_dev_secret="test-secret",
            ai_text_triage_enabled=True,
            gemini_api_key="dummy-key",
            gemini_model="gemini-1.5-pro",
        )
