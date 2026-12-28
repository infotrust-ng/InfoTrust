"""Which languages real people have tried by voice, and how that went.

On the live site a language is spoken only when its switch is on (``VOICE_SPEAK_...``) and its
five prepared questions have passed here: each was asked by at least three real people and got the
right answer, and nobody was ever given a wrong one. Being asked to repeat, or "Did you mean ...?",
is not wrong. A test computer needs only the switch, or nobody could try the voice.

English is not listed: the owner has kept its voice on (2026-12-28).
"""

from __future__ import annotations

from .prepared_texts import PREPARED

SPEAKERS = 3

# Only the owner adds a line here: language -> person (a number, never a name) -> question -> how it
# went: "right", "repeat" (asked again, nothing answered) or "wrong".
RESULTS: dict[str, dict[str, dict[str, str]]] = {}


def passed(language: str) -> bool:
    if language == "en":
        return True
    people = RESULTS.get(language, {}).values()
    if any(result not in ("right", "repeat") for person in people for result in person.values()):
        return False
    return all(sum(person.get(name) == "right" for person in people) >= SPEAKERS for name in PREPARED)
