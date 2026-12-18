#!/usr/bin/env python3
"""Phase-1 retrieval/citation evaluation runner.

Runs the **production retrieval path** (PostgreSQL FTS + deterministic evidence
gate) against a human-reviewed dataset on a disposable database, then computes the
Phase-1 metrics.

The runner refuses to produce benchmark metrics unless every case is
``human_reviewed``; use ``--validate-only`` to check a dataset under preparation.
It never calls a model, never touches production data and never changes the
evidence gate.

Usage (from backend/):

    # Validate a draft dataset without running retrieval
    python tests/evals/retrieval_v2/run_eval.py \
      --dataset tests/evals/retrieval_v2/datasets/genuine_public/cases.jsonl \
      --manifest tests/evals/retrieval_v2/datasets/genuine_public/manifest.json \
      --validate-only

    # Scored run against a disposable PostgreSQL database
    python tests/evals/retrieval_v2/run_eval.py \
      --dataset .../cases.jsonl --manifest .../manifest.json \
      --corpus /tmp/phase1-pool/candidate_pool.json \
      --database-url "postgresql+psycopg://user:pass@host:5432/disposable" \
      --output /tmp/phase1-report.json --k 8
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
for path in (BACKEND, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import metrics  # noqa: E402
import schema  # noqa: E402

NAMESPACE = uuid.NAMESPACE_URL


def _uid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"infotrust-phase1/{kind}/{key}")


def _ts(value: str | None):
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def load_corpus(path: str | Path) -> dict[str, Any]:
    corpus = json.loads(Path(path).read_text(encoding="utf-8"))
    documents = corpus.get("genuine") or corpus.get("documents")
    if not documents:
        raise SystemExit("corpus export has no genuine documents; refusing to build an evaluation database")
    if any(not record.get("text") for record in documents):
        raise SystemExit(
            "corpus export has no text. Re-run build_candidate_pool.py with --include-text against a disposable "
            "database; the runner must seed the real evidence text it evaluates."
        )
    corpus["_documents"] = documents
    return corpus


def disposable_guard(database_url: str, confirmed: bool) -> None:
    """Refuse to drop/recreate tables unless the target is an explicit disposable database."""
    if not confirmed:
        raise SystemExit("refusing to drop/recreate tables without --confirm-disposable")
    if os.environ.get("APP_ENV", "").strip().lower() in {"production", "prod"}:
        raise SystemExit("refusing to run with APP_ENV=production")
    parsed = urlparse(database_url)
    host = (parsed.hostname or "").lower()
    database = (parsed.path or "").strip("/").lower()
    if any(token in host for token in ("supabase.co", "render.com", "infotrust.ng", "rds.amazonaws.com")):
        raise SystemExit(f"refusing to run against a managed/production-looking host: {host}")
    if not any(token in database for token in ("eval", "test", "tmp", "disposable", "ci", "smoke")):
        raise SystemExit(
            f"database name {database!r} does not look disposable; use a name containing eval/test/tmp/disposable/ci"
        )


def build_session(database_url: str, corpus: dict[str, Any]):
    """Create a disposable schema and seed the fixture evidence. Returns (session, doc_map)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.db.base import Base
    from app.db.models import Document, Source, User

    if not database_url.startswith("postgresql"):
        raise SystemExit("Phase-1 scoring must run on PostgreSQL (the production FTS path); SQLite is not accepted")
    engine = create_engine(database_url)
    # PostgreSQL enforces the full foreign-key graph (Document->submissions, ...), so the
    # disposable database gets the complete schema; it is dropped/recreated per run.
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session = Session(engine)

    user = User(id=_uid("user", "phase1-reviewer"), external_subject="phase1-reviewer",
                display_name="Phase 1 evaluation", role="reviewer", status="active")
    session.add(user)
    session.flush()

    source_ids: dict[str, uuid.UUID] = {}
    for source in corpus.get("sources", []):
        key = str(source["source_key"])
        source_id = _uid("source", key)
        session.add(Source(
            id=source_id, name=str(source.get("name") or key), base_url="https://example.invalid",
            publisher=str(source.get("name") or key), source_type="official",
            jurisdiction=None, allowed_domains=[], crawl_method="http", is_enabled=bool(source.get("approved")),
            # Approval must predate the case as-of clock, otherwise the production
            # retrieval filter (Source.approved_at <= known_at) hides the fixture.
            approved_at=_ts("2020-01-01T00:00:00Z") if source.get("approved") else None,
        ))
        source_ids[key] = source_id
    session.flush()

    doc_map: dict[uuid.UUID, str] = {}
    for record in corpus["_documents"]:
        key = str(record["document_key"])
        document_id = _uid("document", key)
        text = str(record.get("text") or "")
        session.add(Document(
            id=document_id, source_id=source_ids.get(str(record.get("source_key"))),
            created_at=_ts(record.get("retrieved_at")) or datetime.now().astimezone(),
            # Review metadata must also predate the evaluated as-of clock: the
            # production filter known_version() excludes documents reviewed after known_at.
            reviewed_at=_ts("2020-01-02T00:00:00Z"), reviewed_by=user.id,
            canonical_url=record.get("canonical_url"), title=record.get("title"),
            publisher=record.get("source_key"), published_at=_ts(record.get("published_at")),
            retrieved_at=_ts(record.get("retrieved_at")) or datetime.now().astimezone(),
            language=record.get("language") or "en", content_type="text/html",
            text_content=text, content_hash=record.get("text_sha256") or hashlib.sha256(text.encode()).hexdigest(),
            normalisation_version="phase1-eval-v1", is_public=True,
        ))
        doc_map[document_id] = key
    session.commit()
    return session, doc_map


def _outcome(selection) -> tuple[bool, bool, str]:
    reasons = set(getattr(selection, "reasons", ()) or ())
    conflict = "contradictory_evidence" in reasons
    abstained = not selection.sufficient
    if conflict:
        return True, True, "conflicting_evidence"
    if abstained:
        return True, False, "insufficient_evidence"
    return False, False, "answered"


def score_case(case: schema.EvalCase, session, doc_map: dict[uuid.UUID, str], k: int,
               answers: dict[str, Any], *, retrieval_mode: str = "fts",
               query_embedding: list[float] | None = None) -> dict[str, Any]:
    from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
    from app.services.evidence_gate import select_evidence
    from app.services.qa_retrieval import retrieve_qa_evidence
    from app.services.query_analysis import analyze_question

    as_of = _ts(case.as_of)
    request = RetrievalRequest(
        question_id=_uid("question", case.case_id),
        queries=[RetrievalQuery(text=case.question, language=case.language, origin="original_question")],
        as_of=as_of, max_results=k,
    )
    analysis = analyze_question(case.question, original_text=case.question,
                                language=case.language, asked_at=as_of)
    started = time.perf_counter()
    candidates = retrieve_qa_evidence(
        session, request, analysis=analysis, query_embedding=query_embedding
    )
    selection = select_evidence(candidates, analysis)
    latency_ms = (time.perf_counter() - started) * 1000

    retrieved = [doc_map[item.evidence_id] for item in candidates if item.evidence_id in doc_map]
    abstained, conflict, outcome = _outcome(selection)
    case_answers = answers.get(case.case_id, {}) if answers else {}
    citations = case_answers.get("citations") or []
    return {
        "case_id": case.case_id,
        "language": case.language,
        "slices": list(case.slices),
        "expected_evidence": list(case.expected_evidence),
        "retrieved": retrieved,
        "expected_abstention": case.expected_abstention,
        "predicted_abstention": abstained,
        "expected_conflict": case.expected_conflict,
        "predicted_conflict": conflict,
        "expected_outcome": case.expected_outcome,
        "predicted_outcome": outcome,
        "citation_labels": [
            {
                "claim_id": f"{case.case_id}#{index}",
                "claim": label.claim, "supported": label.supported,
                "source_document_id": label.source_document_id,
            }
            for index, label in enumerate(case.citation_labels)
        ],
        "citation_predictions": citations,
        "latency_ms": round(latency_ms, 3),
        "provider_cost_usd": case_answers.get("provider_cost_usd"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase-1 retrieval/citation evaluation runner")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--corpus", default=None,
                        help="candidate_pool.json generated with --include-text (required for scoring)")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--answers", default=None,
                        help="optional JSON with live-provider citations/cost per case (citation metrics only)")
    parser.add_argument("--output", default=None)
    parser.add_argument("--k", type=int, default=8)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--confirm-disposable", action="store_true",
                        help="required before dropping/recreating tables in the target database")
    parser.add_argument("--smoke-test", action="store_true",
                        help="run plumbing checks with test_fixture data; output is never a benchmark")
    parser.add_argument("--retrieval-mode", choices=("fts", "hybrid"), default="fts",
                        help="evaluate the FTS baseline or the passage/embedding hybrid path")
    args = parser.parse_args(argv)

    cases = schema.load_cases(args.dataset)
    manifest = schema.load_manifest(args.manifest)
    summary = schema.summarize(cases)

    if summary["reviewed"] != manifest.reviewed_cases:
        raise SystemExit(
            f"manifest says {manifest.reviewed_cases} reviewed cases but dataset has {summary['reviewed']}; "
            "fix the manifest before scoring"
        )
    if manifest.provenance == "organiser_synthetic" and any(
        case.review and case.review.status == "human_reviewed" for case in cases
    ):
        raise SystemExit("organiser synthetic data must stay in its own category and never be treated as genuine evidence")

    if args.validate_only:
        print(json.dumps({"dataset": manifest.dataset_id, "version": manifest.version,
                          "provenance": manifest.provenance, "summary": summary,
                          "notes": "validation only; no metrics produced"}, indent=2))
        return 0

    if args.smoke_test:
        if manifest.provenance != "test_fixture":
            raise SystemExit("--smoke-test requires a test_fixture manifest; genuine datasets must be human-reviewed")
        if any(case.review is None or case.review.status != "synthetic_test_fixture" for case in cases):
            raise SystemExit("--smoke-test requires every case to be review.status=synthetic_test_fixture")
    else:
        schema.assert_human_reviewed(cases)
    if not args.corpus or not args.database_url:
        raise SystemExit("scoring requires --corpus (candidate pool with text) and --database-url (disposable PostgreSQL)")
    disposable_guard(args.database_url, args.confirm_disposable)

    corpus = load_corpus(args.corpus)
    corpus_provenance = corpus.get("provenance")
    if args.smoke_test:
        if corpus_provenance != "test_fixture":
            raise SystemExit("--smoke-test requires a test_fixture corpus; synthetic fixtures are not genuine evidence")
    elif corpus_provenance == "test_fixture":
        raise SystemExit("refusing to score a test_fixture corpus as genuine evidence")
    answers = json.loads(Path(args.answers).read_text(encoding="utf-8")) if args.answers else {}
    query_embeddings: dict[str, list[float]] = {}
    if args.retrieval_mode == "hybrid":
        from app.core.config import get_settings
        from app.services.embeddings import embed_query, embedding_configured

        settings = get_settings()
        if not embedding_configured(settings):
            raise SystemExit(
                "--retrieval-mode hybrid requires configured hosted embeddings "
                "(EMBEDDING_ENABLED, URL, key and model)"
            )
        for case in cases:
            vector = embed_query(settings, case.question)
            if vector is None:
                raise SystemExit(
                    f"embedding failed for case {case.case_id}; refusing to fall back silently"
                )
            query_embeddings[case.case_id] = vector
    session, doc_map = build_session(args.database_url, corpus)
    try:
        available = set(doc_map.values())
        missing = {evidence for case in cases for evidence in case.expected_evidence} - available
        if missing:
            raise SystemExit(f"dataset references evidence not present in the corpus export: {sorted(missing)}")
        rows = [
            score_case(
                case, session, doc_map, args.k, answers,
                retrieval_mode=args.retrieval_mode,
                query_embedding=query_embeddings.get(case.case_id),
            )
            for case in cases
        ]
    finally:
        session.close()

    report = {
        "dataset": {
            "id": manifest.dataset_id, "version": manifest.version,
            "provenance": manifest.provenance, "cases_file": manifest.cases_file,
            "reviewed_cases": manifest.reviewed_cases,
            "inter_annotator_agreement": manifest.inter_annotator_agreement,
            "limitations": list(manifest.limitations),
        },
        "benchmark_valid": not args.smoke_test,
        "smoke_test": bool(args.smoke_test),
        "method": {
            "retrieval": (
                "app.services.qa_retrieval.retrieve_qa_evidence "
                f"({args.retrieval_mode} retrieval path)"
            ),
            "gate": "app.services.evidence_gate.select_evidence (unchanged)",
            "database": "disposable PostgreSQL (explicitly confirmed)",
            "live_provider_used": bool(args.answers),
            "k": args.k,
        },
        "summary": summary,
        "metrics": metrics.aggregate(rows, args.k),
        "cases": rows,
        "unverified": [] if args.answers else [
            "citation correctness: no live provider answers supplied (--answers)",
            "supported claim accuracy and unsupported claim rate require generated answers",
        ],
    }
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(json.dumps(report["metrics"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
