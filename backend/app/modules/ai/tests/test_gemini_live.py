"""Optional live schema/transport smoke test, not a linguistic quality evaluation."""

import os
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.gemini import GeminiProvider, GeminiProviderError
from app.modules.ai.schemas import ModelTriage, TextInput


def test_live_gemini_contract(request):
    if not request.config.getoption("--run-live-gemini"):
        pytest.skip("Live Gemini test disabled; pass --run-live-gemini explicitly")
    if not all(
        os.environ.get(name, "").strip() for name in ("GEMINI_API_KEY", "GEMINI_MODEL")
    ):
        pytest.fail(
            "Explicit live test requires GEMINI_API_KEY and GEMINI_MODEL", pytrace=False
        )
    try:
        config = GeminiConfig.from_env()
    except (KeyError, ValidationError):
        pytest.fail("Invalid live Gemini configuration", pytrace=False)
    provider = GeminiProvider(config)
    try:
        result = provider.triage_with_metadata(
            TextInput(
                content_id=UUID(int=1),
                text="This is a synthetic test sentence about a blue chair.",
            )
        )
    except GeminiProviderError as error:
        pytest.fail(f"Live Gemini contract failed: {error.code}", pytrace=False)
    if not isinstance(result.triage, ModelTriage) or provider.mock:
        pytest.fail("Live Gemini contract returned invalid result", pytrace=False)
    if result.usage is None or result.usage.total_tokens is None:
        pytest.fail("Live Gemini contract omitted total token usage", pytrace=False)


def test_live_gate_skips_even_with_credentials(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    disabled = SimpleNamespace(config=SimpleNamespace(getoption=lambda _: False))
    with pytest.raises(pytest.skip.Exception, match="disabled"):
        test_live_gemini_contract(disabled)


@pytest.mark.parametrize("configured", [False, True])
def test_live_gate_rejects_bad_configuration(monkeypatch, configured):
    from types import SimpleNamespace

    if configured:
        monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
        monkeypatch.setenv("GEMINI_MODEL", "../invalid-model")
    else:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GEMINI_MODEL", raising=False)
    enabled = SimpleNamespace(config=SimpleNamespace(getoption=lambda _: True))
    with pytest.raises(pytest.fail.Exception, match="configuration|requires"):
        test_live_gemini_contract(enabled)
