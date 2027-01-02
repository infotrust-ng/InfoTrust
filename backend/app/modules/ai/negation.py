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


# How Hausa opens "ba … ba". People and speech services also write "ba zan" as "bazan". Some of
# these are ordinary words as well ("baki", mouth), so they count only with the closing "ba".
_HAUSA_OPENINGS = frozenset(
    "ba bà bai bài ban baka baki bata bamu baku basu ba'a "
    "bazan bazaka bazaki bazai bazata baza bazaa bazamu bazaku bazasu".split())
_YORUBA_PRONOUNS = frozenset("mi o a ẹ wọn".split())


def _hausa_frames(words: list[str]) -> int:
    opening = None
    frames = 0
    for index, word in enumerate(words):
        if opening is not None and index > opening + 1 and word == "ba":
            frames += 1
            opening = None
        elif word in _HAUSA_OPENINGS and (opening is None or word in ("ba", "bà")):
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
                # "-ghi" follows e, i, o and u, and is written after the other vowels too.
                if len(form) > 4 and form.endswith(("ghị", "ghi")) and form[-4] in "aeiouịọụ":
                    markers["ig:" + form] += 1
        if "yo" in languages:
            markers.update(word for word in words if word in {"kò", "má", "kìí"})
            markers.update("kì í" for pair in zip(words, words[1:]) if pair == ("kì", "í"))
            # "mi ò lè" is the everyday form of "mi kò lè".
            markers.update("ò" for pair in zip(words, words[1:]) if pair[0] in _YORUBA_PRONOUNS and pair[1] == "ò")
        if "pcm" in languages:
            markers.update(word for word in words if word in {"neva", "ne̱va"})
    return markers


_NONE = {
    "en": re.compile(r"\b(?:none|nobody|nothing)\b"),
    "pcm": re.compile(r"\b(?:none|nobody|nothing)\b"),
    "ha": re.compile(r"\bbabu\b"),
    "yo": re.compile(r"\bláì(?:sí|ní)\b"),
}


def none_markers(text: str, language: str) -> int:
    """How often "nobody", "nothing" or "without" is said in a word that ``negation_markers`` leaves out.

    Only for comparing a text with its translation: "Nobody can vote without a PVC" is said with
    other kinds of words in each language. In a claim, "babu" does not turn the claim round.
    """
    pattern = _NONE.get(language)
    return len(pattern.findall(unicodedata.normalize("NFC", text.casefold()))) if pattern else 0
