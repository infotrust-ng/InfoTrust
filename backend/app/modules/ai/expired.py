"""Say so when the last day that a source gives has passed.

INEC's notice about collecting voter cards runs "to Thursday, 31st December, 2026". The page
stays online, so without this check it would go on sending people to its offices in January.

Code compares the dates, never a model. The day ends at midnight in Nigeria. A notice counts
only for a statement about the same thing, and only for the last day it gives for that.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from datetime import date, datetime

from .countdown import DATE_PATTERN, LAGOS, dates_in
from .qa_validation import CARD_COLLECTION

# The day must follow straight on: a headline such as "CLOSE OF PVC COLLECTION December 06, 2026" gives
# the day it was published, not a last day.
_PERIOD = re.compile(
    r"\b(?:to|until|till|through|by|before|deadline(?: is| was)?|closes|closed|ends|ended)[:,]? (?:on )?(?:midnight (?:on |of )?)?"
    rf"(?:the )?(?:\w+day,? )?{DATE_PATTERN}", re.IGNORECASE)
_COLLECTION = re.compile(r"\bPVC collection\b|\bcollection of (?:the )?(?:PVCs?|permanent voter)", re.IGNORECASE)
# Downloading or printing a card is something else than collecting one.
_DOWNLOAD = re.compile(r"\b(?:download|print)", re.IGNORECASE)
# "The election is on 16 January 2027", said on 17 January.
_ELECTION_ON = re.compile(
    rf"\belections? (?:is|are|will (?:be|hold|take place)|takes? place|holds?)\b(?: \w+){{0,3}}? (?:on|for) (?:\w+day,? )?{DATE_PATTERN}",
    re.IGNORECASE)
_SAME_IN_ANY_NOTICE = frozenset("""the and for from this that will are can you your its with all any not has have was were who
    inec commis electi nigeri offici nation monday tuesda wednes thursd friday saturd sunday januar februa march april may june
    july august septem octobe novemb decemb day days date last after before betwee until take place one week hours daily""".split())


def last_day(statement: str, excerpt: str) -> date | None:
    """The last day that the source gives for what the statement is about, or None."""
    said = _words(statement)
    periods = [(day, words) for day, words, near in _periods(excerpt)
               if not (_DOWNLOAD.search(statement) and not _DOWNLOAD.search(near))]
    about = [words for _, words in periods if len(said & words) >= 2]
    # One notice can give several periods for one thing: a week in the wards, then the offices.
    return max((day for day, words in periods if any(len(words & other) >= 2 for other in about)), default=None)


def _periods(excerpt: str) -> list[tuple[date, set[str], str]]:
    """Each last day in a text, with the words beside it. Pages also hold menus and headlines."""
    found = []
    for sentence in re.split(r"(?<=[.!?;]) ", " ".join(excerpt.split())):
        for match in _PERIOD.finditer(sentence):
            near = " ".join([*sentence[:match.start()].split()[-25:], *sentence[match.end():].split()[:12]])
            found += [(day, _words(near), near) for day in dates_in(match.group())]
    return found


def ended(statement: str, cited: Iterable[tuple[str, str]], asked_at: datetime,
          others: Iterable[str] = ()) -> str | None:
    """What to say in place of a statement whose period is over.

    ``cited``: publisher and text of its sources. ``others``: the rest of the approved text that was
    found. If any of it gives a later day, such as an extension, nothing is said to be over.
    """
    today = asked_at.astimezone(LAGOS).date()
    known = [(day, publisher, text) for publisher, text in cited if (day := last_day(statement, text))]
    if not known or (latest := max(known, key=lambda item: item[0]))[0] >= today:
        return None
    if any((day := last_day(statement, text)) and day >= today for text in others):
        return None
    day, publisher, text = latest
    who = "INEC" if publisher == "Independent National Electoral Commission" else publisher
    about = "PVC collection" if _COLLECTION.search(text) else "this"
    return (f"{who}'s published last day for {about} was {_long(day)}. "
            f"Please check with {who} for any extension or other option.")


def collection_ended(questions: Iterable[str], cited: Iterable[tuple[str, str]], asked_at: datetime,
                     others: Iterable[str] = ()) -> str | None:
    """The same, for somebody who asks about collecting a voter card when no other answer was found."""
    if not any((CARD_COLLECTION.search(question) or _COLLECTION.search(question)) and not _DOWNLOAD.search(question)
               for question in questions):
        return None
    notices = [(publisher, text) for publisher, text in cited if _COLLECTION.search(text)]
    return ended("PVC collection", notices, asked_at, others)


def election_passed(statement: str, asked_at: datetime) -> str | None:
    """What to add when a statement still speaks of an election date that has passed."""
    today = asked_at.astimezone(LAGOS).date()
    days = sorted({day for match in _ELECTION_ON.finditer(statement) for day in dates_in(match.group()) if day < today})
    if not days:
        return None
    return f"{' and '.join(map(_long, days))} {'have' if len(days) > 1 else 'has'} passed. Please check with INEC for the latest."


def _words(text: str) -> set[str]:
    return {word[:6] for word in re.findall(r"[a-z]{3,}", text.casefold())} - _SAME_IN_ANY_NOTICE


def _long(day: date) -> str:
    return f"{day.day} {calendar.month_name[day.month]} {day.year}"
