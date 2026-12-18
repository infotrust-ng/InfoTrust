"""Shared deterministic tokenisation for retrieval and query analysis."""

from __future__ import annotations

import re

TERM = re.compile(r"\w{3,}", re.UNICODE)

# Function words and Pidgin question scaffolding. Election content words,
# names, places, dates and numbers are deliberately retained.
STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "these", "those",
        "are", "was", "were", "will", "would", "can", "could", "should", "may",
        "might", "must", "has", "have", "had", "does", "did", "doing", "done",
        "been", "being", "not", "yes", "but", "or", "if", "then", "than", "so",
        "such", "into", "onto", "over", "under", "about", "after", "before",
        "between", "during", "through", "up", "down", "out", "off", "again",
        "further", "once", "here", "there", "all", "any", "both", "each", "few",
        "more", "most", "other", "some", "own", "same", "too", "very", "just",
        "now", "also", "please", "abeg", "wetin", "whey", "wey", "dey", "na",
        "be", "go", "don", "make", "when", "what", "which", "who", "whom",
        "whose", "why", "how", "where", "whether", "your", "you", "our", "we",
        "they", "them", "their", "his", "her", "its", "it", "my", "me", "i",
        "an", "a", "in", "on", "at", "to", "of", "by", "as", "is",
    }
)


# A live countdown ("11 Months 29 Days 23 Hours 59 Mins") is saved as whatever it showed,
# often a placeholder, and is wrong a minute later. It is never evidence.
_UNIT = r"\d{1,4}\s*(?:years?|months?|weeks?|days?|hours?|hrs?|minutes?|mins?|seconds?|secs?)"
COUNTDOWN = re.compile(rf"\b{_UNIT}(?:[\s,:]+(?:and\s+)?{_UNIT}){{2,}}\b", re.IGNORECASE)


def without_countdown(text: str) -> str:
    return COUNTDOWN.sub(" ", text or "")


def tokens(text: str) -> list[str]:
    return TERM.findall((text or "").casefold())


def content_terms(text: str, limit: int | None = None) -> list[str]:
    values = [token for token in tokens(text) if token not in STOPWORDS]
    deduped = list(dict.fromkeys(values))
    return deduped[:limit] if limit is not None else deduped


def contains_term(text: str, term: str) -> bool:
    """Whole-token containment, tolerant of punctuation around a term."""
    if not term:
        return False
    pattern = r"(?<![\w])" + re.escape(term.casefold()) + r"(?![\w])"
    return re.search(pattern, (text or "").casefold(), re.UNICODE) is not None
