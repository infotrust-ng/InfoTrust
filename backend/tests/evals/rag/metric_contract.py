"""Versioned binary-relevance contract shared by retrieval and gate evaluations."""
from __future__ import annotations

from fractions import Fraction
from math import log2

VERSION = "temporal-ir/v1"


def ranking(ranked, expected, k):
    """Rank repeated evidence once. Missing slots still count toward Precision@K."""
    if k < 1:
        raise ValueError("k must be positive")
    top = list(dict.fromkeys(ranked))[:k]
    relevant = set(expected)
    positions = [i for i, key in enumerate(top, 1) if key in relevant]
    count = len(positions)
    if not relevant:
        return dict(hit=None, recall=None, precision=None, rr=None, ndcg=None,
                    hits=0, relevant=0)
    ideal = sum(1 / log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
    return dict(hit=bool(count), recall=Fraction(count, len(relevant)),
                precision=Fraction(count, k), rr=Fraction(1, positions[0]) if positions else Fraction(0),
                ndcg=sum(1 / log2(i + 1) for i in positions) / ideal,
                hits=count, relevant=len(relevant))


def coverage(selected, requirements):
    """Each required passage group needs a distinct selected supporting ID."""
    owners = {}
    eligible = set(selected)

    def assign(group, visited):
        for key in sorted(eligible.intersection(requirements[group]) - visited):
            visited.add(key)
            if key not in owners or assign(owners[key], visited):
                owners[key] = group
                return True
        return False

    satisfied = sum(assign(group, set()) for group in range(len(requirements)))
    return satisfied, len(requirements)


def outcome(answerable, accepted):
    return dict(false_acceptance=bool(accepted and not answerable),
                false_abstention=bool(answerable and not accepted))
