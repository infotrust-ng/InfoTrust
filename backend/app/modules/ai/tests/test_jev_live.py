"""Opt-in live contract smoke test against the real TypeSafe API.

Billable. Runs only with ``--run-live-jev`` and ``JEV_ENABLED=true`` plus
``JEV_API_KEY`` (or ``TYPESAFE_API_KEY``). It checks wire compatibility and
the safety contract on one synthetic case; it is not a quality evaluation.
"""

from __future__ import annotations

import uuid

import pytest

from app.modules.ai.config import JEVConfig
from app.modules.ai.jev_assessment import JEVAssessmentPipeline
from app.modules.ai.jev_schemas import JEVNoulQuestion, JEVSystemOneRequest
from app.modules.ai.providers.jev import JEVProviderError, create_jev_provider
from app.schemas.assessment import ClaimAssessmentInput, EvidenceContext, ProviderStatus


def _live_provider(request):
    if not request.config.getoption("--run-live-jev"):
        pytest.skip("Live JEV test disabled; pass --run-live-jev explicitly")
    provider = create_jev_provider(JEVConfig.from_env())
    if provider is None:
        pytest.fail("Live JEV test requires JEV_ENABLED=true and JEV_API_KEY", pytrace=False)
    return provider


def test_live_jev_wire_contract(request):
    provider = _live_provider(request)
    try:
        response = provider.evaluate(
            JEVSystemOneRequest(
                model=provider.model,
                state="The sky in this synthetic sentence is blue.",
                questions={"q": JEVNoulQuestion(instructions="Does the text say the sky is blue?")},
            )
        )
    except JEVProviderError as error:
        pytest.fail(f"Live JEV contract failed: {error.code} status={error.status}", pytrace=False)
    assert response.model.startswith("jev-")
    assert response.usage.input_tokens > 0


def test_live_jev_assessment_never_bypasses_review_for_high_impact(request):
    provider = _live_provider(request)
    output = JEVAssessmentPipeline(provider).assess(
        ClaimAssessmentInput(
            claim_id=uuid.UUID(int=1),
            claim_text="Synthetic test: results in Ward 99 were cancelled.",
            impact_level="high",
            context_documents=[
                EvidenceContext(id=uuid.UUID(int=2), excerpt="Synthetic notice: collation continues in Ward 99.",
                                publisher="Test", url="https://example.invalid/test")
            ],
        )
    )
    assert output.provider_status in {ProviderStatus.SUCCESS, ProviderStatus.FALLBACK}
    assert output.requires_human_review is True


def test_live_gate_skips_without_flag(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("JEV_ENABLED", "true")
    monkeypatch.setenv("JEV_API_KEY", "test-secret")
    disabled = SimpleNamespace(config=SimpleNamespace(getoption=lambda _: False))
    with pytest.raises(pytest.skip.Exception, match="disabled"):
        test_live_jev_wire_contract(disabled)


def test_live_gate_fails_loudly_without_credentials(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("JEV_ENABLED", "true")
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    enabled = SimpleNamespace(config=SimpleNamespace(getoption=lambda _: True))
    with pytest.raises(pytest.fail.Exception, match="requires"):
        test_live_jev_wire_contract(enabled)
