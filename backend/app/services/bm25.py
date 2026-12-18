"""BM25 ranking of document chunks, each read together with its document's title."""

from __future__ import annotations

import math
from collections import Counter
from functools import lru_cache
from typing import Hashable, Sequence

from app.services.passages import extract_passages
from app.services.text_terms import tokens

K1 = 1.5
B = 0.75


@lru_cache(maxsize=64)
def _chunks(_content_hash: str, text: str, context: str, max_chars: int,
            overlap_chars: int) -> tuple[tuple[str, Counter, int], ...]:
    title = tokens(context)
    result = []
    for chunk in extract_passages(text, max_chars=max_chars, overlap_chars=overlap_chars):
        words = title + tokens(chunk.text)
        result.append((chunk.text, Counter(words), len(words)))
    return tuple(result)


def rank_documents(
    documents: Sequence[tuple[Hashable, str | None, str | None, str]],
    terms: Sequence[str],
    *,
    max_chars: int,
    overlap_chars: int,
) -> list[tuple[Hashable, float, str]]:
    """``(id, score, best chunk)`` for each matching document, best first.

    ``documents`` holds ``(id, content hash, text, context)``. A document ranks by
    its best chunk, so a long one gains nothing from its length.
    """
    chunks = [(key, *chunk) for key, digest, text, context in documents if text
              for chunk in _chunks(digest or "", text, context, max_chars, overlap_chars)]
    if not chunks or not terms:
        return []
    average = sum(size for *_, size in chunks) / len(chunks)
    weights = {}
    for term in dict.fromkeys(terms):
        holding = sum(1 for _, _, counts, _ in chunks if term in counts)
        if holding:
            weights[term] = math.log(1 + (len(chunks) - holding + 0.5) / (holding + 0.5))
    best: dict[Hashable, tuple[float, str]] = {}
    for key, body, counts, size in chunks:
        norm = K1 * (1 - B + B * size / average)
        score = sum(weight * counts[term] * (K1 + 1) / (counts[term] + norm)
                    for term, weight in weights.items() if counts[term])
        if score > 0 and (key not in best or score > best[key][0]):
            best[key] = (score, body)
    return sorted(((key, score, body) for key, (score, body) in best.items()),
                  key=lambda row: (-row[1], str(row[0])))
