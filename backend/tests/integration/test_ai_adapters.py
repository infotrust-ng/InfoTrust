import json
import uuid

import httpx

from app.integrations.gemini.adapter import GeminiAdapter, GeminiConfig
from app.integrations.jev.adapter import JEVAdapter, JEVConfig
from app.schemas.assessment import ClaimAssessmentInput, EvidenceContext, ProviderStatus
from app.schemas.common import VerificationLabel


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
        assert http_request.url.params["key"] == "secret"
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


def test_jev_typed_success_and_mock_are_deterministic():
    request = assessment_input()
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=provider_payload(request)))
    )
    live = JEVAdapter(
        JEVConfig(endpoint="https://jev.example/decide", version="jev-2", mock_mode=False), client
    ).assess(request)
    assert live.decision == VerificationLabel.SUPPORTED
    assert live.jev_version == "jev-2"
    assert live.provider_status == ProviderStatus.SUCCESS

    mock_adapter = JEVAdapter(JEVConfig(version="mock-1", mock_mode=True))
    first = mock_adapter.assess(request)
    second = mock_adapter.assess(request)
    assert first == second
    assert first.provider_status == ProviderStatus.MOCK
