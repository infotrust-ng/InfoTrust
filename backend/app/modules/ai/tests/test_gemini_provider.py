"""Synthetic transport contracts: no network or model-quality claims."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

import httpx
import pytest

from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.gemini import GeminiProvider, GeminiProviderError
from app.modules.ai.schemas import ModelTriage, TextInput

CASE = json.loads(
    (Path(__file__).parents[1] / "evaluation/fixtures/text.json").read_text()
)[0]
USAGE = {
    "promptTokenCount": 12,
    "candidatesTokenCount": 7,
    "totalTokenCount": 23,
    "cachedContentTokenCount": 3,
    "thoughtsTokenCount": 4,
    "toolUsePromptTokenCount": 0,
}


def request(text=None):
    return TextInput(content_id=UUID(int=1), text=text or CASE["text"])


def envelope():
    return {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "role": "model",
                    "parts": [{"text": json.dumps(CASE["expected"])}],
                },
            }
        ],
        "usageMetadata": dict(USAGE),
        "modelVersion": "test-model-001",
    }


def provider(body, **config):
    return GeminiProvider(
        GeminiConfig(api_key="test-secret", model="test-model", **config),
        httpx.MockTransport(lambda _: httpx.Response(200, content=json.dumps(body))),
    )


def assert_error(body, code, usage=True):
    with pytest.raises(GeminiProviderError) as caught:
        provider(body).triage(request())
    error = caught.value
    assert isinstance(error, ProviderError)
    assert error.code == code
    assert not error.retryable
    assert str(error) == code
    assert (error.usage is not None) == usage
    if usage:
        assert error.usage.total_tokens == 23
    return error


def test_success_usage_and_existing_return_contract():
    p = provider(envelope())
    result = p.triage_with_metadata(request())
    assert isinstance(p.triage(request()), ModelTriage)
    assert result.triage == ModelTriage.model_validate(CASE["expected"])
    assert result.model_version == "test-model-001"
    assert result.usage.model_dump() == {
        "prompt_tokens": 12,
        "output_tokens": 7,
        "total_tokens": 23,
        "cached_tokens": 3,
        "thought_tokens": 4,
        "tool_prompt_tokens": 0,
    }
    assert not p.mock


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {"promptTokenCount": 0},
        {
            "promptTokenCount": 12,
            "futureMetadata": "ignored",
            "promptTokensDetails": [],
        },
    ],
)
def test_optional_partial_usage(usage):
    body = envelope()
    body["usageMetadata"] = usage
    result = provider(body).triage_with_metadata(request())
    if usage is None:
        assert result.usage is None
    else:
        assert result.usage.prompt_tokens == usage.get("promptTokenCount")
        assert result.usage.total_tokens is None  # never fabricate a total


def test_absent_metadata():
    body = envelope()
    del body["usageMetadata"], body["modelVersion"]
    result = provider(body).triage_with_metadata(request())
    assert result.usage is None and result.model_version is None


@pytest.mark.parametrize("bad", [-1, True, 1.5, "12", [], {}])
@pytest.mark.parametrize("field", list(USAGE))
def test_invalid_usage_is_not_reported(field, bad):
    body = envelope()
    body["usageMetadata"][field] = bad
    assert_error(body, "MALFORMED_RESPONSE", usage=False)


@pytest.mark.parametrize(
    "reason", ["SAFETY", "OTHER", "BLOCKLIST", "PROHIBITED_CONTENT", "NEW_BLOCK"]
)
def test_prompt_block_before_missing_candidates(reason):
    assert_error(
        {
            "promptFeedback": {"blockReason": reason, "blockReasonMessage": "private"},
            "usageMetadata": USAGE,
        },
        "BLOCKED_RESPONSE",
    )


@pytest.mark.parametrize(
    "reason",
    [
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "IMAGE_SAFETY",
        "ESCALATION",
        "PUP_LIMITED_DISABLED",
    ],
)
def test_candidate_block_never_returns_partial_content(reason):
    body = envelope()
    body["candidates"][0].update(finishReason=reason, finishMessage="private")
    assert_error(body, "BLOCKED_RESPONSE")


@pytest.mark.parametrize("reason", ["MAX_TOKENS", "CONTINUATION"])
def test_truncation_rejected_even_when_json_is_complete(reason):
    body = envelope()
    body["candidates"][0]["finishReason"] = reason
    assert_error(body, "TRUNCATED_RESPONSE")


@pytest.mark.parametrize(
    "reason",
    [
        None,
        "",
        "FINISH_REASON_UNSPECIFIED",
        "OTHER",
        "LANGUAGE",
        "UNEXPECTED_TOOL_CALL",
        "FUTURE_REASON",
    ],
)
def test_unfinished_or_unknown_finish_reason(reason):
    body = envelope()
    body["candidates"][0]["finishReason"] = reason
    assert_error(body, "INCOMPLETE_RESPONSE")


@pytest.mark.parametrize("candidates", [None, []])
def test_empty_candidates(candidates):
    assert_error({"candidates": candidates, "usageMetadata": USAGE}, "EMPTY_RESPONSE")


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        "private",
        1,
        True,
        {"candidates": {}},
        {"candidates": [None]},
        {"candidates": [1]},
        {"candidates": [[], {}]},
        {"promptFeedback": []},
        {"promptFeedback": {"blockReason": []}},
        {"candidates": [{"finishReason": []}]},
        {"usageMetadata": []},
    ],
)
def test_malformed_envelopes_are_sanitized(body):
    assert_error(body, "MALFORMED_RESPONSE", usage=False)


@pytest.mark.parametrize(
    "content",
    [
        None,
        {"parts": []},
        {"parts": [{"text": "  "}]},
        {"parts": [{"text": "private thought", "thought": True}]},
    ],
)
def test_empty_content(content):
    body = envelope()
    body["candidates"][0]["content"] = content
    assert_error(body, "EMPTY_RESPONSE")


@pytest.mark.parametrize(
    "content",
    [
        [],
        "private",
        {},
        {"parts": None},
        {"parts": [None]},
        {"parts": [{"text": 2}]},
        {"parts": [{"functionCall": {"name": "publish"}}]},
        {"parts": [{"text": "{}", "inlineData": {}}]},
        {"parts": [{"text": "{}", "thought": "false"}]},
    ],
)
def test_malformed_parts(content):
    body = envelope()
    body["candidates"][0]["content"] = content
    assert_error(body, "MALFORMED_RESPONSE")


def test_text_parts_combined_thoughts_excluded():
    body = envelope()
    text = body["candidates"][0]["content"]["parts"][0]["text"]
    body["candidates"][0]["content"]["parts"] = [
        {"text": "private reasoning", "thought": True},
        {"text": text[:30], "thoughtSignature": "opaque-signature"},
        {"text": text[30:]},
    ]
    result = provider(body).triage_with_metadata(request())
    assert result.triage == ModelTriage.model_validate(CASE["expected"])
    assert "private reasoning" not in result.model_dump_json()
    assert "opaque-signature" not in result.model_dump_json()


@pytest.mark.parametrize(
    "text",
    ["not json", "```json\n{}\n```", '{"a":', '{"a":1,"a":2}', '{"a":NaN}', "[" * 2000],
)
def test_invalid_structured_json(text):
    body = envelope()
    body["candidates"][0]["content"]["parts"] = [{"text": text}]
    assert_error(body, "MALFORMED_RESPONSE")


@pytest.mark.parametrize(
    "kind",
    ["missing", "extra", "coercion", "range", "enum", "invariant", "null", "list"],
)
def test_structured_schema_failure(kind):
    payload = copy.deepcopy(CASE["expected"])
    if kind == "missing":
        del payload["language"]
    elif kind == "extra":
        payload["publish"] = True
    elif kind == "coercion":
        payload["abstained"] = "false"
    elif kind == "range":
        payload["language"]["confidence"] = 2
    elif kind == "enum":
        payload["language"]["primary"] = "invented"
    elif kind == "invariant":
        payload["language"]["mixed"] = True
    elif kind == "null":
        payload = None
    else:
        payload = []
    body = envelope()
    body["candidates"][0]["content"]["parts"] = [{"text": json.dumps(payload)}]
    assert_error(body, "SCHEMA_VALIDATION_ERROR")


@pytest.mark.parametrize(
    "raw,code",
    [
        (b"", "EMPTY_RESPONSE"),
        (b"  ", "EMPTY_RESPONSE"),
        (b"\xff", "MALFORMED_RESPONSE"),
        (b'{"candidates":[],"candidates":[]}', "MALFORMED_RESPONSE"),
        (b"{", "MALFORMED_RESPONSE"),
        (b"[" * 2000, "MALFORMED_RESPONSE"),
    ],
)
def test_raw_response_failures(raw, code):
    p = GeminiProvider(
        GeminiConfig(api_key="test-secret", model="test-model"),
        httpx.MockTransport(lambda _: httpx.Response(200, content=raw)),
    )
    with pytest.raises(ProviderError) as caught:
        p.triage(request())
    assert caught.value.code == code


@pytest.mark.parametrize(
    "exception,code",
    [
        (httpx.ReadTimeout, "PROVIDER_TIMEOUT"),
        (httpx.ConnectError, "PROVIDER_UNAVAILABLE"),
        (httpx.RemoteProtocolError, "PROVIDER_UNAVAILABLE"),
        (httpx.DecodingError, "PROVIDER_UNAVAILABLE"),
    ],
)
def test_transport_errors_do_not_leak(exception, code, caplog):
    def handler(req):
        raise exception("test-secret private response", request=req)

    p = GeminiProvider(
        GeminiConfig(api_key="test-secret", model="test-model"),
        httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderError) as caught:
        p.triage(request())
    assert caught.value.code == code and caught.value.retryable
    assert caught.value.__suppress_context__
    assert "test-secret" not in str(caught.value) + caplog.text
    assert "private response" not in str(caught.value) + caplog.text


def test_validation_diagnostics_do_not_leak(caplog):
    body = envelope()
    body["candidates"][0]["content"]["parts"] = [
        {"text": '{"private-content":"test-secret"}'}
    ]
    error = assert_error(body, "SCHEMA_VALIDATION_ERROR")
    assert error.__suppress_context__
    assert "private-content" not in str(error) + repr(error) + caplog.text
    assert "test-secret" not in str(error) + repr(error) + caplog.text


def test_config_forwarding_and_no_automatic_retries():
    calls = []

    def handler(req):
        calls.append(req)
        assert req.url.path.endswith("/configured-model:generateContent")
        assert set(req.extensions["timeout"].values()) == {2.5}
        assert json.loads(req.content)["generationConfig"]["maxOutputTokens"] == 512
        return httpx.Response(429, text="test-secret private response")

    p = GeminiProvider(
        GeminiConfig(
            api_key="test-secret",
            model="configured-model",
            timeout_seconds=2.5,
            max_output_tokens=512,
        ),
        httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderError) as caught:
        p.triage(request())
    assert caught.value.code == "RATE_LIMIT" and len(calls) == 1


def test_blank_credentials_never_send_request():
    def handler(_):
        pytest.fail("Blank credentials must not reach transport")

    p = GeminiProvider(
        GeminiConfig(api_key="  ", model="test-model"), httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError, match="CONFIGURATION_ERROR"):
        p.triage(request())


def test_usage_does_not_leak_between_concurrent_calls():
    def handler(req):
        text = json.loads(json.loads(req.content)["contents"][0]["parts"][0]["text"])[
            "text"
        ]
        body = envelope()
        if text == "absent":
            del body["usageMetadata"]
        else:
            body["usageMetadata"] = {"promptTokenCount": int(text)}
        return httpx.Response(200, json=body)

    p = GeminiProvider(
        GeminiConfig(api_key="test-secret", model="test-model"),
        httpx.MockTransport(handler),
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda text: p.triage_with_metadata(request(text)),
                ["1", "2", "absent", "3"],
            )
        )
    assert [r.usage.prompt_tokens if r.usage else None for r in results] == [
        1,
        2,
        None,
        3,
    ]
    assert p.model_version is None  # no mutable last-call metadata


def test_usage_does_not_leak_into_later_transport_failure():
    calls = []

    def handler(_):
        calls.append(1)
        return (
            httpx.Response(200, json=envelope())
            if len(calls) == 1
            else httpx.Response(503)
        )

    p = GeminiProvider(
        GeminiConfig(api_key="test-secret", model="test-model"),
        httpx.MockTransport(handler),
    )
    assert p.triage_with_metadata(request()).usage.total_tokens == 23
    with pytest.raises(GeminiProviderError) as caught:
        p.triage(request())
    assert caught.value.usage is None


@pytest.mark.parametrize("overflow", [False, True])
def test_stream_size_boundary_and_cleanup(overflow):
    raw = json.dumps(envelope()).encode()
    limit = max(1024, len(raw))
    raw += b" " * (limit - len(raw) + int(overflow))

    class ChunkedBody(httpx.SyncByteStream):
        closed = False

        def __iter__(self):
            for index in range(0, len(raw), 100):
                yield raw[index : index + 100]

        def close(self):
            self.closed = True

    stream = ChunkedBody()
    p = GeminiProvider(
        GeminiConfig(
            api_key="test-secret", model="test-model", max_response_bytes=limit
        ),
        httpx.MockTransport(lambda _: httpx.Response(200, stream=stream)),
    )
    if overflow:
        with pytest.raises(ProviderError, match="RESPONSE_TOO_LARGE"):
            p.triage(request())
    else:
        assert isinstance(p.triage(request()), ModelTriage)
    assert stream.closed


@pytest.mark.parametrize("version", [123, "", "private content\n", "x" * 129])
def test_invalid_model_version(version):
    body = envelope()
    body["modelVersion"] = version
    assert_error(body, "MALFORMED_RESPONSE")


def test_multiple_candidates_are_not_silently_selected():
    body = envelope()
    body["candidates"].append(copy.deepcopy(body["candidates"][0]))
    assert_error(body, "MALFORMED_RESPONSE")
