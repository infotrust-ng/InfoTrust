#!/usr/bin/env python3
"""Deterministic RAG evaluation runner for Phase 1.

Run from the backend directory:

    python tests/evals/rag/run_eval.py --split dev --output /tmp/rag-dev.json
    python tests/evals/rag/run_eval.py --split heldout --output /tmp/rag-heldout.json

The runner uses SQLite and deterministic UUIDs. It measures retrieval and
retrieval-derived abstention. Live answer generation, citation semantics and
end-to-end latency are reported as unverified when no live provider is present.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
for path in (BACKEND, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import cases_dev  # noqa: E402
import cases_heldout  # noqa: E402
import corpus  # noqa: E402
import metric_contract  # noqa: E402

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Assessment, Claim, Document, DocumentSupersession, Report, ReportVersion, Source, User,
)
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest  # noqa: E402
from app.services.qa_retrieval import retrieve_qa_evidence  # noqa: E402

AS_OF = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)
K = 8
NS = uuid.NAMESPACE_URL


def uid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"infotrust-rag-audit/{kind}/{key}")


def dt(value: str | None):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


DOC_BY_KEY = {d["key"]: d for d in corpus.DOCUMENTS + corpus.NOISE_DOCUMENTS}
REPORT_BY_KEY = {r["key"]: r for r in corpus.REPORTS}
UNREVIEWED_BY_KEY = {u["key"]: u for u in corpus.UNREVIEWED_CLAIMS}


EVIDENCE_TABLES = [
    Source.__table__, Document.__table__, DocumentSupersession.__table__,
    Claim.__table__, Assessment.__table__, Report.__table__,
    ReportVersion.__table__, User.__table__,
]


def build_session(doc_keys, include_reports=True, database_url: str | None = None,
                  reset_database: bool = False) -> Session:
    """Build an isolated fixture database.

    Default is in-memory SQLite (fast, dependency-free). Passing a PostgreSQL URL
    (with ``--reset-database``) runs the **production retrieval path** (PostgreSQL
    full-text search) against a disposable database — the only way to measure the
    query the app actually executes in production.
    """
    if database_url:
        url = database_url
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        elif url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        engine = create_engine(url)
        # PostgreSQL enforces the foreign keys (Document->submissions, Claim->documents,
        # ...), so a subset cannot be created out of context. The database passed here
        # is disposable by contract; recreate the full fixture schema.
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
    else:
        engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine, tables=EVIDENCE_TABLES)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    source_ids = {}
    for source in corpus.SOURCES:
        row = Source(
            id=uid("source", source["key"]), name=source["name"],
            base_url=source["base_url"], publisher=source["publisher"],
            source_type=source["source_type"], jurisdiction=source["jurisdiction"],
            allowed_domains=[], crawl_method=source["crawl_method"],
            is_enabled=source["is_enabled"],
            approved_at=AS_OF if source["approved"] else None,
        )
        db.add(row)
        source_ids[source["key"]] = row.id
    user = User(id=uid("user", "eval"), external_subject="rag-eval",
                display_name="RAG Evaluation")
    db.add(user)
    db.flush()

    for key in doc_keys:
        doc = DOC_BY_KEY[key]
        db.add(Document(
            id=uid("doc", key), source_id=source_ids[doc["source"]],
            created_at=dt(doc["retrieved_at"]), reviewed_at=AS_OF, reviewed_by=user.id,
            canonical_url=doc["url"], title=doc["title"],
            publisher=doc["source"], published_at=dt(doc["published_at"]),
            retrieved_at=dt(doc["retrieved_at"]), language=doc["language"],
            content_type="text/html", text_content=doc["text"],
            content_hash=hashlib.sha256(doc["text"].encode()).hexdigest(),
            normalisation_version="rag-eval-v1", is_public=True,
        ))
    db.flush()
    for relation in getattr(corpus, "SUPERSESSIONS", []):
        older = uid("doc", relation["older"])
        newer = uid("doc", relation["newer"])
        db.add(DocumentSupersession(
            id=uid("document_supersession", f"{relation['older']}->{relation['newer']}"),
            older_document_id=older,
            newer_document_id=newer,
            effective_at=dt(relation["effective_at"]),
            created_at=AS_OF, approved_at=AS_OF, approved_by=user.id,
            reason=relation["reason"],
            provenance=relation["provenance"],
        ))
    db.flush()
    if not include_reports:
        db.commit()
        return db

    claim_ids = {}
    report_ids = {}
    for report in corpus.REPORTS:
        claim_key = report["claim_key"]
        if claim_key not in claim_ids:
            claim = Claim(
                id=uid("claim", claim_key),
                document_id=uid("doc", report["document"]),
                claim_text=report["claim_text"], claim_language=report["claim_language"],
                normalised_claim=report["claim_text"].casefold(),
                claim_hash=hashlib.sha256(report["claim_text"].encode()).hexdigest(),
                topic="rag-eval", extraction_method="rag-eval",
            )
            db.add(claim)
            db.flush()
            claim_ids[claim_key] = claim.id
        status = "approved" if report["status"] == "published" else "draft"
        assessment = Assessment(
            id=uid("assessment", report["key"]), claim_id=claim_ids[claim_key],
            version=report["version"], label=report["label"],
            summary=report["summary"], status=status, model_provider="eval",
            model_name="fixture", prompt_version="rag-eval",
        )
        db.add(assessment)
        db.flush()
        if claim_key not in report_ids:
            row = Report(
                id=uid("report", claim_key), claim_id=claim_ids[claim_key],
                current_assessment_id=assessment.id, visibility=report["visibility"],
                publication_status=report["status"], published_at=dt(report["published_at"]),
            )
            db.add(row)
            db.flush()
            report_ids[claim_key] = row.id
        else:
            row = db.get(Report, report_ids[claim_key])
            row.current_assessment_id = assessment.id
            if report["status"] == "published":
                row.publication_status = "published"
                row.published_at = dt(report["published_at"])
        db.add(ReportVersion(
            id=uid("report_version", report["key"]), report_id=report_ids[claim_key],
            version_number=report["version"], assessment_id=assessment.id,
            public_payload_json={"label": report["label"], "summary": report["summary"]},
            canonical_hash=hashlib.sha256(report["key"].encode()).hexdigest(),
            change_reason="rag-eval fixture", published_by=user.id,
            published_at=dt(report["published_at"]) or AS_OF,
        ))

    for item in corpus.UNREVIEWED_CLAIMS:
        claim = Claim(
            id=uid("claim", item["key"]), document_id=uid("doc", item["document"]),
            claim_text=item["claim_text"], claim_language="en",
            normalised_claim=item["normalised_claim"],
            claim_hash=hashlib.sha256(item["claim_text"].encode()).hexdigest(),
            topic="rag-eval", extraction_method="rag-eval",
        )
        db.add(claim)
        db.flush()
        db.add(Assessment(
            id=uid("assessment", item["key"]), claim_id=claim.id, version=1,
            label=item["label"], summary=item["summary"], status="assessed",
            model_provider="eval", model_name="fixture", prompt_version="rag-eval",
        ))
    db.commit()
    return db


def evidence_maps():
    return (
        {uid("doc", key): key for key in DOC_BY_KEY},
        {uid("report_version", key): key for key in REPORT_BY_KEY},
        {uid("claim", key): f"UNREVIEWED:{key}" for key in UNREVIEWED_BY_KEY},
    )


def request_for(case):
    queries = [RetrievalQuery(
        text=case["question"], language=case["language"], origin="original_question",
    )]
    if case.get("rewrite") and case["rewrite"] != case["question"]:
        queries.append(RetrievalQuery(
            text=case["rewrite"], language="en", origin="model_rewrite",
        ))
    return RetrievalRequest(
        question_id=uid("question", case["id"]), queries=queries,
        scopes=["official_source", "published_report"], include_review_status=True,
        entities=[], topics=[], as_of=AS_OF, max_results=K,
    )


def _key(item, maps):
    doc_map, report_map, claim_map = maps
    return (
        doc_map.get(item.evidence_id)
        or report_map.get(item.evidence_id)
        or claim_map.get(item.evidence_id)
        or str(item.evidence_id)
    )


def dcg(relevances):
    return sum(rel / math.log2(index + 2) for index, rel in enumerate(relevances))


def ndcg_at_k(expected, retrieved_keys, k=K):
    return metric_contract.ranking(retrieved_keys, expected, k)["ndcg"]


def score_case(case, items, maps):
    keys = [_key(item, maps) for item in items]
    expected = case["expected_evidence"]
    expected_set = set(expected)
    top = keys[:K]
    metrics = metric_contract.ranking(keys, expected, K)
    citable = [item for item in items if item.citable]
    unexpected_forbidden = any(
        case.get("forbidden_regex")
        and __import__("re").search(case["forbidden_regex"], item.excerpt, __import__("re").I)
        and _key(item, maps) not in expected_set
        for item in items
    )
    return {
        "id": case["id"],
        "group": case["group"],
        "language": case["language"],
        "held_out": case["held_out"],
        "provenance": case["provenance"],
        "question": case["question"],
        "expected_evidence": expected,
        "expected_outcome": case["expected_outcome"],
        "require_all": case["require_all"],
        "retrieved": [
            {
                "rank": index + 1,
                "key": _key(item, maps),
                "kind": item.kind,
                "evidence_id": str(item.evidence_id),
                "superseded": item.superseded,
                "excerpt": item.excerpt[:500],
            }
            for index, item in enumerate(items)
        ],
        "recall_at_k": float(metrics["recall"]) if expected_set else None,
        "precision_at_k": float(metrics["precision"]) if expected_set else None,
        "mrr": float(metrics["rr"]) if expected_set else None,
        "ndcg_at_k": ndcg_at_k(expected, keys),
        "multi_passage_success": (
            expected_set.issubset(set(top)) if case["require_all"] else None
        ),
        "citable_count": len(citable),
        "abstained_retrieval_only": len(citable) == 0,
        "unexpected_forbidden_fact": unexpected_forbidden,
    }


def _mean(values):
    values = [value for value in values if value is not None]
    return statistics.fmean(values) if values else None


def _percentile(values, percentile):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    index = min(len(values) - 1, max(0, math.ceil(percentile * len(values)) - 1))
    return values[index]


def aggregate(rows):
    answerable = [row for row in rows if row["expected_evidence"]]
    unanswerable = [row for row in rows if not row["expected_evidence"]]
    multi = [row for row in answerable if row["require_all"]]
    latencies = [row["retrieval_latency_ms"] for row in rows]
    answerable_hit = sum(
        1 for row in answerable if row["recall_at_k"] is not None and row["recall_at_k"] > 0
    )
    unanswerable_abstained = sum(
        1 for row in unanswerable if row["abstained_retrieval_only"]
    )
    total = len(answerable) + len(unanswerable)
    return {
        "cases": len(rows),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "recall_at_k": _mean([row["recall_at_k"] for row in answerable]),
        "precision_at_k": _mean([row["precision_at_k"] for row in answerable]),
        "mrr": _mean([row["mrr"] for row in answerable]),
        "ndcg_at_k": _mean([row["ndcg_at_k"] for row in answerable]),
        "multi_passage_cases": len(multi),
        "multi_passage_successes": sum(1 for row in multi if row["multi_passage_success"]),
        "answerable_hit": answerable_hit,
        "answerable_hit_rate": (answerable_hit / len(answerable)) if answerable else None,
        "unanswerable_abstained": unanswerable_abstained,
        "unanswerable_abstention_rate": (
            unanswerable_abstained / len(unanswerable) if unanswerable else None
        ),
        "abstention_accuracy": ((answerable_hit + unanswerable_abstained) / total) if total else None,
        "citation_validity": None,
        "citation_validity_status": "unverified: no live generation provider in this environment",
        "retrieval_latency_ms": {
            "mean": _mean(latencies),
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
        },
        "end_to_end_latency_ms": None,
        "end_to_end_latency_status": "unverified: no live provider/UI request in this environment",
    }


def by_bucket(rows, key):
    buckets = defaultdict(list)
    for row in rows:
        buckets[row[key]].append(row)
    return {name: aggregate(bucket) for name, bucket in sorted(buckets.items())}


def run_condition(cases, maps, include_noise, database_url=None):
    doc_keys = [doc["key"] for doc in corpus.DOCUMENTS]
    if include_noise:
        doc_keys += [doc["key"] for doc in corpus.NOISE_DOCUMENTS]
    db = build_session(doc_keys, include_reports=True, database_url=database_url,
                       reset_database=bool(database_url))
    rows = []
    try:
        for case in cases:
            started = time.perf_counter()
            try:
                items = retrieve_qa_evidence(db, request_for(case))
                error = None
            except Exception as exc:  # noqa: BLE001 - record, do not hide
                items = []
                error = type(exc).__name__
            elapsed_ms = (time.perf_counter() - started) * 1000
            row = score_case(case, items, maps)
            row["retrieval_latency_ms"] = elapsed_ms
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
    parser = argparse.ArgumentParser(description="Run InfoTrust RAG evaluation")
    parser.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    parser.add_argument("--output", default=None)
    parser.add_argument(
        "--database-url", default=None,
        help="Disposable PostgreSQL URL; runs the production FTS retrieval path. "
             "The database's evidence tables are dropped and recreated.",
    )
    args = parser.parse_args()

    if args.split == "dev":
        cases = cases_dev.CASES
    elif args.split == "heldout":
        cases = cases_heldout.CASES
    else:
        cases = cases_dev.CASES + cases_heldout.CASES

    maps = evidence_maps()
    result = {
        "meta": {
            "split": args.split,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "database": "PostgreSQL (production FTS path)" if args.database_url else "SQLite in-memory",
            "live_provider": "not configured",
            "k": K,
            "as_of": AS_OF.isoformat(),
            "dev_cases": len(cases_dev.CASES),
            "heldout_cases": len(cases_heldout.CASES),
            "genuine_documents": sum(
                1 for doc in corpus.DOCUMENTS
                if doc["provenance"] == "genuine_published_record"
            ),
            "synthetic_documents": sum(
                1 for doc in corpus.DOCUMENTS if doc["provenance"] == "synthetic_fixture"
            ),
            "noise_documents": len(corpus.NOISE_DOCUMENTS),
        },
        "conditions": {
            "clean": run_condition(cases, maps, include_noise=False, database_url=args.database_url),
            "noisy": run_condition(cases, maps, include_noise=True, database_url=args.database_url),
        },
        "unverified": [
            "live Gemini answer correctness",
            "semantic citation support",
            "end-to-end latency",
        ] + ([] if args.database_url else [
            "PostgreSQL FTS execution (SQLite fallback executed; pass --database-url)",
        ]),
    }
    output = Path(args.output) if args.output else HERE / f"results-{args.split}.json"
    output.write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps({
        "output": str(output),
        "split": args.split,
        "clean": result["conditions"]["clean"]["overall"],
        "noisy": result["conditions"]["noisy"]["overall"],
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
