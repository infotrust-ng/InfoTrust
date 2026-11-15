"""Offline contract/routing tests, not evidence of live language accuracy."""

import copy
import json
import unicodedata
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from pydantic import ValidationError

from app.modules.ai import TextInput, TextPipeline
from app.modules.ai.config import GeminiConfig
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.language_prompts import SYSTEM, VERSION
from app.modules.ai.language_schemas import LanguageIdentification, LanguageProviderResponse
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.gemini import GeminiProvider, GeminiProviderError
from app.modules.ai.providers.language import GeminiLanguageProvider, MockLanguageProvider
from app.modules.ai.prompts import SYSTEM as TRIAGE_SYSTEM
from app.modules.ai.schemas import ModelTriage

CASES = json.loads(
    (Path(__file__).parents[1] / "evaluation/fixtures/language.json").read_text()
)
CONTENT_ID = UUID("00000000-0000-0000-0000-000000000001")


def request(text="The notice says voting starts at nine.", **kwargs):
    return TextInput(content_id=CONTENT_ID, text=text, **kwargs)


def envelope(payload, **changes):
    body = {
        "candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps(payload)}]},
        }],
        "usageMetadata": {"promptTokenCount": 12, "totalTokenCount": 32},
        "modelVersion": "test-resolved-v1",
    }
    body.update(changes)
    return body


def gemini(handler):
    return GeminiLanguageProvider(
        GeminiConfig(api_key="test-secret", model="test-model"),
        httpx.MockTransport(handler),
    )


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_fixture_replay_and_review_routing(case):
    pipeline = LanguagePipeline(MockLanguageProvider({case["text"]: case["expected"]}))
    one = pipeline.run(request(case["text"]))
    two = pipeline.run(request(case["text"]))
    assert one.language == two.language
    assert one.language.primary == case["expected"]["primary"]
    assert one.language.languages == case["expected"]["languages"]
    assert one.language.mixed == case["expected"]["mixed"]
    assert set(case["review_reasons"]) <= set(one.review_reasons)
    assert one.content_id == CONTENT_ID
    assert one.original_text == case["text"]
    assert one.requires_human_review and one.metadata.mock
    assert one.metadata.prompt_version == VERSION
    assert one.usage is None


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_gemini_language_task_is_separate_from_extraction(case, monkeypatch):
    def forbidden(*args):
        pytest.fail("Language identification called triage/claim extraction")

    monkeypatch.setattr(GeminiProvider, "triage", forbidden)
    monkeypatch.setattr(GeminiProvider, "triage_with_metadata", forbidden)
    calls = []

    def handler(req):
        calls.append(req)
        body = json.loads(req.content)
        assert body["systemInstruction"]["parts"][0]["text"] == SYSTEM
        assert body["generationConfig"]["responseJsonSchema"] == (
            LanguageIdentification.model_json_schema()
        )
        assert "claims" not in body["generationConfig"]["responseJsonSchema"]["properties"]
        assert json.loads(body["contents"][0]["parts"][0]["text"])["text"] == case["text"]
        assert "tools" not in body and "test-secret" not in req.content.decode()
        return httpx.Response(200, json=envelope(case["expected"]))

    result = LanguagePipeline(gemini(handler)).run(request(case["text"]))
    assert len(calls) == 1
    assert result.language.primary == case["expected"]["primary"]
    assert result.metadata.model_version == "test-resolved-v1"
    assert result.usage.prompt_tokens == 12 and result.usage.total_tokens == 32
    assert result.usage.output_tokens is None
    assert not result.metadata.mock


@pytest.mark.parametrize("text", ["12345", "?! ...", "🗳️ 🇳🇬", "\u0301"])
def test_nonlinguistic_input_is_unknown_without_provider_call(text):
    # An empty fixture table would fail if the provider were invoked.
    result = LanguagePipeline(MockLanguageProvider({})).run(request(text))
    assert result.language.primary == "und" and result.language.uncertain
    assert result.language.confidence == 0
    assert "no_linguistic_content" in result.review_reasons
    assert result.original_text == text
    assert result.metadata.provider == "local" and not result.metadata.mock
    assert result.usage is None


@pytest.mark.parametrize("text", ["Vote", "INEC", "Amina", "Ẹ káàárọ̀", "one two three"])
def test_short_input_cannot_bypass_uncertainty_even_with_high_model_confidence(text):
    payload = {**CASES[0]["expected"], "confidence": 1.0, "uncertain": False}
    output = LanguagePipeline(MockLanguageProvider({text: payload})).run(request(text))
    assert output.language.uncertain and output.requires_human_review
    assert "short_input" in output.review_reasons


@pytest.mark.parametrize("confidence,uncertain", [(0.0, True), (0.79, True), (0.8, False), (1.0, False)])
def test_confidence_routing_boundary(confidence, uncertain):
    payload = {**CASES[0]["expected"], "confidence": confidence, "uncertain": False}
    output = LanguagePipeline(MockLanguageProvider({request().text: payload})).run(request())
    assert output.language.uncertain is uncertain
    assert ("low_language_confidence" in output.review_reasons) is uncertain


def test_unknown_segments_force_uncertainty_even_when_provider_is_confident():
    payload = {**CASES[0]["expected"], "languages": ["en", "und"], "mixed": True}
    output = LanguagePipeline(MockLanguageProvider({request().text: payload})).run(request())
    assert output.language.uncertain
    assert {"unknown_language", "mixed_language"} <= set(output.review_reasons)


def test_hint_conflict_does_not_override_detected_language():
    pipeline = LanguagePipeline(MockLanguageProvider({request().text: CASES[0]["expected"]}))
    output = pipeline.run(request(language_hint="ha"))
    assert output.language.primary == "en" and output.language.uncertain
    assert "language_hint_conflict" in output.review_reasons
    assert "language_hint_conflict" not in pipeline.run(request(language_hint="en")).review_reasons


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_original_whitespace_and_unicode_are_preserved(form):
    text = " \t" + unicodedata.normalize("NFD" if form == "NFD" else "NFC", CASES[3]["text"]) + "\r\n"
    output = LanguagePipeline(MockLanguageProvider({text: CASES[3]["expected"]})).run(request(text))
    assert output.original_text.encode("utf-8") == text.encode("utf-8")


@pytest.mark.parametrize("change", [
    {"primary": "fr"}, {"languages": []}, {"languages": ["en", "en"]},
    {"languages": ["ha"]}, {"languages": ["en", "pcm"], "mixed": False},
    {"mixed": True}, {"confidence": -0.1}, {"confidence": 1.1},
    {"confidence": "0.9"}, {"confidence": True}, {"uncertain": "false"},
    {"claims": []}, {"verification": "SUPPORTED"},
])
def test_invalid_language_response_is_sanitized(change):
    payload = {**CASES[0]["expected"], **change}
    with pytest.raises(GeminiProviderError) as caught:
        gemini(lambda _: httpx.Response(200, json=envelope(payload))).identify(request())
    assert str(caught.value) == "SCHEMA_VALIDATION_ERROR"
    assert not caught.value.retryable
    assert caught.value.usage.total_tokens == 32


@pytest.mark.parametrize("confidence", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_confidence_is_invalid(confidence):
    with pytest.raises(ValidationError):
        LanguageIdentification.model_validate({**CASES[0]["expected"], "confidence": confidence})


@pytest.mark.parametrize("status,code", [(429, "RATE_LIMIT"), (503, "PROVIDER_UNAVAILABLE")])
def test_provider_failure_is_not_unknown_language_or_silent_fallback(status, code):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(status)

    with pytest.raises(ProviderError) as caught:
        LanguagePipeline(gemini(handler)).run(request())
    assert caught.value.code == code and caught.value.retryable
    assert len(calls) == 1


def test_timeout_propagates_as_sanitized_failure():
    def handler(req):
        raise httpx.ReadTimeout("private source text", request=req)

    with pytest.raises(ProviderError) as caught:
        LanguagePipeline(gemini(handler)).run(request())
    assert str(caught.value) == "PROVIDER_TIMEOUT" and caught.value.retryable


@pytest.mark.parametrize("body,code", [
    ({"candidates": []}, "EMPTY_RESPONSE"),
    ({"promptFeedback": {"blockReason": "SAFETY"}}, "BLOCKED_RESPONSE"),
    ({"candidates": [{"finishReason": "MAX_TOKENS"}]}, "TRUNCATED_RESPONSE"),
    ({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "oops"}]}}]}, "MALFORMED_RESPONSE"),
])
def test_envelope_failures_propagate(body, code):
    with pytest.raises(ProviderError, match=code):
        LanguagePipeline(gemini(lambda _: httpx.Response(200, json=body))).run(request())


@pytest.mark.parametrize("text", ["", "  \t", "x" * 20001])
def test_invalid_inputs_rejected_before_model_call(text):
    with pytest.raises(ValidationError):
        LanguagePipeline(MockLanguageProvider({})).run(
            TextInput.model_construct(content_id=CONTENT_ID, text=text)
        )


def test_missing_fixture_does_not_guess():
    with pytest.raises(ProviderError, match="MOCK_FIXTURE_MISSING"):
        LanguagePipeline(MockLanguageProvider({})).run(request())


def test_pipeline_revalidates_bypassed_provider_schema():
    class InvalidProvider:
        def identify(self, request):
            return LanguageProviderResponse.model_construct(
                language=LanguageIdentification.model_construct(
                    primary="en", languages=["ha"], mixed=False,
                    confidence=0.9, uncertain=False,
                )
            )

    with pytest.raises(ProviderError, match="SCHEMA_VALIDATION_ERROR"):
        LanguagePipeline(InvalidProvider()).run(request())


def test_existing_triage_contract_and_prompt_still_work():
    case = json.loads(
        (Path(__file__).parents[1] / "evaluation/fixtures/text.json").read_text()
    )[0]
    payload = copy.deepcopy(case["expected"])
    calls = []

    def handler(req):
        calls.append(req)
        body = json.loads(req.content)
        assert body["systemInstruction"]["parts"][0]["text"] == TRIAGE_SYSTEM
        assert body["generationConfig"]["responseJsonSchema"] == ModelTriage.model_json_schema()
        return httpx.Response(200, json=envelope(payload))

    provider = GeminiProvider(
        GeminiConfig(api_key="test-secret", model="test-model"), httpx.MockTransport(handler)
    )
    assert provider.triage(request()) == ModelTriage.model_validate(payload)
    output = TextPipeline(provider).run(request())
    expected = ModelTriage.model_validate(payload)
    assert output.triage.language == expected.language
    assert output.triage.relevance == expected.relevance
    assert output.triage.uncertainties == expected.uncertainties
    assert output.triage.claims == [
        claim.model_copy(update={"requires_verification": False}) for claim in expected.claims
    ]
    assert output.triage.abstained and "attribution_uncertain" in output.review_reasons
    assert output.metadata.prompt_version == "text-triage-v2"
    assert output.original_text == request().text and len(calls) == 2
