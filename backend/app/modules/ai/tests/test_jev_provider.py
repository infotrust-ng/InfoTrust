"""TypeSafe System One provider: vendor contract conformance and failure handling.

Contract tests use the vendor's own OpenAPI examples (fixture copied verbatim from
https://api.typesafe.ai/openapi.json v0.2.0), not hand-written payloads.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.modules.ai.config import JEV_DEFAULT_ENDPOINT, JEV_DEFAULT_MODEL, JEVConfig
from app.modules.ai.jev_schemas import (
    JEVChoiceAnswer,
    JEVChoiceQuestion,
    JEVNoulAnswer,
    JEVNoulCriteria,
    JEVNoulQuestion,
    JEVScoreAnswer,
    JEVScoreQuestion,
    JEVSystemOneRequest,
    JEVSystemOneResponse,
)
from app.modules.ai.providers.jev import (
    JEVProvider,
    JEVProviderError,
    MockJEVProvider,
    create_jev_provider,
)

SECRET = "sk-test-do-not-log"
FIXTURE = json.loads(
    (Path(__file__).parents[1] / "evaluation" / "fixtures" / "jev_openapi_examples.json").read_text()
)


def _request(model: str = JEV_DEFAULT_MODEL) -> JEVSystemOneRequest:
    return JEVSystemOneRequest(
        model=model,
        state="synthetic state",
        questions={
            "q_noul": JEVNoulQuestion(instructions="Is this about billing?"),
            "q_choice": JEVChoiceQuestion(instructions="Tone?", criteria={"a": "A", "b": "B"}),
            "q_score": JEVScoreQuestion(instructions="Urgency?", criteria=["low", "mid", "high"]),
        },
    )


def _body(model: str = JEV_DEFAULT_MODEL, **overrides) -> dict:
    answers = {
        "q_noul": {"type": "noul", "noul": 0.9},
        "q_choice": {"type": "choice", "choice": "a", "confidence": 0.6,
                     "probabilities": {"a": 0.8, "b": 0.2}},
        "q_score": {"type": "score", "score": 1.7, "confidence": 0.55,
                    "legend": {"0": "low", "1": "mid", "2": "high"},
                    "probabilities": {"0": 0.1, "1": 0.1, "2": 0.8}},
    }
    answers.update(overrides)
    return {"model": model, "answers": answers, "usage": {"input_tokens": 120, "output_tokens": 12}}


class _Transport:
    """Scripted responses; records every request it receives."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


def _provider(transport: _Transport, **config) -> tuple[JEVProvider, list[float]]:
    sleeps: list[float] = []
    cfg = JEVConfig(enabled=True, api_key=SecretStr(SECRET), max_retries=2, **config)
    client = httpx.Client(transport=httpx.MockTransport(transport))
    return JEVProvider(cfg, client=client, sleep=sleeps.append), sleeps


def _ok(body: dict | None = None, **headers) -> httpx.Response:
    return httpx.Response(200, json=body or _body(), headers=headers)


# --------------------------------------------------------------------------
# Vendor contract conformance
# --------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["noul", "choice", "score"])
def test_vendor_openapi_response_examples_validate(name):
    response = JEVSystemOneResponse.model_validate(FIXTURE["responses_200"][name])
    assert response.usage.input_tokens == 120


def test_vendor_score_example_uses_keyed_probabilities_and_legend():
    answer = JEVSystemOneResponse.model_validate(FIXTURE["responses_200"]["score"]).answers["urgency"]
    assert isinstance(answer, JEVScoreAnswer)
    assert answer.probabilities == {"0": 0.1, "1": 0.1, "2": 0.8}
    assert answer.legend["2"] == "Needs attention today"


def test_vendor_choice_example_exposes_probability_separately_from_confidence():
    answer = JEVSystemOneResponse.model_validate(FIXTURE["responses_200"]["choice"]).answers["tone"]
    assert isinstance(answer, JEVChoiceAnswer)
    assert answer.confidence == 0.7
    assert answer.choice_probability == 0.8


def test_box_answers_are_not_accepted_because_this_module_never_asks_box_questions():
    with pytest.raises(ValidationError):
        JEVSystemOneResponse.model_validate(FIXTURE["responses_200"]["box"])


@pytest.mark.parametrize("name", ["noul", "choice", "score"])
def test_vendor_openapi_request_examples_round_trip_through_our_request_model(name):
    example = FIXTURE["request_examples"][name]
    assert JEVSystemOneRequest.model_validate(example).to_payload() == example


def test_request_omits_unset_noul_criteria_and_serialises_set_criteria():
    request = JEVSystemOneRequest(
        model="jev-latest",
        state={"k": "v"},
        questions={
            "plain": JEVNoulQuestion(instructions="x?"),
            "framed": JEVNoulQuestion(instructions="y?", criteria=JEVNoulCriteria(true="yes", false="no")),
        },
    )
    payload = request.to_payload()
    assert "criteria" not in payload["questions"]["plain"]
    assert payload["questions"]["framed"]["criteria"] == {"true": "yes", "false": "no"}


def test_score_rubric_is_capped_at_the_vendor_limit_of_ten_levels():
    with pytest.raises(ValidationError):
        JEVScoreQuestion(instructions="x", criteria=[str(i) for i in range(11)])


@pytest.mark.parametrize(
    "mutation",
    [
        {"q_score": {"type": "score", "score": 1.0, "confidence": 0.5, "probabilities": [0.1, 0.8, 0.1]}},
        {"q_score": {"type": "score", "score": 1.0, "confidence": 0.5, "legend": {"0": "a"},
                     "probabilities": {"0": 0.5, "1": 0.5}}},
        {"q_choice": {"type": "choice", "choice": "a", "confidence": 0.6}},
        {"q_choice": {"type": "choice", "choice": "a", "confidence": 1.4, "probabilities": {"a": 1.0}}},
        {"q_choice": {"type": "choice", "choice": "a", "confidence": 0.5, "probabilities": {"a": 0.2, "b": 0.2}}},
        {"q_noul": {"type": "noul", "noul": 1.5}},
        {"q_noul": {"type": "noul"}},
    ],
    ids=["legacy-list-probabilities", "legend-mismatch", "choice-missing-probs",
         "confidence-out-of-range", "probs-not-normalised", "noul-out-of-range", "noul-missing"],
)
def test_malformed_answers_are_rejected(mutation):
    with pytest.raises(ValidationError):
        JEVSystemOneResponse.model_validate(_body(**mutation))


def test_missing_usage_is_rejected_and_unknown_fields_are_ignored():
    body = _body()
    body.pop("usage")
    with pytest.raises(ValidationError):
        JEVSystemOneResponse.model_validate(body)
    extra = _body()
    extra["future_field"] = {"anything": True}
    extra["answers"]["q_noul"]["calibration"] = "v2"
    assert JEVSystemOneResponse.model_validate(extra).answers["q_noul"].noul == 0.9


# --------------------------------------------------------------------------
# Configuration: no silent mock fallback
# --------------------------------------------------------------------------

def test_config_has_no_mock_switch_and_defaults_to_disabled():
    assert "mock_mode" not in JEVConfig.model_fields
    config = JEVConfig()
    assert config.enabled is False and config.is_usable is False
    assert config.endpoint == JEV_DEFAULT_ENDPOINT == "https://api.typesafe.ai/v1/systemone"
    assert config.model == "jev-1.14.0"


def test_from_env_without_credentials_is_not_usable_and_never_mock(monkeypatch):
    for name in ("JEV_API_KEY", "TYPESAFE_API_KEY", "JEV_ENDPOINT", "JEV_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JEV_ENABLED", "true")
    config = JEVConfig.from_env()
    assert config.enabled is True and config.has_credentials is False
    assert create_jev_provider(config) is None


def test_from_env_prefers_backend_key_name_and_reads_sdk_name_as_fallback(monkeypatch):
    monkeypatch.setenv("JEV_ENABLED", "1")
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    monkeypatch.setenv("TYPESAFE_API_KEY", "sdk-key")
    assert JEVConfig.from_env().api_key.get_secret_value() == "sdk-key"
    monkeypatch.setenv("JEV_API_KEY", "backend-key")
    assert JEVConfig.from_env().api_key.get_secret_value() == "backend-key"


def test_config_rejects_non_https_endpoint():
    with pytest.raises(ValidationError):
        JEVConfig(endpoint="http://api.typesafe.ai/v1/systemone")


def test_create_provider_requires_enabled_and_credentials():
    assert create_jev_provider(JEVConfig(enabled=False, api_key=SecretStr("k"))) is None
    assert create_jev_provider(JEVConfig(enabled=True, api_key=SecretStr("  "))) is None
    provider = create_jev_provider(JEVConfig(enabled=True, api_key=SecretStr("k")))
    assert isinstance(provider, JEVProvider) and provider.mock is False


# --------------------------------------------------------------------------
# Failure handling
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("config", "code"),
    [({"enabled": False, "api_key": SecretStr(SECRET)}, "DISABLED"),
     ({"enabled": True}, "MISSING_CREDENTIALS"),
     ({"enabled": True, "api_key": SecretStr("   ")}, "MISSING_CREDENTIALS")],
)
def test_unusable_configuration_fails_before_any_network_call(config, code):
    transport = _Transport(_ok())
    provider = JEVProvider(JEVConfig(**config), client=httpx.Client(transport=httpx.MockTransport(transport)))
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert error.value.code == code
    assert transport.requests == []


def test_success_sends_bearer_auth_and_spec_payload_and_captures_request_id():
    transport = _Transport(_ok(**{"x-typesafe-request-id": "req_123"}))
    provider, _ = _provider(transport)
    response = provider.evaluate(_request())
    sent = transport.requests[0]
    assert sent.url == JEV_DEFAULT_ENDPOINT
    assert sent.headers["authorization"] == f"Bearer {SECRET}"
    assert json.loads(sent.content) == _request().to_payload()
    assert response.request_id == "req_123"
    assert response.model == JEV_DEFAULT_MODEL


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (401, {"detail": "Invalid API key"}, "AUTHENTICATION_FAILED"),
        (403, {"detail": "forbidden"}, "PERMISSION_DENIED"),
        (404, {"detail": "Not Found"}, "ENDPOINT_NOT_FOUND"),
        (400, {"detail": {"code": "max_tokens_exceeded"}}, "CONTEXT_LENGTH_EXCEEDED"),
        (400, {"detail": "invalid UTF-8"}, "BAD_REQUEST"),
        (413, {"detail": "too large"}, "REQUEST_TOO_LARGE"),
        (415, {"detail": "bad encoding"}, "UNSUPPORTED_ENCODING"),
        (422, {"detail": [{"loc": ["body", "model"], "msg": "unknown model", "type": "value_error"}]},
         "UNSUPPORTED_MODEL"),
        (422, {"detail": [{"loc": ["body", "state"], "msg": "Field required", "type": "missing"}]},
         "REQUEST_REJECTED"),
    ],
)
def test_non_retryable_statuses_map_to_typed_errors_without_retry(status, body, code):
    transport = _Transport(httpx.Response(status, json=body, headers={"x-typesafe-request-id": "r1"}))
    provider, sleeps = _provider(transport)
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert (error.value.code, error.value.status, error.value.retryable) == (code, status, False)
    assert error.value.request_id == "r1"
    assert len(transport.requests) == 1 and sleeps == []
    assert SECRET not in str(error.value) and "Invalid API key" not in str(error.value)


@pytest.mark.parametrize(("status", "code"), [(429, "RATE_LIMITED"), (529, "OVERLOADED"), (503, "SERVER_ERROR")])
def test_retryable_statuses_retry_with_bounded_backoff_then_fail_typed(status, code):
    transport = _Transport(httpx.Response(status, json={"detail": "busy"}))
    provider, sleeps = _provider(transport)
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert error.value.code == code and error.value.retryable is True
    assert len(transport.requests) == 3
    assert len(sleeps) == 2 and all(0 < wait <= 2.0 for wait in sleeps)


def test_rate_limit_honours_retry_after_up_to_the_configured_cap_then_succeeds():
    transport = _Transport(
        httpx.Response(429, headers={"retry-after": "1.5"}),
        httpx.Response(429, headers={"retry-after": "60"}),
        _ok(),
    )
    provider, sleeps = _provider(transport)
    assert provider.evaluate(_request()).model == JEV_DEFAULT_MODEL
    assert sleeps == [1.5, 2.0]


@pytest.mark.parametrize(
    ("exc", "code"),
    [(httpx.ReadTimeout("slow"), "TIMEOUT"), (httpx.ConnectError("refused"), "NETWORK_ERROR")],
)
def test_transport_failures_retry_then_raise_typed_error(exc, code):
    transport = _Transport(exc)
    provider, sleeps = _provider(transport)
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert error.value.code == code
    assert len(transport.requests) == 3 and len(sleeps) == 2


def test_timeout_then_success_recovers():
    transport = _Transport(httpx.ReadTimeout("slow"), _ok())
    provider, _ = _provider(transport)
    assert provider.evaluate(_request()).answers["q_noul"].noul == 0.9


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(200, content=b"not json"), "INVALID_RESPONSE"),
        (httpx.Response(200, json={"answers": {}}), "INVALID_RESPONSE"),
        (httpx.Response(200, json=_body(q_score={"type": "score", "score": 1, "confidence": 0.5,
                                                 "probabilities": [0.2, 0.6, 0.2]})), "INVALID_RESPONSE"),
        (httpx.Response(200, json={k: v for k, v in _body().items() if k != "usage"}), "INVALID_RESPONSE"),
        (httpx.Response(200, json=_body(model="jev-1.13.0")), "MODEL_MISMATCH"),
    ],
    ids=["not-json", "missing-fields", "legacy-score-shape", "missing-usage", "model-mismatch"],
)
def test_malformed_or_mismatched_success_bodies_are_rejected_without_retry(response, code):
    transport = _Transport(response)
    provider, sleeps = _provider(transport)
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert error.value.code == code
    assert len(transport.requests) == 1 and sleeps == []


def test_alias_request_accepts_the_versioned_model_that_answered():
    transport = _Transport(_ok(_body(model="jev-1.14.0")))
    provider, _ = _provider(transport, model="jev-latest")
    assert provider.evaluate(_request("jev-latest")).model == "jev-1.14.0"


@pytest.mark.parametrize(
    ("answers", "code"),
    [
        ({"q_noul": {"type": "noul", "noul": 0.9}}, "ANSWER_SET_MISMATCH"),
        ({**_body()["answers"], "extra": {"type": "noul", "noul": 0.1}}, "ANSWER_SET_MISMATCH"),
        ({**_body()["answers"], "q_noul": {"type": "choice", "choice": "a", "confidence": 1.0,
                                           "probabilities": {"a": 1.0}}}, "ANSWER_TYPE_MISMATCH"),
        ({**_body()["answers"], "q_choice": {"type": "choice", "choice": "zzz", "confidence": 1.0,
                                             "probabilities": {"zzz": 1.0}}}, "ANSWER_OUTSIDE_CRITERIA"),
        ({**_body()["answers"], "q_score": {"type": "score", "score": 3.0, "confidence": 1.0,
                                            "legend": {"3": "x"}, "probabilities": {"3": 1.0}}},
         "ANSWER_OUTSIDE_CRITERIA"),
    ],
    ids=["missing-answer", "unrequested-answer", "wrong-type", "choice-outside", "score-level-outside"],
)
def test_answers_must_match_the_questions_asked(answers, code):
    body = {"model": JEV_DEFAULT_MODEL, "answers": answers, "usage": {"input_tokens": 1, "output_tokens": 0}}
    provider, _ = _provider(_Transport(_ok(body)))
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert error.value.code == code


def test_oversized_response_is_rejected_before_parsing():
    huge = httpx.Response(200, content=b"{" + b" " * 5000 + b"}", headers={"content-type": "application/json"})
    provider, _ = _provider(_Transport(huge), max_response_bytes=1024)
    with pytest.raises(JEVProviderError) as error:
        provider.evaluate(_request())
    assert error.value.code == "RESPONSE_TOO_LARGE"


def test_errors_are_not_logged_with_secrets_or_bodies(caplog):
    provider, _ = _provider(_Transport(httpx.Response(401, json={"detail": "leaky detail"})))
    with pytest.raises(JEVProviderError):
        provider.evaluate(_request())
    assert SECRET not in caplog.text and "leaky detail" not in caplog.text


# --------------------------------------------------------------------------
# Mock provider is a test double only
# --------------------------------------------------------------------------

def test_mock_provider_default_answers_are_spec_shaped_and_uncertain():
    mock = MockJEVProvider()
    response = mock.evaluate(_request())
    assert mock.mock is True and len(mock.recorded_requests) == 1
    assert isinstance(response.answers["q_noul"], JEVNoulAnswer) and response.answers["q_noul"].noul == 0.5
    choice = response.answers["q_choice"]
    assert isinstance(choice, JEVChoiceAnswer) and choice.confidence == 0.0
    assert isinstance(response.answers["q_score"], JEVScoreAnswer)
