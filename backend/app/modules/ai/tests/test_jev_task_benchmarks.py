"""Per-task benchmark harness: dataset integrity, metrics, honest mock/live split."""

from __future__ import annotations

import pytest

from app.modules.ai.evaluation.jev_task_benchmarks import (
    TASKS,
    binary_metrics,
    choice_metrics,
    get_task_dataset,
    run_against_mock_provider,
    run_live_task_benchmarks,
    run_mock_contract_harness,
)
from app.modules.ai.providers.jev import MockJEVProvider


def test_dataset_covers_all_tasks_with_unique_ids():
    dataset = get_task_dataset()
    assert set(dataset) == set(TASKS)
    assert all(dataset[task] for task in TASKS)
    ids = [case.id for cases in dataset.values() for case in cases]
    assert len(ids) == len(set(ids))
    # Splits are separated; acceptance data exists and is disjoint from dev.
    dev = {case.id for cases in dataset.values() for case in cases if case.split == "dev"}
    acc = {case.id for cases in dataset.values() for case in cases if case.split == "acceptance"}
    assert acc and not (dev & acc)


def test_binary_metrics_perfect_and_abstention():
    perfect = binary_metrics([True, False, True], [0.95, 0.05, 0.9])
    assert perfect["precision"] == 1.0 and perfect["recall"] == 1.0 and perfect["f1"] == 1.0
    assert perfect["false_accept_rate"] == 0.0 and perfect["false_reject_rate"] == 0.0
    assert perfect["abstention_rate"] == 0.0

    abstain = binary_metrics([True, True], [0.5, 0.5])
    assert abstain["abstention_rate"] == 1.0 and abstain["selective_accuracy"] is None


def test_binary_metrics_detect_false_accept_and_reject():
    metrics = binary_metrics([False, True], [0.9, 0.1])  # both wrong
    assert metrics["false_accept_rate"] == 1.0 and metrics["false_reject_rate"] == 1.0
    assert metrics["precision"] == 0.0 and metrics["recall"] == 0.0


def test_choice_metrics_accuracy_and_abstention():
    metrics = choice_metrics(["a", "b", "c"], ["a", "b", "c"], [0.9, 0.8, 0.7])
    assert metrics["accuracy"] == 1.0 and metrics["abstention_rate"] == 0.0
    low = choice_metrics(["a", "b"], ["a", "a"], [0.4, 0.4])
    assert low["abstention_rate"] == 1.0 and low["accuracy"] is None


def test_mock_contract_harness_round_trips_every_labelled_case():
    report = run_mock_contract_harness()
    assert report["misrouted_cases"] == 0
    assert report["total_cases"] == sum(len(c) for c in get_task_dataset().values())


def test_mock_provider_smoke_reports_all_tasks_without_claiming_model_quality():
    suite = run_against_mock_provider()
    assert {report.task for report in suite.reports} == set(TASKS)
    assert "mock provider" in suite.live_status and "measured:" not in suite.live_status


def test_live_runner_refuses_mock_and_missing_providers():
    with pytest.raises(ValueError):
        run_live_task_benchmarks(MockJEVProvider())
    with pytest.raises(ValueError):
        run_live_task_benchmarks(None)
