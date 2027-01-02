"""Whether what was heard is one of the five prepared questions, or may be.

The same letters are the same question: spaces, capitals, tone marks and punctuation do not
count. A few letters more or less may be a spelling or hearing mistake. That is never answered:
InfoTrust first asks "Did you mean ...?" and goes on only after a yes.

These are another question, however alike they look, and are not even asked about: one with a
"not" more or less, another kind of election, a place, or a number. They get the usual checked
answer. The lists are NOT YET NATIVE-REVIEWED; a word missing from them can only cause one
question too many, never an answer.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .prepared_texts import PREPARED
from .question_reading import contest_words
from .spoken_language import fold, words_of

NIGERIAN = ("pcm", "ha", "yo", "ig")
# Chosen on the mishearings of the paid trials of 2026-12-27 and on made-up ones (see the tests).
ALIKE = 0.78
CLEARLY = 0.12  # and so much more alike than the next question
CONTEST_ALIKE = 0.65  # how clearly "president" or "governor" itself was heard

_AROUND = frozenset("please abeg biko jowo ejo infotrust hey hello hi oya sannu nnoo".split())
_NOT_ENGLISH = re.compile(r"\b(?:no|not|never|neva|nor|neither|without|cannot|cant|dont|wont|isnt|arent|doesnt|didnt)\b|n't\b")
_NOT_HAUSA = frozenset(
    "ba bai baya bata bana baka baki bama baku basa basu ba'a babu bazan bazaka bazaki bazai bazata baza bazamu bazaku bazasu "
    "kada kar".split())
_NOT_YORUBA = frozenset("ko kii laisi lai".split())
_PLACES = frozenset((
    "abia adamawa akwa ibom anambra bauchi bayelsa benue borno delta ebonyi edo ekiti enugu gombe imo jigawa kaduna kano "
    "katsina kebbi kogi kwara lagos legas eko nasarawa niger ogun ondo osun oyo plateau filato rivers sokoto taraba yobe zamfara "
    "abuja fct ibadan ghana").split())


@dataclass(frozen=True)
class Match:
    name: str
    language: str
    question: str  # as it is written in ``PREPARED``
    exact: bool


def _words(text: str) -> list[str]:
    words = words_of(text)
    while words and words[0] in _AROUND:
        words.pop(0)
    while words and words[-1] in _AROUND:
        words.pop()
    return words


def letters_apart(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, one in enumerate(a, 1):
        next_row = [i]
        for k, other in enumerate(b, 1):
            next_row.append(min(row[k] + 1, next_row[k - 1] + 1, row[k - 1] + (one != other)))
        row = next_row
    return row[-1]


def _alike(a: str, b: str) -> float:
    return 1 - letters_apart(a, b) / max(len(a), len(b), 1)


def nots(text: str, language: str) -> int:
    """How many words say "not", "never" or "without"."""
    plain, words = fold(text), words_of(text)
    if language == "ha":
        # "ban" opens a negation only when "ba" closes it: "shuga ban kasa" was "shugaban kasa".
        opened = sum(word == "ban" and "ba" in words[i + 1:] for i, word in enumerate(words))
        return sum(word in _NOT_HAUSA for word in words) + opened
    if language == "yo":
        written = [word for word in re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", text.casefold())) if word == "má"]
        pairs = list(zip(words, words[1:]))
        return (sum(word in _NOT_YORUBA for word in words) + len(written)
                + sum(pair in (("ki", "i"), ("mi", "o"), ("won", "o")) for pair in pairs))
    if language == "ig":
        return sum(len(word) > 4 and word.endswith("ghi") for word in words)
    return len(_NOT_ENGLISH.findall(plain))


def _another_question(heard: str, words: list[str], question: str, language: str) -> bool:
    if any(char.isdigit() for char in heard) or not _PLACES.isdisjoint(words):
        return True
    if nots(heard, language) != nots(question, language):
        return True
    named, wanted = contest_words(heard), contest_words(question)
    if named or not wanted:
        return named.keys() != wanted.keys()
    # "When is the election?" is not the question about the president. Something like that word must be there.
    letters = "".join(words)
    return not all(_heard_in(letters, "".join(words_of(contest))) for contest in wanted.values())


def _heard_in(letters: str, word: str) -> bool:
    size = len(word)
    return any(_alike(letters[at:at + length], word) >= CONTEST_ALIKE
               for length in range(size - 1, size + 2) for at in range(max(1, len(letters) - length + 1)))


def match_question(text: str, language: str | None) -> Match | None:
    """The prepared question that this is (``exact``) or may be, or None.

    Without a language only the same letters count, in whichever language they are.
    """
    words = _words(text)
    heard = "".join(words).replace("'", "")
    if not heard:
        return None
    codes = NIGERIAN if language is None else (language,) if language in NIGERIAN else ()
    best: dict[str, tuple[float, Match]] = {}
    for code in codes:
        for name, prepared in PREPARED.items():
            for question in prepared.ask[code]:
                written = "".join(words_of(question)).replace("'", "")
                if heard == written:
                    # The wording that was used, so that "nothing else counts" stays true of its answer.
                    return Match(name, code, question, True)
                if language is None or _another_question(text, words, question, code):
                    continue
                score = _alike(heard, written)
                if score > best.get(name, (0.0,))[0]:
                    best[name] = score, Match(name, code, question, False)
    ranked = sorted(best.values(), key=lambda item: -item[0])
    if not ranked or ranked[0][0] < ALIKE or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < CLEARLY):
        return None
    return ranked[0][1]
