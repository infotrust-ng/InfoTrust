"""Phase-1 evaluation foundation: schema, metrics, refusal semantics and candidate pool.

These tests use explicit synthetic fixtures and temporary files only; they never
claim benchmark results and never touch a production database.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
EVAL_DIR = HERE.parents[0] / "evals" / "retrieval_v2"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import metrics  # noqa: E402
import schema  # noqa: E402


def reviewed_case(**overrides):
    case = {
        "case_id": "RET-0001",
        "question": "When do polling units open for accreditation?",
        "language": "en",
        "as_of": "2026-12-13T00:00:00Z",
        "slices": ["answerable_official"],
        "expected_evidence": ["D_inec_regs_2026"],
        "expected_spans": [{"document_id": "D_inec_regs_2026", "start": 0, "end": 24, "quote": "Between 8:00am and 8:30am"}],
        "expected_outcome": "answered",
        "expected_abstention": False,
        "citation_labels": [],
        "review": {"status": "human_reviewed", "annotator_ids": ["reviewer-a", "reviewer-b"],
                   "reviewed_at": "2026-12-14T10:00:00Z", "agreement": "2/2"},
    }
    case.update(overrides)
    return case


# --- schema -------------------------------------------------------------------


def test_valid_reviewed_case_parses():
    case = schema.parse_case(reviewed_case(), 1)
    assert case.case_id == "RET-0001"
    assert case.review.status == "human_reviewed"
    assert schema.summarize([case])["reviewed"] == 1


def test_abstention_case_with_evidence_is_rejected():
    bad = reviewed_case(expected_outcome="insufficient_evidence", expected_abstention=True)
    with pytest.raises(schema.SchemaError, match="must not expect evidence"):
        schema.parse_case(bad, 1)


def test_span_must_reference_expected_evidence():
    bad = reviewed_case(expected_spans=[{"document_id": "unknown-doc", "start": 0, "end": 5, "quote": "hello"}])
    with pytest.raises(schema.SchemaError, match="not in expected_evidence"):
        schema.parse_case(bad, 1)


def test_reviewed_case_requires_annotator_and_timestamp():
    bad = reviewed_case(review={"status": "human_reviewed", "annotator_ids": [], "reviewed_at": ""})
    with pytest.raises(schema.SchemaError):
        schema.parse_case(bad, 1)


def test_unknown_language_and_duplicate_ids_are_rejected(tmp_path):
    with pytest.raises(schema.SchemaError, match="unsupported language"):
        schema.parse_case(reviewed_case(language="fr"), 1)
    path = tmp_path / "cases.jsonl"
    path.write_text(json.dumps(reviewed_case()) + "\n" + json.dumps(reviewed_case()) + "\n", encoding="utf-8")
    with pytest.raises(schema.SchemaError, match="duplicate case_id"):
        schema.load_cases(path)


def test_unreviewed_datasets_are_refused():
    draft = schema.parse_case(reviewed_case(review={"status": "agent_draft", "annotator_ids": [],
                                                    "reviewed_at": ""}), 1)
    reviewed = schema.parse_case(reviewed_case(), 2)
    with pytest.raises(schema.UnreviewedDatasetError):
        schema.assert_human_reviewed([draft, reviewed])
    schema.assert_human_reviewed([reviewed])  # does not raise


# --- metrics ------------------------------------------------------------------


def test_ranking_metrics_are_deduplicated_and_penalise_missing_slots():
    result = metrics.ranking(["a", "b", "a", "c"], ["b", "d"], k=4)
    assert result.hits == 1
    assert result.recall == 0.5
    assert result.precision == 0.25
    assert result.reciprocal_rank == 0.5
    assert 0.0 < result.ndcg < 1.0


def test_ranking_undefined_for_unanswerable_cases():
    result = metrics.ranking(["a"], [], k=8)
    assert result.recall is None and result.hit is None


def test_wilson_interval_bounds_and_empty():
    low, high = metrics.wilson_interval(8, 10)
    assert 0.0 <= low < 0.8 < high <= 1.0
    assert metrics.wilson_interval(0, 0) is None


def test_confusion_and_citation_metrics():
    table = metrics.confusion([True, False, True], [True, True, False])
    assert (table.true_positive, table.false_positive, table.false_negative, table.true_negative) == (1, 1, 1, 0)
    citation = metrics.citation_metrics(
        [{"claim_id": "c1", "cited_document_id": "d1"}, {"claim_id": "c2", "cited_document_id": "dx"}],
        [{"claim_id": "c1", "supported": True, "source_document_id": "d1"},
         {"claim_id": "c2", "supported": False, "source_document_id": "d2"}],
    )
    assert citation.citation_correctness == 0.5
    assert citation.supported_claim_accuracy == 1.0
    # Of the two cited claims, one is human-labelled unsupported.
    assert citation.unsupported_claim_rate == 0.5


def test_aggregate_reports_nulls_instead_of_fake_citation_scores():
    rows = [
        {"language": "en", "slices": ["answerable_official"], "expected_evidence": ["d1"],
         "retrieved": ["d1"], "expected_abstention": False, "predicted_abstention": False,
         "expected_conflict": False, "predicted_conflict": False,
         "expected_outcome": "answered", "predicted_outcome": "answered", "latency_ms": 12.0},
        {"language": "en", "slices": ["unanswerable"], "expected_evidence": [],
         "retrieved": ["x"], "expected_abstention": True, "predicted_abstention": True,
         "expected_conflict": False, "predicted_conflict": False,
         "expected_outcome": "insufficient_evidence", "predicted_outcome": "insufficient_evidence",
         "latency_ms": 9.0},
        {"language": "pcm", "slices": ["temporal_conflict"], "expected_evidence": ["d1"],
         "retrieved": ["d1"], "expected_abstention": False, "predicted_abstention": False,
         "expected_conflict": False, "predicted_conflict": True,
         "expected_outcome": "answered", "predicted_outcome": "conflicting_evidence", "latency_ms": 15.0},
    ]
    report = metrics.aggregate(rows, k=8)
    assert report["cases"] == 3
    assert report["retrieval"]["recall_at_k"] == 1.0
    assert report["abstention"]["accuracy"] == 1.0
    assert report["temporal_accuracy"]["accuracy"] == 0.0
    assert report["citations"]["citation_correctness"] is None  # never 0 when unlabelled
    assert report["by_language"]["en"]["cases"] == 2
    assert report["cost"]["provider_cost_usd_per_query"] == 0.0


def test_aggregate_conflict_detection():
    rows = [
        {"language": "en", "slices": ["contradictory_evidence"], "expected_evidence": ["d1"], "retrieved": ["d1"],
         "expected_abstention": True, "predicted_abstention": True, "expected_conflict": True,
         "predicted_conflict": True, "expected_outcome": "conflicting_evidence",
         "predicted_outcome": "conflicting_evidence", "latency_ms": 1.0},
        {"language": "en", "slices": ["answerable_official"], "expected_evidence": ["d1"], "retrieved": ["d1"],
         "expected_abstention": False, "predicted_abstention": False, "expected_conflict": False,
         "predicted_conflict": False, "expected_outcome": "answered", "predicted_outcome": "answered",
         "latency_ms": 1.0},
    ]
    report = metrics.aggregate(rows, k=8)
    assert report["conflict_detection"]["precision"] == 1.0
    assert report["conflict_detection"]["recall"] == 1.0


# --- candidate pool -----------------------------------------------------------


def test_candidate_pool_keeps_genuine_and_synthetic_separate(tmp_path):
    result = subprocess.run(
        [sys.executable, str(EVAL_DIR / "build_candidate_pool.py"), "--output-dir", str(tmp_path)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    pool = json.loads((tmp_path / "candidate_pool.json").read_text())
    assert pool["counts"]["genuine"] == 21
    assert all(record["provenance"] == "genuine_published_record" for record in pool["genuine"])
    assert all(record["provenance"] != "genuine_published_record" for record in pool["synthetic"])
    assert "text" not in pool["genuine"][0]  # metadata by default, no text duplication
    rows = list((tmp_path / "annotation_worksheet.csv").read_text().splitlines())
    header = rows[0].split(",")
    assert "question" in header and "annotator_id" in header
    # Reviewer columns are blank; no labels were fabricated.
    for row in rows[1:]:
        assert ",,," in row or row.endswith(",,,,,,,,,,")


# --- runner safety ------------------------------------------------------------


def _write_dataset(tmp_path: Path, case: dict, manifest: dict) -> tuple[Path, Path]:
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(case) + "\n", encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return cases, manifest_path


def test_runner_validate_only_accepts_reviewed_dataset(tmp_path):
    cases, manifest = _write_dataset(tmp_path, reviewed_case(), {
        "dataset_id": "test-fixture", "version": "0.0.0", "provenance": "genuine_public_evidence",
        "cases_file": "cases.jsonl", "reviewed_cases": 1, "draft_cases": 0,
    })
    result = subprocess.run(
        [sys.executable, str(EVAL_DIR / "run_eval.py"), "--dataset", str(cases),
         "--manifest", str(manifest), "--validate-only"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert '"reviewed": 1' in result.stdout


def test_runner_refuses_unreviewed_scoring(tmp_path):
    draft = reviewed_case(review={"status": "agent_draft", "annotator_ids": [], "reviewed_at": ""})
    cases, manifest = _write_dataset(tmp_path, draft, {
        "dataset_id": "test-fixture", "version": "0.0.0", "provenance": "genuine_public_evidence",
        "cases_file": "cases.jsonl", "reviewed_cases": 0, "draft_cases": 1,
    })
    result = subprocess.run(
        [sys.executable, str(EVAL_DIR / "run_eval.py"), "--dataset", str(cases), "--manifest", str(manifest)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "human" in (result.stdout + result.stderr).lower()


def test_runner_refuses_manifest_count_mismatch(tmp_path):
    cases, manifest = _write_dataset(tmp_path, reviewed_case(), {
        "dataset_id": "test-fixture", "version": "0.0.0", "provenance": "genuine_public_evidence",
        "cases_file": "cases.jsonl", "reviewed_cases": 5, "draft_cases": 0,
    })
    result = subprocess.run(
        [sys.executable, str(EVAL_DIR / "run_eval.py"), "--dataset", str(cases),
         "--manifest", str(manifest), "--validate-only"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "manifest" in (result.stdout + result.stderr).lower()
