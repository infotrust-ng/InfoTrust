#!/usr/bin/env python3
"""Export the genuine-evidence candidate pool and a blank reviewer worksheet.

The pool is derived from evidence excerpts already committed in the repository's
evaluation corpus (public-record excerpts). It never copies text into the
worksheet and never invents labels. Reviewers use the worksheet to author and
label Phase-1 cases; the evaluation runner refuses to score unreviewed data.

Usage (from backend/):
    python tests/evals/retrieval_v2/build_candidate_pool.py --output-dir /tmp/phase1-pool
    python tests/evals/retrieval_v2/build_candidate_pool.py --output-dir /tmp/phase1-pool --include-text
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAG_DIR = HERE.parent / "rag"
if str(RAG_DIR) not in sys.path:
    sys.path.insert(0, str(RAG_DIR))

CORPUS_PATH = RAG_DIR / "corpus.py"


def load_corpus():
    spec = importlib.util.spec_from_file_location("phase1_evidence_corpus", CORPUS_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def document_record(document: dict, *, include_text: bool) -> dict:
    text = document.get("text") or ""
    record = {
        "document_key": document["key"],
        "provenance": document.get("provenance", "unknown"),
        "source_key": document.get("source"),
        "title": document.get("title"),
        "canonical_url": document.get("url"),
        "published_at": document.get("published_at"),
        "retrieved_at": document.get("retrieved_at"),
        "language": document.get("language", "unknown"),
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "character_length": len(text),
    }
    if include_text:
        record["text"] = text
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Phase-1 candidate evidence pool")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--include-text", action="store_true",
                        help="Include the committed public excerpts so a runner can seed a disposable database. "
                             "Do not use this to redistribute restricted material.")
    args = parser.parse_args(argv)

    corpus = load_corpus()
    documents = list(getattr(corpus, "DOCUMENTS", []))
    noise = list(getattr(corpus, "NOISE_DOCUMENTS", []))
    reports = list(getattr(corpus, "REPORTS", []))
    sources = list(getattr(corpus, "SOURCES", []))

    genuine = [doc for doc in documents if doc.get("provenance") == "genuine_published_record"]
    synthetic = [doc for doc in documents if doc.get("provenance") != "genuine_published_record"]
    noise_with_provenance = [
        {**doc, "provenance": doc.get("provenance", "noise_fixture")} for doc in noise
    ]

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    exported_at = datetime.now(timezone.utc).isoformat()

    pool = {
        "exported_at": exported_at,
        "provenance": "genuine_public_evidence",
        "purpose": "Phase-1 candidate evidence pool. Metadata only unless --include-text was passed.",
        "provenance_policy": (
            "Genuine entries are public-record excerpts already committed in the repository evaluation corpus. "
            "They are candidates for reviewer-authored questions, not human-reviewed labels. Organiser synthetic "
            "data and fixture/noise documents are always listed separately and must never be merged into the "
            "genuine slice."
        ),
        "counts": {
            "genuine": len(genuine),
            "synthetic": len(synthetic),
            "noise": len(noise_with_provenance),
            "reports": len(reports),
            "sources": len(sources),
        },
        "genuine": [document_record(doc, include_text=args.include_text) for doc in genuine],
        "synthetic": [document_record(doc, include_text=args.include_text) for doc in synthetic],
        "noise": [document_record(doc, include_text=args.include_text) for doc in noise_with_provenance],
        "reports": [
            {
                "report_key": report.get("key"),
                "claim_text": report.get("claim_text"),
                "label": report.get("label"),
                "status": report.get("status"),
                "visibility": report.get("visibility"),
                "published_at": report.get("published_at"),
            }
            for report in reports
        ],
        "sources": [
            {"source_key": source.get("key"), "name": source.get("name"), "approved": source.get("approved")}
            for source in sources
        ],
    }
    (output / "candidate_pool.json").write_text(json.dumps(pool, indent=2), encoding="utf-8")

    worksheet = output / "annotation_worksheet.csv"
    with worksheet.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "document_key", "provenance", "source_key", "title", "canonical_url", "published_at",
            "retrieved_at", "language", "text_sha256",
            # Reviewer-authored fields (blank by design):
            "case_id", "question", "language", "as_of", "slices", "expected_evidence_document_keys",
            "expected_spans_start_end_quote", "expected_outcome", "expected_conflict",
            "citation_claim", "citation_supported", "citation_source_document_key", "citation_quote",
            "citation_reason", "annotator_id", "reviewed_at", "review_notes",
        ])
        for record in [*pool["genuine"], *pool["synthetic"], *pool["noise"]]:
            writer.writerow([
                record["document_key"], record["provenance"], record["source_key"], record["title"],
                record["canonical_url"], record["published_at"], record["retrieved_at"],
                record["language"], record["text_sha256"], "", "", "", "", "", "", "", "", "", "", "", "", "", "", "",
            ])

    print(json.dumps({
        "output_dir": str(output),
        "candidate_pool": str(output / "candidate_pool.json"),
        "annotation_worksheet": str(worksheet),
        "counts": pool["counts"],
        "review_status": "unreviewed: worksheet fields are intentionally blank",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
