"""Resilience and cost-accounting behaviours of the live System One provider."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from app.modules.ai.config import JEVConfig
from app.modules.ai.jev_schemas import JEVNoulQuestion, JEVSystemOneRequest, JEVUsage
from app.modules.ai.providers.jev import JEV_ERROR_CODES, JEVProvider, JEVProviderError, estimated_cost_usd


def _request(state: str = "hello") -> JEVSystemOneRequest:
    return JEVSystemOneRequest(
        model="jev-1.14.0",
        state={"text": state},
        questions={"q": JEVNoulQuestion(instructions="Is `state.text` true?")},
    )


def test_estimated_cost_usd_uses_input_price_and_free_output():
    usage = JEVUsage(input_tokens=1_000_000, output_tokens=500_000)
    assert estimated_cost_usd(usage) == pytest.approx(0.042)
    assert estimated_cost_usd(JEVUsage(input_tokens=0, output_tokens=0)) == 0.0


def test_request_size_guard_rejects_oversized_bodies_before_sending():
    provider = JEVProvider(JEVConfig(enabled=True, api_key=SecretStr("k"), max_request_bytes=1024))
    with pytest.raises(JEVProviderError) as exc:
        provider.evaluate(_request(state="x" * 10_000))
    assert exc.value.code == "REQUEST_TOO_LARGE"


def test_concurrency_limit_is_a_registered_error_code():
    assert "CONCURRENCY_LIMIT" in JEV_ERROR_CODES


def test_concurrency_config_is_validated():
    with pytest.raises(ValidationError):
        JEVConfig(enabled=True, api_key=SecretStr("k"), max_concurrency=0)


def test_evaluate_releases_concurrency_slot():
    import httpx

    body = {
        "model": "jev-1.14.0",
        "answers": {"q": {"type": "noul", "noul": 0.9}},
        "usage": {"input_tokens": 3, "output_tokens": 1},
    }
    provider = JEVProvider(
        JEVConfig(enabled=True, api_key=SecretStr("k"), max_concurrency=1),
        client=httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))),
    )
    # Two sequential evaluations must both succeed: the semaphore slot is released.
    assert provider.evaluate(_request()).answers["q"].noul == 0.9
    assert provider.evaluate(_request()).answers["q"].noul == 0.9
