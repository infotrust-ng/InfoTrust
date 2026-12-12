"""Integrity checks for the fact-check acceptance dataset and the benchmark's metric code."""

import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def _snapshot_module():
    spec = importlib.util.spec_from_file_location("factcheck_snapshot_source", HERE / "snapshot_source.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_SOURCE = _snapshot_module()
SNAPSHOT = _SOURCE.load_manifest()
try:
    FULL_TEXT = {d["id"]: d["text"] for d in _SOURCE.load_snapshot()["documents"]}
except _SOURCE.SnapshotTextUnavailable as exc:
    FULL_TEXT, FULL_TEXT_REASON = None, str(exc)
needs_text = pytest.mark.skipif(FULL_TEXT is None, reason="private INEC evidence text not configured")
DOCS = {d["id"]: {**d, "text": (FULL_TEXT or {}).get(d["id"])} for d in SNAPSHOT["documents"]}
APPROVED = {i for i, d in DOCS.items() if d["benchmark_role"] == "simulated_approved"}
CLAIMS = json.loads((HERE / "claims.json").read_text())["cases"]
QUESTIONS = json.loads((HERE / "questions.json").read_text())["cases"]
if FULL_TEXT is not None:
    # Label quotes are hash-checked references into the private text; rebuild them.
    _SNAP = {"documents": [{"id": i, "text": t} for i, t in FULL_TEXT.items()]}
    CLAIMS = _SOURCE.resolve_cases(CLAIMS, _SNAP)
    QUESTIONS = _SOURCE.resolve_cases(QUESTIONS, _SNAP)


def _harness():
    spec = importlib.util.spec_from_file_location("factcheck_bench_run", HERE / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapshot_shape():
    assert len(APPROVED) == 7 and len(DOCS) == 17
    assert all(d["approval_status_at_snapshot"] == "unreviewed" for d in DOCS.values())


def test_dataset_sizes_and_labels():
    assert len(CLAIMS) >= 60 and len(QUESTIONS) >= 60
    for row in CLAIMS + QUESTIONS:
        assert row["label_status"] == "agent-labelled, pending human review"


@needs_text
@pytest.mark.parametrize("row", CLAIMS + QUESTIONS, ids=lambda r: r["id"])
def test_quotes_are_verbatim_from_approved_documents(row):
    for item in row["expected_evidence"]:
        assert item["document_id"] in APPROVED
        assert item["quote"] in DOCS[item["document_id"]]["text"]
    for item in row["withheld_documents_only"]:
        assert item["document_id"] not in APPROVED


def test_abstaining_labels_carry_no_evidence():
    for row in CLAIMS:
        abstain = row["expected_verdict"] in ("unverified", "not_fact_checkable")
        assert abstain == (not row["expected_evidence"]), row["id"]
    for row in QUESTIONS:
        assert row["expected_answerable"] == bool(row["expected_evidence"]), row["id"]


@needs_text
def test_metrics_self_test_with_oracle():
    run = _harness()

    doc_text = {i: DOCS[i]["text"] for i in APPROVED}
    rows = []
    for case in CLAIMS:
        out = run.oracle_result(case)
        rows.append({"expected": case["expected_verdict"], "predicted": out["verdict"], "evidence": out["evidence"],
                     "expected_doc_ids": sorted({e["document_id"] for e in case["expected_evidence"]}),
                     "withheld_ids": [], "latency_ms": 0.0})
    metrics = run.score_verdicts(rows, doc_text)
    assert metrics["verdict_accuracy"]["rate"] == 1.0
    assert metrics["false_acceptance"]["k"] == 0 and metrics["false_abstention"]["k"] == 0
    assert metrics["citation_correctness"]["rate"] == 1.0
    # A fabricated quote must fail citation correctness.
    rows[0]["evidence"] = [{"document_id": rows[0]["expected_doc_ids"][0], "quote": "INEC postponed everything", "stance": "supports"}]
    assert run.score_verdicts(rows, doc_text)["citation_correctness"]["rate"] < 1.0


def test_wilson_interval():
    run = _harness()

    w = run.wilson(0, 10)
    assert w["ci95"][0] == 0.0 and 0.25 < w["ci95"][1] < 0.35


def test_public_labels_store_quote_references_not_quoted_text():
    """Quoted INEC text stays private: public labels hold only hash-checked references."""
    for name in ("claims.json", "questions.json"):
        for row in json.loads((HERE / name).read_text())["cases"]:
            for item in row["expected_evidence"]:
                assert "quote" not in item, (name, row["id"])
                ref = item["quote_ref"]
                assert isinstance(ref["start"], int) and isinstance(ref["length"], int) and ref["length"] > 0
                assert len(ref["sha256"]) == 64 and int(ref["sha256"], 16) >= 0
