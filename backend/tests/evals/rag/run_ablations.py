#!/usr/bin/env python3
"""Controlled retrieval experiments and ablations.

Run from backend/:

    PYTHONPATH=. python tests/evals/rag/run_ablations.py --split dev
    PYTHONPATH=. python tests/evals/rag/run_ablations.py --split heldout

Every strategy is evaluated with the *same* cases, corpus, as-of date and
metric definitions used by ``run_eval.py``. Nothing here is imported by the
production application; this is an evaluation-only harness.

Strategies
----------
original_baseline
    The pre-Phase-1 ``qa_retrieval.py`` from git commit e3e2768, reproduced
    verbatim so the "before" numbers are a real run, not an estimate.
lexical
    Current deterministic title+body lexical retrieval (Phase 2 reference
    baseline), up to 24 candidates.
recency_only
    Ablation: reorder the lexical candidates by most recently retrieved. Shows
    what happens when recency displaces relevance.
authority_only
    Ablation: reorder the lexical candidates by source authority. Shows that
    authority cannot substitute for relevance.
bm25_rerank
    Rerank the lexical candidates with a BM25-style scorer over title+excerpt.
rrf_hybrid
    Reciprocal Rank Fusion of the lexical order and the BM25 order.
decomposed
    Query decomposition for multi-fact / correction questions: issue one
    retrieval per evidence requirement and fuse the results with RRF.
gated
    Current lexical candidates passed through the evidence relevance and
    sufficiency gate. This is the only strategy that emits abstentions.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
REPO = BACKEND.parent
for path in (BACKEND, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import metric_contract
import run_eval as base  # noqa: E402

from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest  # noqa: E402
from app.services.evidence_gate import select_evidence  # noqa: E402
from app.services.qa_retrieval import retrieve_qa_evidence  # noqa: E402
from app.services.query_analysis import analyze_question  # noqa: E402
from app.services.source_authority import authority_weight  # noqa: E402
from app.services.text_terms import content_terms, tokens  # noqa: E402

K = base.K
CANDIDATE_LIMIT = 24
RRF_K = 60
AUTHORITY_RANK = {
    "primary_official": 6,
    "official_correction": 7,
    "reviewed_secondary": 3,
    "reviewed_fact_check": 4,
    "historical_record": 2,
    "unknown": 1,
    "synthetic": 0,
    "unreviewed": 0,
}


def _load_original_baseline():
    source = subprocess.run(
        ["git", "show", "e3e2768:backend/app/services/qa_retrieval.py"],
        cwd=REPO, check=True, capture_output=True, text=True,
    ).stdout
    tmp = Path(tempfile.mkstemp(suffix="_original_qa_retrieval.py")[1])
    tmp.write_text(source)
    spec = importlib.util.spec_from_file_location("original_qa_retrieval", tmp)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def _request(case, *, max_results=CANDIDATE_LIMIT):
    queries = [RetrievalQuery(
        text=case["question"], language=case["language"], origin="original_question",
    )]
    if case.get("rewrite") and case["rewrite"] != case["question"]:
        queries.append(RetrievalQuery(
            text=case["rewrite"], language="en", origin="model_rewrite",
        ))
    request = RetrievalRequest(
        question_id=base.uid("question", case["id"]), queries=queries,
        scopes=["official_source", "published_report"], include_review_status=True,
        entities=[], topics=[], as_of=base.AS_OF, max_results=K,
    )
    return request.model_copy(update={"max_results": max_results})


def _text(item):
    return f"{item.title or ''} {item.excerpt}".strip()


def _bm25_order(items, terms, k1=1.5, b=0.75):
    if not items:
        return []
    docs = [tokens(_text(item)) for item in items]
    n = len(docs)
    avgdl = sum(len(doc) for doc in docs) / n if n else 0.0
    df = defaultdict(int)
    for doc in docs:
        for term in set(doc):
            df[term] += 1
    scored = []
    for item, doc in zip(items, docs):
        freq = defaultdict(int)
        for token in doc:
            freq[token] += 1
        score = 0.0
        for term in terms:
            if freq[term] == 0:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            denom = freq[term] + k1 * (1 - b + b * (len(doc) / avgdl if avgdl else 0))
            score += idf * (freq[term] * (k1 + 1)) / denom
        scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].evidence_id)))
    return [item for _score, item in scored]


def _rrf(orders):
    scores = defaultdict(float)
    by_id = {}
    for order in orders:
        for rank, item in enumerate(order):
            scores[str(item.evidence_id)] += 1.0 / (RRF_K + rank + 1)
            by_id[str(item.evidence_id)] = item
    ranked = sorted(by_id.values(), key=lambda item: (-scores[str(item.evidence_id)],
                                                      str(item.evidence_id)))
    return ranked


def _authority_order(items):
    return sorted(
        items,
        key=lambda item: (
            -AUTHORITY_RANK.get(item.source_authority or "unknown", 0),
            -(item.published_at.timestamp() if item.published_at else 0.0),
            str(item.evidence_id),
        ),
    )


def _recency_order(items):
    return sorted(
        items,
        key=lambda item: (
            -(item.retrieved_at.timestamp() if item.retrieved_at else 0.0),
            str(item.evidence_id),
        ),
    )


def _decomposed(db, case, analysis):
    orders = []
    for requirement in analysis.requirements:
        query = RetrievalQuery(
            text=" ".join(requirement.terms), language="en", origin="model_rewrite",
        )
        request = RetrievalRequest(
            question_id=base.uid("question", case["id"]), queries=[query],
            scopes=["official_source", "published_report"], include_review_status=False,
            entities=[], topics=[], as_of=base.AS_OF, max_results=K,
        ).model_copy(update={"max_results": CANDIDATE_LIMIT})
        try:
            orders.append(retrieve_qa_evidence(db, request, candidate_limit=CANDIDATE_LIMIT))
        except Exception:  # noqa: BLE001 - an ablation must not crash the sweep
            continue
    if not orders:
        return []
    return _rrf(orders)


def _metrics(case, items, maps):
    keys = [base._key(item, maps) for item in items]
    expected = set(case["expected_evidence"])
    row = {}
    for k in (1, 3, 5, 8):
        metrics = metric_contract.ranking(keys, expected, k)
        row[f"recall@{k}"] = float(metrics["recall"]) if expected else None
        row[f"precision@{k}"] = float(metrics["precision"]) if expected else None
    first = next((i for i, key in enumerate(keys, 1) if key in expected), None)
    row["legacy_full_list_rr"] = 1 / first if first else (0.0 if expected else None)
    row["mrr"] = float(metrics["rr"]) if expected else None
    row["ndcg@8"] = metrics["ndcg"]
    row["multi_passage_success"] = (
        expected.issubset(set(keys[:8])) if case["require_all"] else None
    )
    return row


def _aggregate(rows):
    answerable = [row for row in rows if row["answerable"]]
    multi = [row for row in rows if row["multi_passage_success"] is not None]
    result = {"cases": len(rows), "answerable": len(answerable)}
    for metric in ("recall@1", "recall@3", "recall@5", "recall@8",
                   "precision@8", "mrr", "ndcg@8"):
        values = [row[metric] for row in answerable if row.get(metric) is not None]
        result[metric] = statistics.fmean(values) if values else None
    result["multi_passage_cases"] = len(multi)
    result["multi_passage_successes"] = sum(
        1 for row in multi if row["multi_passage_success"]
    )
    result["multi_passage_coverage"] = (
        result["multi_passage_successes"] / len(multi) if multi else None
    )
    result["retrieval_latency_ms"] = statistics.fmean(
        [row["latency_ms"] for row in rows]
    ) if rows else None
    if any(row.get("gate") is not None for row in rows):
        unanswerable = [row for row in rows if row["unanswerable_outcome"]]
        result["unanswerable_false_acceptance"] = sum(
            1 for row in unanswerable if row["gate_sufficient"]
        )
        result["unanswerable_cases"] = len(unanswerable)
        answerable_outcome = [
            row for row in rows if row.get("answerable_outcome")
        ]
        result["false_abstention"] = sum(
            1 for row in answerable_outcome if not row["gate_sufficient"]
        )
        result["answerable_outcome_cases"] = len(answerable_outcome)
    return result


def _run(case, strategy, db, maps, original_module):
    analysis = _analysis_for(case)
    started = time.perf_counter()
    selection = None
    if strategy == "original_baseline":
        items = original_module.retrieve_qa_evidence(db, _request(case, max_results=K))
    elif strategy == "lexical":
        items = retrieve_qa_evidence(
            db, _request(case), candidate_limit=CANDIDATE_LIMIT, analysis=analysis,
        )
    else:
        items = retrieve_qa_evidence(
            db, _request(case), candidate_limit=CANDIDATE_LIMIT, analysis=analysis,
        )
        if strategy == "recency_only":
            items = _recency_order(items)
        elif strategy == "authority_only":
            items = _authority_order(items)
        elif strategy == "bm25_rerank":
            items = _bm25_order(items, list(analysis.content_terms))
        elif strategy == "rrf_hybrid":
            items = _rrf([items, _bm25_order(items, list(analysis.content_terms))])
        elif strategy == "decomposed":
            decomposed = _decomposed(db, case, analysis)
            if decomposed:
                items = _rrf([items, decomposed])
        elif strategy == "gated":
            selection = select_evidence(items, analysis)
            items = list(selection.selected) if selection.sufficient else []
    latency = (time.perf_counter() - started) * 1000
    row = _metrics(case, items, maps)
    row["id"] = case["id"]
    row["answerable"] = bool(case["expected_evidence"])
    row["answerable_outcome"] = case["expected_outcome"] in ("answered", "corrected")
    row["unanswerable_outcome"] = case["expected_outcome"] in ("abstain", "under_review")
    row["latency_ms"] = latency
    if selection is not None:
        row["gate"] = selection.to_dict()
        row["gate_sufficient"] = selection.sufficient
    return row


def run(split):
    if split == "dev":
        cases = base.cases_dev.CASES
    elif split == "heldout":
        cases = base.cases_heldout.CASES
    else:
        cases = base.cases_dev.CASES + base.cases_heldout.CASES
    maps = base.evidence_maps()
    original = _load_original_baseline()
    strategies = [
        "original_baseline", "lexical", "recency_only", "authority_only",
        "bm25_rerank", "rrf_hybrid", "decomposed", "gated",
    ]
    output = {
        "meta": {
            "phase": 2,
            "kind": "retrieval_ablations",
            "metric_contract": metric_contract.VERSION,
            "split": split,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "database": "SQLite in-memory",
            "candidate_limit": CANDIDATE_LIMIT,
            "k": K,
            "as_of": base.AS_OF.isoformat(),
            "cases": len(cases),
            "note": "Strategies are decision-support ablations; only 'gated' emits abstentions.",
        },
        "conditions": {},
    }
    for condition, include_noise in (("clean", False), ("noisy", True)):
        doc_keys = [doc["key"] for doc in base.corpus.DOCUMENTS]
        if include_noise:
            doc_keys += [doc["key"] for doc in base.corpus.NOISE_DOCUMENTS]
        per_strategy = {}
        for strategy in strategies:
            db = base.build_session(doc_keys, include_reports=True)
            rows = []
            try:
                for case in cases:
                    rows.append(_run(case, strategy, db, maps, original))
            finally:
                db.close()
            per_strategy[strategy] = {
                "overall": _aggregate(rows),
                "by_group": {
                    name: _aggregate(bucket)
                    for name, bucket in _group(rows, cases).items()
                },
                "rows": rows,
            }
        output["conditions"][condition] = per_strategy
    return output


def _group(rows, cases):
    group_by_id = {case["id"]: case["group"] for case in cases}
    buckets = defaultdict(list)
    for row in rows:
        buckets[group_by_id[row["id"]]].append(row)
    return {name: sorted(bucket, key=lambda r: r["id"]) for name, bucket in sorted(buckets.items())}


def main():
    parser = argparse.ArgumentParser(description="Phase 2 retrieval ablations")
    parser.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    result = run(args.split)
    output = Path(args.output) if args.output else HERE / f"ablations-{args.split}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, default=str))
    summary = {
        condition: {
            strategy: {
                key: value for key, value in data["overall"].items()
                if key in ("recall@8", "mrr", "ndcg@8", "multi_passage_successes",
                           "multi_passage_cases", "unanswerable_false_acceptance",
                           "false_abstention", "retrieval_latency_ms")
            }
            for strategy, data in strategies.items()
        }
        for condition, strategies in result["conditions"].items()
    }
    print(json.dumps({"output": str(output), "split": args.split, "summary": summary},
                     indent=2, default=str))


if __name__ == "__main__":
    main()
