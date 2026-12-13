"""Strict schema for the Phase-1 human-reviewed retrieval and citation evaluation.

This module intentionally has no third-party imports so it can be used by
reviewers, CI and the evaluation runner without installing anything.

A dataset is a JSONL file (one case per line) plus a JSON `manifest.json`. The
runner refuses to produce benchmark numbers from cases whose review status is not
`human_reviewed`; agent-drafted or synthetic cases are allowed only as explicit
test fixtures inside unit tests.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Literal

LANGUAGES = ("en", "pcm", "ha", "yo", "ig")
SLICES = (
    "answerable_official",
    "unanswerable",
    "temporal_conflict",
    "outdated_source",
    "contradictory_evidence",
    "correction_history",
    "entity_confusion",
    "multi_passage",
    "language",
    "claim_support",
)
OUTCOMES = (
    "answered",
    "partially_answered",
    "insufficient_evidence",
    "conflicting_evidence",
    "needs_clarification",
    "out_of_scope",
)
REVIEW_STATUSES = ("human_reviewed", "agent_draft", "synthetic_test_fixture")
DATASET_PROVENANCE = ("genuine_public_evidence", "organiser_synthetic", "test_fixture")


class SchemaError(ValueError):
    """A dataset line does not satisfy the Phase-1 schema."""


class UnreviewedDatasetError(RuntimeError):
    """The dataset contains cases that a human has not reviewed."""


@dataclass(frozen=True)
class EvidenceSpan:
    document_id: str
    start: int
    end: int
    quote: str


@dataclass(frozen=True)
class ClaimCitationLabel:
    """One claim in the answer/citation evaluation set."""

    claim: str
    supported: bool
    source_document_id: str
    quote: str
    # Human-readable reason, required for unsupported/partial claims.
    reason: str = ""


@dataclass(frozen=True)
class ReviewRecord:
    status: str
    annotator_ids: tuple[str, ...]
    reviewed_at: str  # ISO 8601 UTC
    agreement: str | None = None  # e.g. "2/2", "2/3 adjudicated"
    notes: str = ""


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    question: str
    language: str
    as_of: str
    slices: tuple[str, ...]
    expected_evidence: tuple[str, ...] = ()
    expected_spans: tuple[EvidenceSpan, ...] = ()
    expected_outcome: str = "answered"
    expected_abstention: bool = False
    expected_conflict: bool = False
    citation_labels: tuple[ClaimCitationLabel, ...] = ()
    review: ReviewRecord | None = None
    notes: str = ""


@dataclass(frozen=True)
class DatasetManifest:
    dataset_id: str
    version: str
    provenance: str
    description: str
    annotation_guidelines: str
    cases_file: str
    reviewed_cases: int
    draft_cases: int
    inter_annotator_agreement: str | None = None
    limitations: tuple[str, ...] = field(default_factory=tuple)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SchemaError(message)


def _iso(value: str, field_name: str) -> None:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"{field_name} must be ISO 8601: {value!r}") from exc


def parse_case(raw: dict[str, Any], line_number: int) -> EvalCase:
    prefix = f"line {line_number}"
    _require(isinstance(raw, dict), f"{prefix}: case must be an object")
    for key in ("case_id", "question", "language", "as_of", "slices", "review"):
        _require(key in raw, f"{prefix}: missing required field {key!r}")
    case_id = str(raw["case_id"]).strip()
    _require(bool(case_id), f"{prefix}: case_id must not be empty")
    question = str(raw["question"]).strip()
    _require(3 <= len(question) <= 1000, f"{prefix}: question length must be 3..1000")
    language = str(raw["language"])
    _require(language in LANGUAGES, f"{prefix}: unsupported language {language!r}")
    slices = raw["slices"]
    _require(isinstance(slices, list) and slices, f"{prefix}: slices must be a non-empty list")
    for item in slices:
        _require(item in SLICES, f"{prefix}: unknown slice {item!r}")
    _iso(str(raw["as_of"]), f"{prefix}.as_of")

    expected_evidence = tuple(str(v) for v in raw.get("expected_evidence", []))
    expected_outcome = str(raw.get("expected_outcome", "answered"))
    _require(expected_outcome in OUTCOMES, f"{prefix}: unknown expected_outcome {expected_outcome!r}")
    expected_abstention = bool(raw.get("expected_abstention", expected_outcome != "answered"))
    expected_conflict = bool(raw.get("expected_conflict", False))
    _require(expected_abstention == (expected_outcome != "answered"),
             f"{prefix}: expected_abstention and expected_outcome disagree")

    if expected_abstention:
        _require(not expected_evidence, f"{prefix}: an abstention case must not expect evidence")
    else:
        _require(bool(expected_evidence), f"{prefix}: answerable cases must expect evidence")

    spans: list[EvidenceSpan] = []
    for span in raw.get("expected_spans", []):
        doc = str(span.get("document_id", ""))
        _require(doc in expected_evidence, f"{prefix}: span document {doc!r} not in expected_evidence")
        start, end = int(span.get("start", -1)), int(span.get("end", -1))
        _require(0 <= start < end, f"{prefix}: invalid span offsets")
        quote = str(span.get("quote", ""))
        _require(bool(quote.strip()), f"{prefix}: span quote must not be empty")
        spans.append(EvidenceSpan(doc, start, end, quote))

    citations: list[ClaimCitationLabel] = []
    for item in raw.get("citation_labels", []):
        claim = str(item.get("claim", "")).strip()
        _require(bool(claim), f"{prefix}: citation claim must not be empty")
        supported = bool(item.get("supported"))
        source = str(item.get("source_document_id", ""))
        _require(source in expected_evidence, f"{prefix}: citation source {source!r} not in expected_evidence")
        citations.append(ClaimCitationLabel(
            claim=claim, supported=supported, source_document_id=source,
            quote=str(item.get("quote", "")), reason=str(item.get("reason", "")),
        ))
    if "claim_support" in slices:
        _require(bool(citations), f"{prefix}: claim_support slices require citation_labels")

    review_raw = raw["review"]
    _require(isinstance(review_raw, dict), f"{prefix}: review must be an object")
    status = str(review_raw.get("status", ""))
    _require(status in REVIEW_STATUSES, f"{prefix}: unknown review status {status!r}")
    annotators = review_raw.get("annotator_ids", [])
    _require(isinstance(annotators, list), f"{prefix}: annotator_ids must be a list")
    reviewed_at = str(review_raw.get("reviewed_at", ""))
    if status == "human_reviewed":
        _require(len(annotators) >= 1, f"{prefix}: reviewed cases need at least one annotator")
        _require(bool(annotators) and all(str(a).strip() for a in annotators),
                 f"{prefix}: annotator ids must be non-empty")
        _iso(reviewed_at, f"{prefix}.review.reviewed_at")
    else:
        _require(not annotators or all(str(a).startswith("fixture") for a in annotators),
                 f"{prefix}: non-reviewed cases must not claim human annotators")

    return EvalCase(
        case_id=case_id, question=question, language=language, as_of=str(raw["as_of"]),
        slices=tuple(slices), expected_evidence=expected_evidence, expected_spans=tuple(spans),
        expected_outcome=expected_outcome, expected_abstention=expected_abstention,
        expected_conflict=expected_conflict, citation_labels=tuple(citations),
        review=ReviewRecord(
            status=status, annotator_ids=tuple(str(a) for a in annotators),
            reviewed_at=reviewed_at, agreement=review_raw.get("agreement"),
            notes=str(review_raw.get("notes", "")),
        ),
        notes=str(raw.get("notes", "")),
    )


def load_cases(path: str | Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    seen: set[str] = set()
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SchemaError(f"line {line_number}: invalid JSON: {exc}") from exc
        case = parse_case(raw, line_number)
        _require(case.case_id not in seen, f"line {line_number}: duplicate case_id {case.case_id!r}")
        seen.add(case.case_id)
        cases.append(case)
    return cases


def load_manifest(path: str | Path) -> DatasetManifest:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    _require(raw.get("provenance") in DATASET_PROVENANCE, "manifest: unknown provenance")
    return DatasetManifest(
        dataset_id=str(raw["dataset_id"]), version=str(raw["version"]),
        provenance=str(raw["provenance"]), description=str(raw.get("description", "")),
        annotation_guidelines=str(raw.get("annotation_guidelines", "")),
        cases_file=str(raw.get("cases_file", "cases.jsonl")),
        reviewed_cases=int(raw.get("reviewed_cases", 0)), draft_cases=int(raw.get("draft_cases", 0)),
        inter_annotator_agreement=raw.get("inter_annotator_agreement"),
        limitations=tuple(str(v) for v in raw.get("limitations", [])),
    )


def assert_human_reviewed(cases: Iterable[EvalCase], *, allow_synthetic_fixture: bool = False) -> None:
    """Refuse to produce benchmark numbers from anything a human did not review."""
    cases = list(cases)
    reviewed = [case for case in cases if case.review and case.review.status == "human_reviewed"]
    drafts = [case for case in cases if case.review and case.review.status == "agent_draft"]
    fixtures = [case for case in cases if case.review and case.review.status == "synthetic_test_fixture"]
    if allow_synthetic_fixture and fixtures and not drafts:
        return
    if reviews := [case for case in cases if not case.review]:
        raise UnreviewedDatasetError(f"{len(reviews)} case(s) have no review record")
    if drafts or fixtures:
        raise UnreviewedDatasetError(
            f"{len(drafts)} agent-drafted and {len(fixtures)} synthetic-test case(s) present; "
            f"only {len(reviewed)} human-reviewed case(s). Review the annotation worksheet and "
            "complete the review records before running benchmark metrics."
        )
    if not reviewed:
        raise UnreviewedDatasetError("dataset contains no human-reviewed cases")


def summarize(cases: Iterable[EvalCase]) -> dict[str, Any]:
    cases = list(cases)
    by_language: dict[str, int] = {}
    by_slice: dict[str, int] = {}
    for case in cases:
        by_language[case.language] = by_language.get(case.language, 0) + 1
        for slice_name in case.slices:
            by_slice[slice_name] = by_slice.get(slice_name, 0) + 1
    return {
        "cases": len(cases),
        "reviewed": sum(1 for c in cases if c.review and c.review.status == "human_reviewed"),
        "draft": sum(1 for c in cases if c.review and c.review.status == "agent_draft"),
        "fixtures": sum(1 for c in cases if c.review and c.review.status == "synthetic_test_fixture"),
        "by_language": dict(sorted(by_language.items())),
        "by_slice": dict(sorted(by_slice.items())),
        "citation_labeled_cases": sum(1 for c in cases if c.citation_labels),
    }
