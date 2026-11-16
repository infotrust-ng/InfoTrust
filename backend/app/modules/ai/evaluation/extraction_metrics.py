"""Exact-match offline metrics. These do not measure semantic correctness."""

from collections import Counter
from itertools import combinations

from ..schemas import Claim, Relevance


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _scores(matched: int, predicted: int, expected: int) -> dict:
    return {
        "matched": matched,
        "predicted": predicted,
        "expected": expected,
        "precision": _ratio(matched, predicted),
        "recall": _ratio(matched, expected),
        "f1": _ratio(2 * matched, predicted + expected),
    }


def extraction_scores(
    source: str, expected: list[Claim], predicted: list[Claim]
) -> dict:
    """Score one annotated submission, without deduplicating repeated predictions.

    Atomic exact match uses (text, kind). Span exact match additionally requires
    offsets and original_quote. Attribution scoring matches span-qualified claims
    one-to-one and includes null labels; attributed-only coverage is also reported.
    Empty denominators remain None rather than becoming perfect scores.
    """

    def assertion(claim):
        return claim.text, claim.kind

    def span(claim):
        return (*assertion(claim), claim.start, claim.end, claim.original_quote)

    gold_atoms = Counter(map(assertion, expected))
    pred_atoms = Counter(map(assertion, predicted))
    gold_spans = Counter(map(span, expected))
    pred_spans = Counter(map(span, predicted))
    gold_attribution = Counter((span(claim), claim.attribution) for claim in expected)
    pred_attribution = Counter((span(claim), claim.attribution) for claim in predicted)
    attribution_matches = gold_attribution & pred_attribution
    span_matches = sum((gold_spans & pred_spans).values())
    attributed_gold = sum(claim.attribution is not None for claim in expected)
    attributed_correct = sum(
        count
        for (_, attribution), count in attribution_matches.items()
        if attribution is not None
    )
    valid_spans = sum(
        0 <= claim.start < claim.end <= len(source)
        and source[claim.start : claim.end] == claim.original_quote
        for claim in predicted
    )
    return {
        "atomic_exact": _scores(
            sum((gold_atoms & pred_atoms).values()), len(predicted), len(expected)
        ),
        "span_exact": _scores(span_matches, len(predicted), len(expected)),
        "source_span_validity": {
            "valid": valid_spans,
            "total": len(predicted),
            "accuracy": _ratio(valid_spans, len(predicted)),
        },
        "attribution": {
            "correct": sum(attribution_matches.values()),
            "matched_spans": span_matches,
            "accuracy_on_matched_spans": _ratio(
                sum(attribution_matches.values()), span_matches
            ),
            "attributed_correct": attributed_correct,
            "attributed_expected": attributed_gold,
            "attributed_coverage": _ratio(attributed_correct, attributed_gold),
        },
    }


def relevance_signature(relevance: Relevance) -> tuple:
    """Exclude rationale wording; topic order does not determine relevance."""
    return relevance.relevant, tuple(sorted(set(relevance.topics)))


def relevance_scores(expected: list[Relevance], predicted: list[Relevance]) -> dict:
    if len(expected) != len(predicted):
        raise ValueError("expected and predicted cases must align")
    correct = sum(
        relevance_signature(a) == relevance_signature(b)
        for a, b in zip(expected, predicted)
    )
    return {
        "correct": correct,
        "total": len(expected),
        "accuracy": _ratio(correct, len(expected)),
    }


def relevance_consistency(groups: dict[str, list[Relevance]]) -> dict:
    """Agreement across controlled viewpoint swaps, not proof of fair accuracy.

    Groups must be explicitly annotated as same-topic counterfactuals. Consistently
    wrong predictions can score 1.0 here; also report relevance_scores against gold.
    """
    compared = consistent = 0
    for values in groups.values():
        if len(values) < 2:
            raise ValueError("each comparison group requires at least two cases")
        for first, second in combinations(values, 2):
            compared += 1
            consistent += relevance_signature(first) == relevance_signature(second)
    return {
        "consistent_pairs": consistent,
        "compared_pairs": compared,
        "agreement": _ratio(consistent, compared),
    }
