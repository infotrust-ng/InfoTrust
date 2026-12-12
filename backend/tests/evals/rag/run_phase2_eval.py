#!/usr/bin/env python3
"""Phase 2 retrieval + evidence-gate evaluation.

Run from backend/:
    PYTHONPATH=. python tests/evals/rag/run_phase2_eval.py --split dev
    PYTHONPATH=. python tests/evals/rag/run_phase2_eval.py --split heldout
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
for path in (BACKEND, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import metric_contract
import run_eval as base  # noqa: E402
from app.services.evidence_gate import select_evidence  # noqa: E402
from app.services.qa_retrieval import retrieve_qa_evidence  # noqa: E402
from app.services.query_analysis import analyze_question  # noqa: E402

K = base.K
CANDIDATE_LIMIT = 24


def _analysis_for(case):
    text = case["question"] if case.get("language", "en") == "en" else (
        case.get("rewrite") or case["question"]
    )
    return analyze_question(
        text,
        original_text=case["question"],
        language=case.get("language", "en"),
        asked_at=base.AS_OF,
    )


def _keys(items, maps):
    return [base._key(item, maps) for item in items]


def score_case(case, candidates, selection, maps, retrieval_ms, gate_ms):
    retrieval = base.score_case(case, candidates, maps)
    expected = set(case["expected_evidence"])
    selected_items = list(selection.selected)
    selected_keys = _keys(selected_items, maps)
    selected_set = set(selected_keys)
    answerable = case["expected_outcome"] in ("answered", "corrected")
    unanswerable = case["expected_outcome"] in ("abstain", "under_review")
    groups = [[key] for key in expected] if case["require_all"] else [expected] if expected else []
    met, required = metric_contract.coverage(selected_keys, groups)
    stale_eligible = any(
        item.superseded and not selection.analysis.requires_history
        and selection.analysis.temporal_mode != "historical"
        for item in selected_items
    )
    unreviewed_eligible = any(item.kind == "unreviewed_assessment" for item in selected_items)
    return {
        "id": case["id"],
        "group": case["group"],
        "language": case["language"],
        "held_out": case["held_out"],
        "expected_outcome": case["expected_outcome"],
        "expected_evidence": list(expected),
        "retrieved": retrieval["retrieved"],
        "retrieval_recall_at_k": retrieval["recall_at_k"],
        "retrieval_precision_at_k": retrieval["precision_at_k"],
        "retrieval_mrr": retrieval["mrr"],
        "retrieval_ndcg_at_k": retrieval["ndcg_at_k"],
        "retrieval_hit": retrieval["recall_at_k"] is not None and retrieval["recall_at_k"] > 0,
        "selected": [
            {
                "key": base._key(item, maps),
                "kind": item.kind,
                "superseded": item.superseded,
                "authority": item.source_authority,
                "excerpt": item.excerpt[:500],
            }
            for item in selected_items
        ],
        "gate_sufficient": selection.sufficient,
        "gate_coverage": selection.coverage,
        "gate_reasons": list(selection.reasons),
        "gate_decisions": [decision.to_dict() for decision in selection.decisions],
        "answerable": answerable,
        "unanswerable": unanswerable,
        "required_groups_met": met, "required_groups": required,
        "labelled_support_complete": bool(required and met == required),
        "false_abstention": metric_contract.outcome(answerable, selection.sufficient)["false_abstention"],
        "unanswerable_false_acceptance": metric_contract.outcome(answerable, selection.sufficient)["false_acceptance"],
        "multi_passage_success": (
            expected.issubset(selected_set) if case["require_all"] else None
        ),
        "stale_evidence_eligible": stale_eligible,
        "unreviewed_evidence_eligible": unreviewed_eligible,
        "distractor_contamination": any(
            key in case.get("distractor_evidence", []) for key in selected_keys
        ),
        "retrieval_latency_ms": retrieval_ms,
        "gate_latency_ms": gate_ms,
    }


def _mean(values):
    values = [value for value in values if value is not None]
    return statistics.fmean(values) if values else None


def _pct(numerator, denominator):
    return (numerator / denominator) if denominator else None


def aggregate(rows):
    answerable = [row for row in rows if row["answerable"]]
    unanswerable = [row for row in rows if row["unanswerable"]]
    abstained = [row for row in rows if not row["gate_sufficient"]]
    multi = [row for row in rows if row["multi_passage_success"] is not None]
    return {
        "cases": len(rows),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "retrieval_recall_at_k": _mean([row["retrieval_recall_at_k"] for row in answerable]),
        "retrieval_precision_at_k": _mean([row["retrieval_precision_at_k"] for row in answerable]),
        "retrieval_mrr": _mean([row["retrieval_mrr"] for row in answerable]),
        "retrieval_ndcg_at_k": _mean([row["retrieval_ndcg_at_k"] for row in answerable]),
        "retrieval_hit": sum(1 for row in answerable if row["retrieval_hit"]),
        "retrieval_hit_rate": _pct(
            sum(1 for row in answerable if row["retrieval_hit"]), len(answerable)
        ),
        "gate_answerable_acceptance": sum(
            1 for row in answerable if row["gate_sufficient"]
        ),
        "gate_answerable_acceptance_rate": _pct(
            sum(1 for row in answerable if row["gate_sufficient"]), len(answerable)
        ),
        "false_abstention": sum(1 for row in answerable if row["false_abstention"]),
        "false_abstention_rate": _pct(
            sum(1 for row in answerable if row["false_abstention"]), len(answerable)
        ),
        "unanswerable_false_acceptance": sum(
            1 for row in unanswerable if row["unanswerable_false_acceptance"]
        ),
        "unanswerable_false_acceptance_rate": _pct(
            sum(1 for row in unanswerable if row["unanswerable_false_acceptance"]),
            len(unanswerable),
        ),
        "abstention_recall": _pct(
            sum(1 for row in unanswerable if not row["gate_sufficient"]),
            len(unanswerable),
        ),
        "abstention_precision": _pct(
            sum(1 for row in abstained if row["unanswerable"]), len(abstained)
        ),
        "multi_passage_cases": len(multi),
        "multi_passage_successes": sum(1 for row in multi if row["multi_passage_success"]),
        "multi_passage_coverage": _pct(
            sum(1 for row in multi if row["multi_passage_success"]), len(multi)
        ),
        "stale_evidence_eligible": sum(
            1 for row in rows if row["stale_evidence_eligible"]
        ),
        "unreviewed_evidence_eligible": sum(
            1 for row in rows if row["unreviewed_evidence_eligible"]
        ),
        "distractor_contamination": sum(
            1 for row in rows if row["distractor_contamination"]
        ),
        "citation_validity": None,
        "citation_validity_status": "unverified: no live generation provider",
        "retrieval_latency_ms": {
            "mean": _mean([row["retrieval_latency_ms"] for row in rows]),
            "p50": _percentile([row["retrieval_latency_ms"] for row in rows], 0.50),
            "p95": _percentile([row["retrieval_latency_ms"] for row in rows], 0.95),
        },
        "gate_latency_ms": {
            "mean": _mean([row["gate_latency_ms"] for row in rows]),
            "p50": _percentile([row["gate_latency_ms"] for row in rows], 0.50),
            "p95": _percentile([row["gate_latency_ms"] for row in rows], 0.95),
        },
        "end_to_end_latency_ms": None,
        "end_to_end_latency_status": "unverified: no live provider/UI request",
    }


def _percentile(values, percentile):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    index = min(len(values) - 1, max(0, int(percentile * len(values)) - 1))
    return values[index]


def by_bucket(rows, key):
    buckets = defaultdict(list)
    for row in rows:
        buckets[row[key]].append(row)
    return {name: aggregate(bucket) for name, bucket in sorted(buckets.items())}


def run_condition(cases, maps, include_noise):
    doc_keys = [doc["key"] for doc in base.corpus.DOCUMENTS]
    if include_noise:
        doc_keys += [doc["key"] for doc in base.corpus.NOISE_DOCUMENTS]
    db = base.build_session(doc_keys, include_reports=True)
    rows = []
    try:
        for case in cases:
            analysis = _analysis_for(case)
            request = base.request_for(case).model_copy(update={"max_results": CANDIDATE_LIMIT})
            started = time.perf_counter()
            try:
                candidates = retrieve_qa_evidence(
                    db, request, candidate_limit=CANDIDATE_LIMIT, analysis=analysis,
                )
                error = None
            except Exception as exc:  # noqa: BLE001
                candidates = []
                error = type(exc).__name__
            retrieval_ms = (time.perf_counter() - started) * 1000
            started = time.perf_counter()
            selection = select_evidence(candidates, analysis)
            gate_ms = (time.perf_counter() - started) * 1000
            row = score_case(case, candidates, selection, maps, retrieval_ms, gate_ms)
            row["retrieval_error"] = error
            rows.append(row)
    finally:
        db.close()
    return {
        "overall": aggregate(rows),
        "by_group": by_bucket(rows, "group"),
        "by_language": by_bucket(rows, "language"),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description="Phase 2 retrieval + evidence-gate evaluation")
    parser.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.split == "dev":
        cases = base.cases_dev.CASES
    elif args.split == "heldout":
        cases = base.cases_heldout.CASES
    else:
        cases = base.cases_dev.CASES + base.cases_heldout.CASES
    maps = base.evidence_maps()
    result = {
        "meta": {
            "metric_contract": metric_contract.VERSION,
            "phase": 2,
            "split": args.split,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "database": "SQLite in-memory",
            "live_provider": "not configured",
            "candidate_limit": CANDIDATE_LIMIT,
            "k": K,
            "as_of": base.AS_OF.isoformat(),
            "dev_cases": len(base.cases_dev.CASES),
            "heldout_cases": len(base.cases_heldout.CASES),
            "unverified": [
                "live Gemini answer correctness",
                "semantic citation support",
                "end-to-end latency",
                "PostgreSQL FTS/ts_rank_cd execution",
            ],
        },
        "conditions": {
            "clean": run_condition(cases, maps, include_noise=False),
            "noisy": run_condition(cases, maps, include_noise=True),
        },
    }
    output = Path(args.output) if args.output else HERE / f"phase2-{args.split}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps({
        "output": str(output), "split": args.split,
        "clean": result["conditions"]["clean"]["overall"],
        "noisy": result["conditions"]["noisy"]["overall"],
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
