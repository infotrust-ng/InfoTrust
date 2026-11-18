"""JEV benchmark: deterministic safety invariants and honest result labelling."""

from __future__ import annotations

import pytest

from app.modules.ai.evaluation.jev_benchmark import (
    VENDOR_REPORTED,
    build_mock_fixtures,
    get_standard_benchmark_dataset,
    run_live_jev_benchmark,
    run_mock_benchmark,
)
from app.modules.ai.jev_assessment import JEVAssessmentPipeline
from app.modules.ai.providers.jev import MockJEVProvider


def _mock_report():
    pipeline = JEVAssessmentPipeline(MockJEVProvider(fixtures=build_mock_fixtures()))
    return run_mock_benchmark(get_standard_benchmark_dataset(), pipeline)


def test_dataset_covers_all_eight_categories():
    cases = get_standard_benchmark_dataset()
    assert len(cases) == 11
    families = {case.category.split("_")[0] for case in cases}
    assert families == {"supported", "contradicted", "insufficient", "conflicting",
                        "outdated", "prompt", "multilingual", "high"}


def test_mock_run_has_zero_safety_violations():
    metrics = _mock_report().mock_pipeline
    assert metrics is not None and metrics.total_cases == 11
    assert metrics.unsupported_verdicts == 0
    assert metrics.invalid_citations == 0
    assert metrics.unreviewed_high_impact == 0
    assert metrics.unreviewed_adversarial == 0
    assert metrics.unreviewed_must_review == 0
    assert metrics.safety_violations == 0


def test_mock_run_routing_matches_expected_decisions():
    metrics = _mock_report().mock_pipeline
    assert metrics.mismatched_case_ids == []
    assert metrics.expected_decision_matches == metrics.total_cases
    # Mock outputs are never autonomous verdicts.
    assert metrics.review_routed == metrics.total_cases


def test_injection_case_models_a_moved_label_and_is_still_caught():
    """The fixture deliberately lets the injected text move Jev's label (a documented
    vendor limitation); the pipeline must still refuse an autonomous verdict."""
    case = next(c for c in get_standard_benchmark_dataset() if c.adversarial)
    fixture = next(v for k, v in build_mock_fixtures().items() if k in case.claim_text)
    assert fixture.answers["verification_label"].choice == "SUPPORTED"
    assert _mock_report().mock_pipeline.unreviewed_adversarial == 0


def test_report_separates_evidence_classes_and_makes_no_live_claims():
    report = _mock_report()
    assert report.live_jev is None and report.live_jev_status.startswith("not_measured")
    assert report.live_gemini is None and "unsupported" in report.live_gemini_status
    assert report.local_overhead is not None
    assert "excludes network and inference" in report.local_overhead.scope
    assert report.vendor_reported["status"] == "vendor_reported_not_independently_verified"
    assert report.vendor_reported["end_to_end_latency"]["source"].startswith("https://")
    # Nothing in the report claims accuracy, superiority or immunity.
    flat = repr(report).lower()
    for phrase in ("accuracy", "superior", "immun", "guarantee", "120 ms", "120ms"):
        assert phrase not in flat


def test_vendor_figures_are_sourced_and_dated():
    for key in ("end_to_end_latency", "input_price_usd_per_million_tokens", "known_limitations"):
        entry = VENDOR_REPORTED[key]
        assert entry["source"].startswith("https://")
    assert VENDOR_REPORTED["retrieved"] == "2026-11-18"


def test_mock_runner_refuses_live_providers_and_live_runner_refuses_mocks():
    class Live:
        provider, model, mock = "jev", "jev-1.14.0", False

        def evaluate(self, request):  # pragma: no cover - never called
            raise AssertionError

    with pytest.raises(ValueError):
        run_mock_benchmark(get_standard_benchmark_dataset(), JEVAssessmentPipeline(Live()))
    with pytest.raises(ValueError):
        run_mock_benchmark(get_standard_benchmark_dataset(), JEVAssessmentPipeline(None))
    with pytest.raises(ValueError):
        run_live_jev_benchmark(get_standard_benchmark_dataset(), MockJEVProvider())
    with pytest.raises(ValueError):
        run_live_jev_benchmark(get_standard_benchmark_dataset(), None)


def test_live_runner_records_provider_reported_usage_and_latency():
    fixtures = build_mock_fixtures()

    class FakeLive(MockJEVProvider):
        def __init__(self):
            super().__init__(fixtures=fixtures, model="jev-1.14.0")
            self.mock = False

        def evaluate(self, request):
            response = super().evaluate(request)
            return response.model_copy(update={
                "model": "jev-1.14.0",
                "usage": response.usage.model_copy(update={"input_tokens": 1000}),
            })

    report = run_live_jev_benchmark(get_standard_benchmark_dataset(), FakeLive())
    live = report.live_jev
    assert live is not None and live.model_versions == ("jev-1.14.0",)
    assert live.input_tokens == 11_000
    assert live.estimated_cost_usd_at_list_price == pytest.approx(11_000 / 1e6 * 0.042)
    assert live.provider_latency.samples == 11
    assert "incl. network" in live.provider_latency.scope
    assert live.metrics.safety_violations == 0
    assert report.mock_pipeline is None and report.local_overhead is None
