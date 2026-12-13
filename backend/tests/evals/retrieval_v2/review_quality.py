#!/usr/bin/env python3
"""Mechanical quality checks for a Phase-1 annotation dataset (no DB, no provider).

Catches the label and provenance failures that would make a benchmark misleading:
non-human review records, quotes that do not exist in the cited evidence, missing
documents, synthetic contamination, duplicate questions, insufficient double
review and implausible label distributions.

Usage (from backend/):
    python tests/evals/retrieval_v2/review_quality.py \
      --dataset tests/evals/retrieval_v2/datasets/genuine_public/cases.jsonl \
      --manifest tests/evals/retrieval_v2/datasets/genuine_public/manifest.json \
      --corpus /tmp/phase1-pool/candidate_pool.json --output /tmp/quality.json

Exit codes: 0 = no failures (WARN/empty allowed), 1 = at least one FAIL, 2 = bad input.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import schema  # noqa: E402

DOUBLE_REVIEW_MIN = 0.20
HIGH_RISK_SLICES = {"temporal_conflict", "outdated_source", "contradictory_evidence", "correction_history"}
LOW_RESOURCE_LANGUAGES = {"pcm", "ha", "yo", "ig"}


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).strip()


def _tokens(text: str) -> set[str]:
    return set(_normalise(text).split())


def _similar(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _corpus_documents(corpus: dict) -> tuple[dict[str, dict], str | None]:
    docs = corpus.get("genuine") or corpus.get("documents") or []
    return {str(doc.get("document_key")): doc for doc in docs}, corpus.get("provenance")


def run_checks(dataset_path: str, manifest_path: str, corpus_path: str | None = None) -> dict[str, Any]:
    fails: list[str] = []
    warns: list[str] = []
    checks: list[str] = []

    cases = schema.load_cases(dataset_path)
    manifest = schema.load_manifest(manifest_path)
    summary = schema.summarize(cases)
    checks.append("schema: parsed")

    if summary["reviewed"] != manifest.reviewed_cases:
        fails.append(
            f"manifest reviewed_cases={manifest.reviewed_cases} does not match dataset reviewed={summary['reviewed']}"
        )
    if manifest.provenance not in ("genuine_public_evidence", "test_fixture", "organiser_synthetic"):
        fails.append(f"unknown manifest provenance {manifest.provenance!r}")
    checks.append("manifest: counts checked")

    if not cases:
        return {
            "status": "empty",
            "dataset": manifest.dataset_id,
            "provenance": manifest.provenance,
            "checks": checks + ["labels: none (no benchmark is possible)"],
            "failures": fails,
            "warnings": warns + ["dataset is empty; this is honest and blocks scoring"],
            "summary": summary,
        }

    if manifest.provenance == "test_fixture":
        non_fixture = [c.case_id for c in cases if not c.review or c.review.status != "synthetic_test_fixture"]
        if non_fixture:
            fails.append(f"test_fixture dataset contains non-fixture cases: {non_fixture[:5]}")

    documents: dict[str, dict] = {}
    corpus_provenance = None
    if corpus_path:
        corpus = json.loads(Path(corpus_path).read_text(encoding="utf-8"))
        documents, corpus_provenance = _corpus_documents(corpus)
        if manifest.provenance == "genuine_public_evidence":
            if corpus_provenance not in (None, "genuine_public_evidence"):
                fails.append(f"genuine dataset was given a corpus with provenance {corpus_provenance!r}")
            non_genuine = [
                key for key, doc in documents.items()
                if doc.get("provenance") not in ("genuine_published_record", "genuine_public_evidence")
            ]
            if non_genuine:
                fails.append(f"synthetic/test documents present in the genuine candidate corpus: {non_genuine[:5]}")
        checks.append("corpus: provenance checked")
    else:
        warns.append("no --corpus supplied; quote-in-evidence and document-existence checks skipped")

    # Review records
    if manifest.provenance == "genuine_public_evidence":
        unreviewed = [c.case_id for c in cases if not c.review or c.review.status != "human_reviewed"]
        if unreviewed:
            fails.append(f"non-human-reviewed cases present: {unreviewed[:5]}")
        no_annotator = [c.case_id for c in cases if not c.review or not c.review.annotator_ids]
        if no_annotator:
            fails.append(f"reviewed cases without annotator ids: {no_annotator[:5]}")
    checks.append("review: human status checked")

    # Double review: overall >=20% and all high-risk cases >=2 annotators.
    # Synthetic plumbing fixtures are exempt (they are never benchmark data).
    if manifest.provenance == "genuine_public_evidence":
        two_plus = [c for c in cases if c.review and len(c.review.annotator_ids) >= 2]
        required = max(1, int(len(cases) * DOUBLE_REVIEW_MIN + 0.999))
        if len(two_plus) < required:
            fails.append(f"double review {len(two_plus)}/{len(cases)} is below the 20% minimum ({required})")
        high_risk = [c for c in cases if HIGH_RISK_SLICES.intersection(c.slices)]
        single_high_risk = [
            c.case_id for c in high_risk if not c.review or len(c.review.annotator_ids) < 2
        ]
        if single_high_risk:
            fails.append(f"high-risk cases not double-reviewed: {single_high_risk[:5]}")
        checks.append("review: double-review allocation checked")

    # Evidence/span/citation integrity
    for case in cases:
        if not case.expected_abstention:
            if not case.expected_evidence:
                fails.append(f"{case.case_id}: answerable case has no expected evidence")
            if not case.expected_spans:
                warns.append(f"{case.case_id}: answerable case has no evidence spans")
        for document_key in case.expected_evidence:
            if documents and document_key not in documents:
                fails.append(f"{case.case_id}: expected evidence {document_key!r} not in the supplied corpus")
                continue
            document_text = str(documents[document_key].get("text") or "")
            for span in case.expected_spans:
                if span.document_id != document_key:
                    continue
                if not document_text:
                    warns.append(f"{case.case_id}: corpus has no text for {document_key}; quote not verifiable")
                elif span.quote not in document_text:
                    fails.append(f"{case.case_id}: quote not found in {document_key}: {span.quote[:60]!r}")
                elif document_text[span.start:span.end] != span.quote:
                    fails.append(f"{case.case_id}: span offsets do not match quote for {document_key}")
        for citation in case.citation_labels:
            if citation.source_document_id not in case.expected_evidence:
                fails.append(f"{case.case_id}: citation source not in expected evidence")
            if not citation.supported and not citation.reason.strip():
                warns.append(f"{case.case_id}: unsupported citation label has no reason")
        if "claim_support" in case.slices and not case.citation_labels:
            fails.append(f"{case.case_id}: claim_support slice without citation labels")
    checks.append("evidence: spans/quotes/citations checked")

    # Duplicate / near-duplicate questions
    for index, left in enumerate(cases):
        for right in cases[index + 1:]:
            if _normalise(left.question) == _normalise(right.question) or _similar(left.question, right.question) >= 0.85:
                fails.append(f"near-duplicate questions: {left.case_id} / {right.case_id}")
    checks.append("questions: duplicate check checked")

    # Distribution sanity
    unanswerable = sum(1 for c in cases if c.expected_abstention)
    if len(cases) >= 10 and unanswerable / len(cases) < 0.10:
        warns.append(f"only {unanswerable}/{len(cases)} unanswerable cases; abstention recall will be noisy")
    if all(c.language == cases[0].language for c in cases):
        warns.append("single-language dataset; no language-specific reporting possible")
    for language in LOW_RESOURCE_LANGUAGES:
        subset = [c for c in cases if c.language == language]
        if subset:
            native_note = any("native" in ((c.review.notes if c.review else "") + c.notes).lower() for c in subset)
            if not native_note:
                warns.append(f"{language} cases have no recorded native-speaker review note")
    labelled = [citation for c in cases for citation in c.citation_labels]
    if labelled and all(citation.supported for citation in labelled):
        warns.append("every citation label is supported; check for label bias before trusting supported-claim accuracy")
    if labelled and not any(not citation.supported for citation in labelled):
        warns.append("no unsupported citation labels; unsupported-claim rate cannot be measured")
    checks.append("distribution: sanity checked")

    status = "blocked" if fails else "ready"
    return {
        "status": status,
        "dataset": manifest.dataset_id,
        "provenance": manifest.provenance,
        "checks": checks,
        "failures": fails,
        "warnings": warns,
        "summary": summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mechanical quality checks for a Phase-1 annotation dataset")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--corpus", default=None,
                        help="candidate_pool.json (with --include-text for quote verification)")
    parser.add_argument("--output", default=None)
    args = parser.parse_args(argv)
    try:
        report = run_checks(args.dataset, args.manifest, args.corpus)
    except schema.SchemaError as exc:
        print(json.dumps({"status": "blocked", "failures": [f"schema: {exc}"], "warnings": []}, indent=2))
        return 1
    text = json.dumps(report, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"wrote {args.output}: status={report['status']}")
    else:
        print(text)
    return 0 if report["status"] != "blocked" else 1


if __name__ == "__main__":
    raise SystemExit(main())
