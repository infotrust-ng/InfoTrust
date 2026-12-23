"""Read common mishearings and misspellings of election names as the real name.

Speech-to-text often hears "governorship election" as "governmental election", and
people type "governoship" or "presidental". Without this, a clear question is met with
"Which election do you mean?". The voter's own words are kept for display and records;
only the reading passed to the question pipeline is corrected.

Rules are narrow on purpose: a misspelt election name is corrected anywhere, while an
ordinary English word ("governmental") is read as an election name only directly
before "election" or "poll", and never after "local".
"""

from __future__ import annotations

import re

_ELECTION = r"(?=\s+(?:elections?|polls?|race)\b)"

_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    # Words that can only be a misspelt "governorship".
    (re.compile(r"\bgov[ae]?r?n[oe]?r?s?h[ia]?p\b|\bgubernator(?:ia|ai|a)?l\b", re.IGNORECASE), "governorship"),
    # Ordinary words heard in place of "governorship", only when naming an election.
    (re.compile(r"(?<!local )\b(?:governmental|government's|governors?'?s?|guvnor(?:ship)?)"
                + _ELECTION, re.IGNORECASE), "governorship"),
    # Misspelt "presidential".
    (re.compile(r"\bpres[ie]d[ea]n(?:t?i?a|ci?a)l\b", re.IGNORECASE), "presidential"),
    (re.compile(r"\bpresident's" + _ELECTION, re.IGNORECASE), "presidential"),
    # Misspelt "senatorial".
    (re.compile(r"\bsenator[iy]?al\b", re.IGNORECASE), "senatorial"),
)


def read_contest_names(text: str) -> str:
    """The question with election names spelt as the rest of the system expects."""
    for pattern, name in _RULES:
        text = pattern.sub(lambda m, name=name: m.group(0) if m.group(0).casefold() == name else _cased(m.group(0), name),
                           text)
    return text


def _cased(original: str, name: str) -> str:
    if original.isupper():
        return name.upper()
    if original[:1].isupper():
        return name.capitalize()
    return name
