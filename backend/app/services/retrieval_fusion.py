"""Rank fusion utilities for retrieval v2.

Reciprocal Rank Fusion combines orderings without assuming their scores share a
scale. It is deterministic and testable independently of PostgreSQL.
"""

from __future__ import annotations

from typing import Any, Hashable, Sequence


def rrf_fuse(
    rankings: Sequence[Sequence[Hashable]],
    *,
    k: int = 60,
    weights: Sequence[float] | None = None,
) -> list[tuple[Hashable, float]]:
    """Return ``(item, score)`` ordered by descending fused score.

    Repeated items within one ranking are counted once (at their best rank).
    Items absent from a ranking contribute nothing. Ties preserve the earliest
    first-seen order, which keeps the result reproducible.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    if weights is not None and len(weights) != len(rankings):
        raise ValueError("weights must match rankings")
    scores: dict[Hashable, float] = {}
    first_seen: dict[Hashable, int] = {}
    for list_index, ranking in enumerate(rankings):
        weight = 1.0 if weights is None else float(weights[list_index])
        seen: set[Hashable] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:
                continue
            seen.add(item)
            first_seen.setdefault(item, len(first_seen))
            scores[item] = scores.get(item, 0.0) + weight / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], first_seen[pair[0]]))
