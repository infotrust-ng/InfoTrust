"""Bounded written cues for vetoing clipped claims and inconsistent translations."""

import re
import unicodedata
from collections import Counter
from collections.abc import Collection

_ENGLISH = re.compile(
    r"\b(?:no|not|never|neither|nor|without|cannot|denied|denies|deny)\b|n['’]t\b"
)
_WORD = re.compile(r"[\w\u0300-\u036f]+")
_CLAUSE_BREAK = re.compile(r"[.,!?;:\n]")
# Strip only tone marks for this Igbo suffix check. Keep the underdot in ị.
_TONES = str.maketrans("", "", "\u0300\u0301\u0304")


def _hausa_frames(words: list[str]) -> int:
    opening = None
    frames = 0
    for index, word in enumerate(words):
        if opening is not None and index > opening + 1 and word == "ba":
            frames += 1
            opening = None
        elif word in {"ba", "bà", "bai", "bài"}:
            opening = index
    return frames


def negation_markers(text: str, languages: Collection[str]) -> Counter[str]:
    """Count visible cues. Model language labels and cue counts cannot certify meaning."""
    text = unicodedata.normalize("NFC", text.casefold())
    markers: Counter[str] = Counter()
    if "en" in languages or "pcm" in languages:
        markers.update(_ENGLISH.findall(text))
    for clause in _CLAUSE_BREAK.split(text):
        words = _WORD.findall(clause)
        if "ha" in languages:
            frames = _hausa_frames(words)
            if frames:
                markers["ha:ba...ba"] += frames
        if "ig" in languages:
            for word in words:
                toneless = unicodedata.normalize("NFD", word).translate(_TONES)
                form = unicodedata.normalize("NFC", toneless)
                if len(form) > 3 and form.endswith("ghị") and form[-4] in "aeiouịọụ":
                    markers["ig:" + form] += 1
        if "yo" in languages:
            markers.update(word for word in words if word in {"kò", "má", "kìí"})
            markers.update("kì í" for pair in zip(words, words[1:]) if pair == ("kì", "í"))
        if "pcm" in languages:
            markers.update(word for word in words if word in {"neva", "ne̱va"})
    return markers
