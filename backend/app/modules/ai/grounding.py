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


# INEC's pages write it like a name, but every language has its own word for it.
_POLLING_UNIT = re.compile(r"\bPolling Units?\b")


def protected_spans(text: str) -> list[str]:
    """Numbers and names that a translation must keep exactly."""
    names = PROPER.findall(_POLLING_UNIT.sub(lambda m: m[0].lower(), text))
    return list(dict.fromkeys([*NUMBER.findall(text), *names]))


_ORDINAL = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b", re.IGNORECASE)
_CLOCK = re.compile(r"\b(\d{1,2})(?:[.:](\d{2}))?\s*([ap])\.?m\b", re.IGNORECASE)


_ROUNDED = re.compile(r"(?<![\w.,])(\d{1,3})([KM])(?![A-Za-z0-9])")


# One card, written four ways: "Permanent Voter Cards", "PERMANENT VOTERS' CARD", "PVCs", "PVC".
_VOTER_CARD = re.compile(r"\bPermanent Voters?(?:['\u2019]s?)? Cards?\b|\bPVCs\b", re.IGNORECASE)


def _clock(match: re.Match) -> str:
    hour = int(match[1])
    if not 1 <= hour <= 12:
        return match[0]
    return f"{hour % 12 + (12 if match[3].lower() == 'p' else 0)}:{match[2] or '00'}"


def same_form(text: str) -> str:
    """Write days, times, round numbers and the voter card one way: "14th" as "14", "177K" as "177,000".

    Only the writing changes. Another day, time or amount, or AM for PM, does not match.
    """
    text = _ROUNDED.sub(lambda m: m[1] + (",000" if m[2] == "K" else ",000,000"), text)
    return _CLOCK.sub(_clock, _ORDINAL.sub(r"\1", _VOTER_CARD.sub("PVC", text)))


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
    text, cited_excerpts = same_form(text), same_form(cited_excerpts)
    if any(not has_token(cited_excerpts, n) for n in NUMBER.findall(text)):
        issues.append("UNGROUNDED_NUMBER")
    # INEC prints some notices in capitals: "THE 7TH OF JANUARY 2027" names the same month as "7 January 2027".
    if any(not has_token(cited_excerpts, p) and not has_token(cited_excerpts, p.upper()) for p in PROPER.findall(text)):
        issues.append("UNGROUNDED_NAME")
    return issues
