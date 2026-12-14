"""Metric definitions for the Phase-1 retrieval and citation evaluation.

Deterministic, dependency-free, unit tested. Nothing here touches the production
retrieval path, the evidence gate, the database or any provider.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean
from typing import Iterable, Sequence

# Versioned like the existing rag metric contract; bump when definitions change.
VERSION = "retrieval-v2/1"


@dataclass(frozen=True)
class RankingMetrics:
    k: int
    hits: int
    relevant: int
    recall: float | None
    precision: float | None
    reciprocal_rank: float | None
    ndcg: float | None
    hit: bool | None


def ranking(retrieved: Sequence[str], expected: Iterable[str], k: int) -> RankingMetrics:
    """Binary relevance ranking metrics with duplicate retrieved items collapsed.

    Missing slots count toward Precision@K (a system that returns 3 of 8 items is
    not credited for 8). Recall@K is only defined when the case is answerable.
    """
    if k < 1:
        raise ValueError("k must be positive")
    top = list(dict.fromkeys(retrieved))[:k]
    relevant = set(expected)
    if not relevant:
        return RankingMetrics(k=k, hits=0, relevant=0, recall=None, precision=None,
                              reciprocal_rank=None, ndcg=None, hit=None)
    positions = [index for index, key in enumerate(top, 1) if key in relevant]
    hits = len(positions)
    recall = hits / len(relevant)
    precision = hits / k
    rr = 1 / positions[0] if positions else 0.0
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
    ndcg = sum(1 / math.log2(position + 1) for position in positions) / ideal
    return RankingMetrics(k=k, hits=hits, relevant=len(relevant), recall=recall,
                          precision=precision, reciprocal_rank=rr, ndcg=ndcg,
                          hit=bool(positions))


def _mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return mean(present) if present else None


@dataclass(frozen=True)
class Confusion:
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int

    @property
    def precision(self) -> float | None:
        denominator = self.true_positive + self.false_positive
        return self.true_positive / denominator if denominator else None

    @property
    def recall(self) -> float | None:
        denominator = self.true_positive + self.false_negative
        return self.true_positive / denominator if denominator else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        return (2 * p * r / (p + r)) if p is not None and r is not None and (p + r) else None

    @property
    def accuracy(self) -> float | None:
        total = self.true_positive + self.false_positive + self.false_negative + self.true_negative
        return (self.true_positive + self.true_negative) / total if total else None


def confusion(expected: Iterable[bool], predicted: Iterable[bool]) -> Confusion:
    pairs = list(zip(expected, predicted, strict=True))
    tp = sum(1 for e, p in pairs if e and p)
    fp = sum(1 for e, p in pairs if not e and p)
    fn = sum(1 for e, p in pairs if e and not p)
    tn = sum(1 for e, p in pairs if not e and not p)
    return Confusion(tp, fp, fn, tn)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for a proportion (appropriate for small n)."""
    if total <= 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return (max(0.0, centre - margin), min(1.0, centre + margin))


@dataclass(frozen=True)
class CitationMetrics:
    labelled_claims: int
    cited_claims: int
    cited_correctly: int
    supported_claims: int
    supported_claims_cited_correctly: int
    unsupported_claims: int
    unsupported_claims_in_cited_set: int

    @property
    def citation_correctness(self) -> float | None:
        return self.cited_correctly / self.cited_claims if self.cited_claims else None

    @property
    def supported_claim_accuracy(self) -> float | None:
        """Of human-supported claims, how many carry a correct citation."""
        return (self.supported_claims_cited_correctly / self.supported_claims
                if self.supported_claims else None)

    @property
    def unsupported_claim_rate(self) -> float | None:
        """Of cited answer claims, the share a human marked unsupported."""
        return (self.unsupported_claims_in_cited_set / self.cited_claims
                if self.cited_claims else None)


def citation_metrics(predictions: Iterable[dict], labels: Iterable[dict]) -> CitationMetrics:
    """Compare predicted citations with human citation labels.

    ``predictions``/``labels`` are per-claim dicts with keys:
    ``claim_id``, ``supported`` (bool, human label), ``source_document_id``
    (human gold source) and, for predictions, ``cited_document_id`` (what the
    system displayed).
    """
    labels_by_id = {str(item["claim_id"]): item for item in labels}
    labelled = cited = correct = supported = supported_correct = unsupported = unsupported_cited = 0
    for prediction in predictions:
        claim_id = str(prediction.get("claim_id", ""))
        label = labels_by_id.get(claim_id)
        if label is None:
            continue
        labelled += 1
        cited_document = prediction.get("cited_document_id")
        gold_document = label.get("source_document_id")
        if cited_document:
            cited += 1
            if str(cited_document) == str(gold_document):
                correct += 1
        if bool(label.get("supported")):
            supported += 1
            if str(cited_document) == str(gold_document):
                supported_correct += 1
        else:
            unsupported += 1
            if cited_document:
                unsupported_cited += 1
    return CitationMetrics(
        labelled_claims=labelled, cited_claims=cited, cited_correctly=correct,
        supported_claims=supported, supported_claims_cited_correctly=supported_correct,
        unsupported_claims=unsupported, unsupported_claims_in_cited_set=unsupported_cited,
    )


def aggregate(cases: Iterable[dict], k: int) -> dict:
    """Aggregate per-case results into the Phase-1 metric report.

    Each case dict carries: ``expected_evidence``, ``retrieved``,
    ``expected_abstention``, ``predicted_abstention``, ``expected_conflict``,
    ``predicted_conflict``, ``expected_outcome``, ``predicted_outcome``,
    ``language``, ``slices``, ``latency_ms``, ``provider_cost_usd`` and optional
    citation predictions/labels.
    """
    rows = list(cases)
    rankings = [ranking(list(row.get("retrieved", [])), row.get("expected_evidence", []), k) for row in rows]
    recalls = [item.recall for item in rankings]
    precisions = [item.precision for item in rankings]
    rrs = [item.reciprocal_rank for item in rankings]
    ndcgs = [item.ndcg for item in rankings]

    abstention = confusion(
        [bool(row.get("expected_abstention")) for row in rows],
        [bool(row.get("predicted_abstention")) for row in rows],
    )
    conflict = confusion(
        [bool(row.get("expected_conflict")) for row in rows],
        [bool(row.get("predicted_conflict")) for row in rows],
    )
    temporal_rows = [row for row in rows if "temporal_conflict" in row.get("slices", ())
                     or "outdated_source" in row.get("slices", ())]
    temporal_correct = sum(
        1 for row in temporal_rows
        if row.get("predicted_outcome") == row.get("expected_outcome")
    )

    citation = citation_metrics(
        [prediction for row in rows for prediction in row.get("citation_predictions", [])],
        [label for row in rows for label in row.get("citation_labels", [])],
    )

    latencies = [row["latency_ms"] for row in rows if isinstance(row.get("latency_ms"), (int, float))]
    costs = [row["provider_cost_usd"] for row in rows if isinstance(row.get("provider_cost_usd"), (int, float))]
    answerable = [row for row in rows if not row.get("expected_abstention")]
    hit_count = sum(1 for row, item in zip(rows, rankings) if not row.get("expected_abstention") and item.hit)

    def language_block(language: str) -> dict:
        subset = [(row, item) for row, item in zip(rows, rankings) if row.get("language") == language]
        return {
            "cases": len(subset),
            "recall_at_k": _mean([item.recall for _, item in subset]),
            "mrr": _mean([item.reciprocal_rank for _, item in subset]),
            "answerable_hit_rate": (
                sum(1 for row, item in subset if not row.get("expected_abstention") and item.hit)
                / max(1, sum(1 for row, _ in subset if not row.get("expected_abstention")))
            ),
        }

    languages = sorted({str(row.get("language")) for row in rows})
    return {
        "metric_version": VERSION,
        "k": k,
        "cases": len(rows),
        "answerable_cases": len(answerable),
        "unanswerable_cases": len(rows) - len(answerable),
        "retrieval": {
            "recall_at_k": _mean(recalls),
            "recall_at_k_ci95": wilson_interval(hit_count, len(answerable)) if answerable else None,
            "precision_at_k": _mean(precisions),
            "mrr": _mean(rrs),
            "ndcg_at_k": _mean(ndcgs),
            "answerable_hit_rate": (hit_count / len(answerable)) if answerable else None,
        },
        "abstention": {
            "precision": abstention.precision,
            "recall": abstention.recall,
            "f1": abstention.f1,
            "accuracy": abstention.accuracy,
            "confusion": abstention.__dict__,
        },
        "conflict_detection": {
            "precision": conflict.precision,
            "recall": conflict.recall,
            "f1": conflict.f1,
            "confusion": conflict.__dict__,
        },
        "temporal_accuracy": {
            "cases": len(temporal_rows),
            "correct": temporal_correct,
            "accuracy": (temporal_correct / len(temporal_rows)) if temporal_rows else None,
        },
        "citations": {
            "labelled_claims": citation.labelled_claims,
            "citation_correctness": citation.citation_correctness,
            "supported_claim_accuracy": citation.supported_claim_accuracy,
            "unsupported_claim_rate": citation.unsupported_claim_rate,
            "note": "null when no human-labelled predictions are supplied; never reported as zero",
        },
        "latency_ms": {
            "mean": _mean(latencies),
            "p50": _percentile(latencies, 0.5),
            "p95": _percentile(latencies, 0.95),
        },
        "cost": {
            "provider_cost_usd_total": round(sum(costs), 6) if costs else 0.0,
            "provider_cost_usd_per_query": round(mean(costs), 6) if costs else 0.0,
            "note": "retrieval is local and has no provider cost; model cost is recorded only when a live provider is used",
        },
        "by_language": {language: language_block(language) for language in languages},
    }


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]
