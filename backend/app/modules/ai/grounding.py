"""Shared literal grounding checks for generated statements.

Used by grounded question answering (``qa_validation``) and the voice
assistant design (``voice_policy``), so both enforce exactly the same rules.
These are conservative literal checks. They do not prove a statement is true;
they block markup, invented links, and numbers or names that the cited
evidence does not contain.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*")
URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
# Capitalised words that are not the first word of a sentence: names, places, bodies.
PROPER = re.compile(r"(?<=[^\s.!?]\s)([A-Z][\w'’-]+)")
# Markup or control characters in generated text are never needed and could
# be rendered unsafely by a careless client.
UNSAFE_TEXT = re.compile(r"[<>\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Every code statement_issues() can return.
GROUNDING_CODES: tuple[str, ...] = (
    "UNSAFE_TEXT",
    "FABRICATED_SOURCE_REFERENCE",
    "UNGROUNDED_NUMBER",
    "UNGROUNDED_NAME",
)


def has_token(text: str, token: str) -> bool:
    """Whole-token match: "4" is not found in "14", "Kano" not in "Kanoa"."""
    pattern = r"(?<![\w.,:/-])" + re.escape(token) + r"(?![\w]|[.,:/-]\d)"
    return re.search(pattern, text) is not None


def protected_spans(text: str) -> list[str]:
    """Numbers and names that a translation must keep exactly."""
    return list(dict.fromkeys([*NUMBER.findall(text), *PROPER.findall(text)]))


def statement_issues(text: str, cited_excerpts: str, known_urls: Iterable[str]) -> list[str]:
    """Literal grounding failures for one statement, in a fixed severity order.

    Order: ``UNSAFE_TEXT``, ``FABRICATED_SOURCE_REFERENCE``, ``UNGROUNDED_NUMBER``,
    ``UNGROUNDED_NAME``. Callers that stop at the first failure use ``[0]``.
    """
    urls = set(known_urls)
    issues: list[str] = []
    if UNSAFE_TEXT.search(text):
        issues.append("UNSAFE_TEXT")
    if any(u.rstrip(".,;)") not in urls for u in URL.findall(text)):
        issues.append("FABRICATED_SOURCE_REFERENCE")
    if any(not has_token(cited_excerpts, n) for n in NUMBER.findall(text)):
        issues.append("UNGROUNDED_NUMBER")
    if any(not has_token(cited_excerpts, p) for p in PROPER.findall(text)):
        issues.append("UNGROUNDED_NAME")
    return issues
