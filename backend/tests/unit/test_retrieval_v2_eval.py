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
import review_quality  # noqa: E402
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


# --- review quality checks ----------------------------------------------------


def _quality_corpus(tmp_path, *, provenance="genuine_published_record", text="Polling units open at 8:00am for accreditation."):
    corpus = {
        "provenance": "genuine_public_evidence" if provenance == "genuine_published_record" else "test_fixture",
        "genuine": [{
            "document_key": "D_doc", "provenance": provenance, "source_key": "SRC",
            "title": "Doc", "canonical_url": "https://example.invalid/doc",
            "published_at": "2026-01-01T00:00:00Z", "retrieved_at": "2026-12-01T00:00:00Z",
            "language": "en", "text": text,
        }],
    }
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")
    return path


def _quality_dataset(tmp_path, cases, reviewed=2, agreement="2/2"):
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(json.dumps(case) for case in cases) + "\n", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "dataset_id": "quality-test", "version": "0", "provenance": "genuine_public_evidence",
        "cases_file": "cases.jsonl", "reviewed_cases": reviewed, "draft_cases": 0,
    }), encoding="utf-8")
    return path, manifest


def _quality_case(case_id, question, *, abstain=False, annotators=("reviewer-a", "reviewer-b"), slice_name="answerable_official"):
    span_text = "Polling units open at 8:00am"
    return {
        "case_id": case_id, "question": question, "language": "en", "as_of": "2026-12-13T00:00:00Z",
        "slices": [slice_name], "expected_evidence": [] if abstain else ["D_doc"],
        "expected_spans": [] if abstain else [{"document_id": "D_doc", "start": 0, "end": len(span_text), "quote": span_text}],
        "expected_outcome": "insufficient_evidence" if abstain else "answered",
        "expected_abstention": abstain, "citation_labels": [],
        "review": {"status": "human_reviewed", "annotator_ids": list(annotators),
                   "reviewed_at": "2026-12-14T10:00:00Z", "agreement": "2/2"},
    }


def test_quality_accepts_a_valid_fully_double_reviewed_dataset(tmp_path):
    cases = [_quality_case("Q1", "When do polling units open?"),
             _quality_case("Q2", "What is the result of the 2031 election?", abstain=True)]
    dataset, manifest = _quality_dataset(tmp_path, cases)
    corpus = _quality_corpus(tmp_path)
    report = review_quality.run_checks(str(dataset), str(manifest), str(corpus))
    assert report["status"] == "ready", report["failures"]
    assert report["summary"]["reviewed"] == 2


def test_quality_flags_quote_not_in_evidence(tmp_path):
    cases = [_quality_case("Q1", "When do polling units open?"),
             _quality_case("Q2", "What is the result of the 2031 election?", abstain=True)]
    cases[0]["expected_spans"][0]["quote"] = "A fabricated sentence that is not in the document."
    dataset, manifest = _quality_dataset(tmp_path, cases)
    corpus = _quality_corpus(tmp_path)
    report = review_quality.run_checks(str(dataset), str(manifest), str(corpus))
    assert report["status"] == "blocked"
    assert any("quote not found" in failure for failure in report["failures"])


def test_quality_flags_synthetic_contamination(tmp_path):
    cases = [_quality_case("Q1", "When do polling units open?"),
             _quality_case("Q2", "What is the result of the 2031 election?", abstain=True)]
    dataset, manifest = _quality_dataset(tmp_path, cases)
    corpus = _quality_corpus(tmp_path, provenance="synthetic_fixture")
    report = review_quality.run_checks(str(dataset), str(manifest), str(corpus))
    assert report["status"] == "blocked"
    assert any("synthetic" in failure for failure in report["failures"])


def test_quality_flags_insufficient_double_review(tmp_path):
    cases = [_quality_case(f"Q{i}", f"Unique question number {i} about polling units?",
                           annotators=("reviewer-a",)) for i in range(10)]
    dataset, manifest = _quality_dataset(tmp_path, cases, reviewed=10)
    corpus = _quality_corpus(tmp_path)
    report = review_quality.run_checks(str(dataset), str(manifest), str(corpus))
    assert report["status"] == "blocked"
    assert any("double review" in failure for failure in report["failures"])


def test_quality_reports_empty_dataset_without_blocking():
    report = review_quality.run_checks(
        str(EVAL_DIR / "datasets/genuine_public/cases.jsonl"),
        str(EVAL_DIR / "datasets/genuine_public/manifest.json"),
    )
    assert report["status"] == "empty"
    assert report["summary"]["reviewed"] == 0
    assert any("empty" in warning for warning in report["warnings"])


# --- runner safety ------------------------------------------------------------


def test_disposable_guard_requires_confirmation_and_disposable_name():
    import importlib.util

    spec = importlib.util.spec_from_file_location("retrieval_v2_run_eval", EVAL_DIR / "run_eval.py")
    assert spec and spec.loader
    run_eval = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_eval)

    with pytest.raises(SystemExit):
        run_eval.disposable_guard("postgresql+psycopg://u:p@localhost:5432/election_eval", False)
    with pytest.raises(SystemExit):
        run_eval.disposable_guard("postgresql+psycopg://u:p@localhost:5432/production", True)
    with pytest.raises(SystemExit):
        run_eval.disposable_guard("postgresql+psycopg://u:p@db.supabase.co:5432/eval", True)
    run_eval.disposable_guard("postgresql+psycopg://u:p@localhost:5432/election_eval", True)


def test_runner_refuses_scoring_an_empty_dataset(tmp_path):
    cases = tmp_path / "cases.jsonl"
    cases.write_text("", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "dataset_id": "empty", "version": "0", "provenance": "genuine_public_evidence",
        "cases_file": "cases.jsonl", "reviewed_cases": 0, "draft_cases": 0,
    }), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(EVAL_DIR / "run_eval.py"), "--dataset", str(cases), "--manifest", str(manifest)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "no human-reviewed" in (result.stdout + result.stderr).lower()


def test_smoke_fixtures_are_isolated_and_valid():
    fixtures = EVAL_DIR / "datasets/test_fixtures"
    cases = schema.load_cases(fixtures / "smoke_cases.jsonl")
    assert cases and all(case.review and case.review.status == "synthetic_test_fixture" for case in cases)
    corpus = json.loads((fixtures / "smoke_corpus.json").read_text())
    assert corpus["provenance"] == "test_fixture"
    assert all(doc["provenance"] == "test_fixture" for doc in corpus["documents"])
    manifest = schema.load_manifest(fixtures / "smoke_manifest.json")
    assert manifest.provenance == "test_fixture"
    # Fixture quotes are mechanically valid against the fixture text.
    text = corpus["documents"][0]["text"]
    for case in cases:
        for span in case.expected_spans:
            assert text[span.start:span.end] == span.quote


def test_runner_smoke_mode_rejects_genuine_manifest(tmp_path):
    cases, manifest = _write_dataset(tmp_path, reviewed_case(), {
        "dataset_id": "genuine", "version": "0.0.0", "provenance": "genuine_public_evidence",
        "cases_file": "cases.jsonl", "reviewed_cases": 1, "draft_cases": 0,
    })
    corpus = tmp_path / "corpus.json"
    corpus.write_text(json.dumps({"provenance": "genuine_public_evidence",
                                  "documents": [{"document_key": "D", "text": "x"}]}), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(EVAL_DIR / "run_eval.py"), "--dataset", str(cases), "--manifest", str(manifest),
         "--corpus", str(corpus), "--database-url", "postgresql+psycopg://u:p@localhost:5432/election_eval",
         "--confirm-disposable", "--smoke-test"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "test_fixture" in (result.stdout + result.stderr).lower()
