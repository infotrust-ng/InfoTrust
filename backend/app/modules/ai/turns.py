"""What kind of turn a person took in a conversation, and the words that fit it.

"When is the governorship election?" asks. "You sure it's February 6th?" checks a value
the person states. "Tell me more" asks for the rest. All three are answered from the same
approved sources through the same checks; only the first words of the reply differ.

Code decides everything here, never a model: whether a turn is a check, which date the
person said, and whether the checked answer agrees. A "yes" is given only when the checked
answer names exactly one date and it is the person's date. Anything less clear gets the
plain answer, so a misread turn costs some warmth, never a wrong "yes".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .spoken_language import words_of

TurnType = Literal["question", "check", "more"]
Verdict = Literal["same", "differs"]

_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_MONTH = r"(?P<{name}>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?" \
         r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_DAY = r"(?P<{name}>[0-3]?\d)(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(?P<{name}>(?:19|20)\d{{2}}))?"
_DATE = re.compile(
    r"\b(?:" + _DAY.format(name="d1") + r"(?:\s+of)?\s+" + _MONTH.format(name="m1") + _YEAR.format(name="y1")
    + r"|" + _MONTH.format(name="m2") + r"\s+(?:the\s+)?" + _DAY.format(name="d2") + _YEAR.format(name="y2")
    + r"|the\s+(?P<d3>[0-3]?\d)(?:st|nd|rd|th))\b",
    re.IGNORECASE)

# A question that asks for something is not a check, even if it names a date.
_ASKS_FOR = re.compile(r"^\W*(?:when|what|where|which|who|whom|whose|how|why)\b", re.IGNORECASE)
_CHECKS = re.compile(
    r"^\W*(?:(?:so|and|but|okay|ok|wait|hmm|oh)\W+)*(?:is|isn['’]?t|are|aren['’]?t|was|wasn['’]?t|will|won['’]?t|did|does"
    r"|it['’]?s|its|you|are you|really|confirm|can you confirm)\b"
    r"|\b(?:sure|really|correct|right|true|i thought|isn['’]?t it|is it not|confirm)\b",
    re.IGNORECASE)
_MORE = re.compile(
    r"^\W*(?:(?:and|okay|ok|so|please|can you|could you)\W+)*(?:tell me more(?: about (?:it|that|this))?"
    r"|(?:give me |i want )?more (?:details|detail|information|info)|explain(?: (?:it|that|this|more|further))?"
    r"|go on|say more|what else)(?:\W+please)?\W*$",
    re.IGNORECASE)

# "Tell me more" in Pidgin, Hausa, Yoruba and Igbo, without tone marks. Not native-reviewed.
_MORE_LOCAL = re.compile(
    r"(?:(?:abeg|don allah|e jowo|jowo|biko) )?(?:tell me more|talk more|yarn me more|wetin else|explain am well"
    r"|(?:ka |ki |a )?(?:kara|yi) (?:min |mini )?(?:karin )?bayani|fada min kari|me kuma"
    r"|(?:e )?so (?:die )?si i(?: fun mi)?|(?:e )?salaye si i|kini mii"
    r"|gwakwuo m|kwukwuo|kowakwuo|kowaa ozo|gini ozo)(?: abeg| biko| don allah| jowo)?")


@dataclass(frozen=True)
class SaidDate:
    """A date as said: the month and year may be missing ("the 13th")."""
    day: int
    month: int | None
    year: int | None

    def spoken(self) -> str:
        if self.month is None:
            return f"the {self.day}{_ordinal(self.day)}"
        words = f"{self.day} {_MONTHS[self.month - 1].title()}"
        return f"{words} {self.year}" if self.year else words

    def agrees(self, other: SaidDate) -> bool:
        return (self.day == other.day
                and (self.month is None or other.month is None or self.month == other.month)
                and (self.year is None or other.year is None or self.year == other.year))


def dates_in(text: str) -> list[SaidDate]:
    found = []
    for match in _DATE.finditer(text):
        day = int(match["d1"] or match["d2"] or match["d3"])
        month_word = match["m1"] or match["m2"]
        month = next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(month_word.casefold()[:3])) \
            if month_word else None
        year = match["y1"] or match["y2"]
        if 1 <= day <= 31:
            found.append(SaidDate(day, month, int(year) if year else None))
    return found


def turn_type(text: str) -> TurnType:
    """The kind of turn, from the person's own words."""
    if _MORE.match(text) or _MORE_LOCAL.fullmatch(" ".join(words_of(text))):
        return "more"
    if len(dates_in(text)) == 1 and not _ASKS_FOR.match(text) and _CHECKS.search(text):
        return "check"
    return "question"


def check_reply(text: str, statements: list[str]) -> tuple[Verdict, str] | None:
    """The first words for a check: "Yes, that's right." or "No, not 13 February."

    None unless the checked statements name exactly one date, and the person said one.
    """
    said = dates_in(text)
    if len(said) != 1:
        return None
    named: list[SaidDate] = []
    for found in (date for statement in statements for date in dates_in(statement)):
        if not any(found.agrees(other) for other in named):
            named.append(found)
    if len(named) != 1 or named[0].month is None:
        return None
    if said[0].agrees(named[0]):
        return "same", "Yes, that's right."
    return "differs", f"No, not {said[0].spoken()}."


def without_repeats(text: str) -> str:
    """Drop a run of two or more words said again straight after itself.

    Speech-to-text often hears "February 6th, 2027? 6th, 2027." for one date.
    """
    words = text.split()
    plain = [re.sub(r"[^\w']", "", word).casefold() for word in words]
    i = 0
    while i < len(words):
        for size in range(min(8, (len(words) - i) // 2), 1, -1):
            if plain[i:i + size] == plain[i + size:i + 2 * size] and all(plain[i:i + size]):
                del words[i + size:i + 2 * size]
                del plain[i + size:i + 2 * size]
                break
        else:
            i += 1
    return " ".join(words)


def _ordinal(day: int) -> str:
    if 11 <= day % 100 <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
