"""Smoke tests for the deterministic RAG evaluation infrastructure.

These validate the harness and metrics, not retrieval quality thresholds.
"""

import sys
from pathlib import Path

RAG_DIR = Path(__file__).parent / "rag"
if str(RAG_DIR) not in sys.path:
    sys.path.insert(0, str(RAG_DIR))

import cases_dev  # noqa: E402
import cases_heldout  # noqa: E402
import run_eval  # noqa: E402
import run_phase2_eval  # noqa: E402


def test_dev_and_heldout_cases_are_disjoint():
    dev = {case["id"] for case in cases_dev.CASES}
    heldout = {case["id"] for case in cases_heldout.CASES}
    assert dev
    assert heldout
    assert dev.isdisjoint(heldout)


def test_expected_evidence_ids_exist_in_corpus():
    known = set(run_eval.DOC_BY_KEY) | set(run_eval.REPORT_BY_KEY)
    for case in cases_dev.CASES + cases_heldout.CASES:
        missing = set(case["expected_evidence"]) - known
        assert not missing, f"{case['id']} references unknown evidence: {missing}"


def test_metric_helpers_are_deterministic():
    assert run_eval.ndcg_at_k(["a"], ["a", "b"]) == 1.0
    assert run_eval.ndcg_at_k(["a", "b"], ["a", "b"]) == 1.0
    assert run_eval.ndcg_at_k(["a"], ["b", "a"]) < 1.0
    assert run_eval.ndcg_at_k([], ["a"]) is None


def test_small_eval_run_reports_required_metrics():
    cases = cases_dev.CASES[:3]
    maps = run_eval.evidence_maps()
    first = run_eval.run_condition(cases, maps, include_noise=False)
    second = run_eval.run_condition(cases, maps, include_noise=False)
    stable_keys = [
        key for key in first["overall"]
        if key not in ("retrieval_latency_ms", "end_to_end_latency_ms")
    ]
    assert {key: first["overall"][key] for key in stable_keys} == {
        key: second["overall"][key] for key in stable_keys
    }
    overall = first["overall"]
    for key in (
        "recall_at_k", "precision_at_k", "mrr", "ndcg_at_k",
        "multi_passage_successes", "abstention_accuracy",
        "citation_validity", "retrieval_latency_ms",
        "end_to_end_latency_ms",
    ):
        assert key in overall
    assert overall["citation_validity"] is None
    assert overall["end_to_end_latency_ms"] is None
    assert len(first["rows"]) == len(cases)


def test_phase2_gate_smoke_reports_gate_metrics():
    cases = cases_dev.CASES[:3]
    maps = run_eval.evidence_maps()
    result = run_phase2_eval.run_condition(cases, maps, include_noise=False)
    overall = result["overall"]
    assert overall["cases"] == 3
    for key in (
        "retrieval_recall_at_k", "gate_answerable_acceptance_rate",
        "false_abstention", "unanswerable_false_acceptance",
        "abstention_recall", "abstention_precision",
        "multi_passage_successes", "stale_evidence_eligible",
        "unreviewed_evidence_eligible", "retrieval_latency_ms",
        "gate_latency_ms", "citation_validity",
    ):
        assert key in overall
    assert len(result["rows"]) == 3
