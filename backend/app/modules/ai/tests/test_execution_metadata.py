"""Pipeline metadata contracts using deterministic transports; no live calls."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

import httpx
import pytest

from app.modules.ai import TextInput, TextPipeline, TriageExecution, TriageResult
from app.modules.ai.config import GeminiConfig
from app.modules.ai.prompts import VERSION
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.gemini import GeminiProvider, GeminiProviderError
from app.modules.ai.providers.mock import MockProvider

CASE = json.loads(
    (Path(__file__).parents[1] / "evaluation/fixtures/text.json").read_text()
)[0]


def request():
    return TextInput(content_id=UUID(int=1), text=CASE["text"])


def envelope(payload=None, usage=None, version=None):
    return {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": json.dumps(payload if payload is not None else CASE["expected"])}
        ]}}],
        "usageMetadata": usage,
        "modelVersion": version,
    }


def provider(handler):
    return GeminiProvider(
        GeminiConfig(api_key="test-secret", model="configured-model"),
        httpx.MockTransport(handler),
    )


def test_metadata_and_single_request(monkeypatch):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json=envelope(
            usage={"promptTokenCount": 12, "candidatesTokenCount": 7, "totalTokenCount": 23},
            version="resolved-model-001",
        ))

    p = provider(handler)
    monkeypatch.setattr(p, "triage", lambda _: pytest.fail("Duplicate/legacy call"))
    output = TextPipeline(p).run_with_metadata(request())
    assert isinstance(output, TriageExecution)
    assert output.result.original_text == request().text
    assert output.result.content_id == request().content_id
    metadata = output.result.metadata
    assert (metadata.provider, metadata.model, metadata.model_version) == (
        "gemini", "configured-model", "resolved-model-001"
    )
    assert metadata.prompt_version == VERSION
    assert not metadata.mock and metadata.elapsed_ms >= 0
    assert (output.usage.prompt_tokens, output.usage.output_tokens, output.usage.total_tokens) == (12, 7, 23)
    assert len(calls) == 1
    assert output.result.requires_human_review and not output.result.verification_performed
    assert "test-secret" not in output.model_dump_json()
    assert request().text not in metadata.model_dump_json() + output.usage.model_dump_json()


@pytest.mark.parametrize("usage", [None, {}, {"promptTokenCount": 0}])
def test_missing_usage_is_unknown(usage):
    output = TextPipeline(provider(lambda _: httpx.Response(
        200, json=envelope(usage=usage)
    ))).run_with_metadata(request())
    assert output.result.metadata.model_version is None
    if usage is None:
        assert output.usage is None
    else:
        assert output.usage.prompt_tokens == usage.get("promptTokenCount")
        assert output.usage.output_tokens is None and output.usage.total_tokens is None


def test_legacy_mock_uses_one_call_and_preserves_review():
    class CountingMock(MockProvider):
        calls = 0

        def triage(self, request):
            self.calls += 1
            return super().triage(request)

    p = CountingMock({CASE["text"]: CASE["expected"]})
    output = TextPipeline(p).run_with_metadata(request())
    assert p.calls == 1 and output.usage is None
    assert output.result.metadata.mock
    assert output.result.metadata.provider == "fixture"
    assert output.result.metadata.model_version == "1"
    assert "mock_output" in output.result.review_reasons


@pytest.mark.parametrize("method", ["run", "run_with_metadata"])
@pytest.mark.parametrize("bad_span", ["quote", "end"])
def test_invalid_spans_rejected_on_both_paths(method, bad_span):
    payload = copy.deepcopy(CASE["expected"])
    if bad_span == "quote":
        payload["claims"][0]["original_quote"] = "Invented quote"
    else:
        payload["claims"][0]["end"] += 1
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json=envelope(payload))

    with pytest.raises(ProviderError, match="INVALID_SOURCE_SPAN"):
        getattr(TextPipeline(provider(handler)), method)(request())
    assert len(calls) == 1


@pytest.mark.parametrize("failure", ["rate_limit", "timeout", "schema"])
def test_errors_propagate_without_retry_or_fallback(failure, monkeypatch):
    calls = []

    def handler(req):
        calls.append(req)
        if failure == "rate_limit":
            return httpx.Response(429)
        if failure == "timeout":
            raise httpx.ReadTimeout("private test-secret", request=req)
        return httpx.Response(200, json=envelope(
            {"private": "test-secret"}, usage={"totalTokenCount": 9}
        ))

    p = provider(handler)
    monkeypatch.setattr(p, "triage", lambda _: pytest.fail("Fallback call"))
    with pytest.raises(GeminiProviderError) as caught:
        TextPipeline(p).run_with_metadata(request())
    assert caught.value.code == {
        "rate_limit": "RATE_LIMIT", "timeout": "PROVIDER_TIMEOUT",
        "schema": "SCHEMA_VALIDATION_ERROR",
    }[failure]
    assert caught.value.retryable == (failure != "schema")
    if failure == "schema":
        assert caught.value.usage.total_tokens == 9
    assert "private" not in str(caught.value) and "test-secret" not in str(caught.value)
    assert len(calls) == 1


def test_legacy_provider_error_is_not_successful_unknown_usage():
    with pytest.raises(ProviderError, match="MOCK_FIXTURE_MISSING"):
        TextPipeline(MockProvider({})).run_with_metadata(request())


@pytest.mark.parametrize("uncertain", [False, True])
def test_run_compatibility_and_identical_safeguards(uncertain, monkeypatch):
    payload = copy.deepcopy(CASE["expected"])
    payload["language"]["uncertain"] = uncertain
    monkeypatch.setattr("app.modules.ai.orchestrator.monotonic", lambda: 1.0)
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json=envelope(payload, usage={"totalTokenCount": 5}))

    pipeline = TextPipeline(provider(handler))
    old = pipeline.run(request())
    assert type(old) is TriageResult and len(calls) == 1
    new = pipeline.run_with_metadata(request())
    assert len(calls) == 2  # one per explicitly requested execution
    assert old.model_dump() == new.result.model_dump()
    assert "usage" not in old.model_dump()
    assert old.requires_human_review and not old.verification_performed
    if uncertain:
        assert old.triage.abstained and "uncertain_language" in old.review_reasons


def test_metadata_is_call_local_across_concurrent_executions():
    def handler(req):
        text = json.loads(json.loads(req.content)["contents"][0]["parts"][0]["text"])["text"]
        payload = copy.deepcopy(CASE["expected"])
        payload["claims"] = []
        return httpx.Response(200, json=envelope(
            payload,
            usage=None if text == "unknown" else {"totalTokenCount": int(text)},
            version=None if text == "unknown" else "resolved-" + text,
        ))

    pipeline = TextPipeline(provider(handler))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(
            lambda text: pipeline.run_with_metadata(TextInput(content_id=UUID(int=1), text=text)),
            ["1", "unknown", "2"],
        ))
    assert [r.usage.total_tokens if r.usage else None for r in results] == [1, None, 2]
    assert [r.result.metadata.model_version for r in results] == ["resolved-1", None, "resolved-2"]
    assert pipeline.provider.model_version is None
