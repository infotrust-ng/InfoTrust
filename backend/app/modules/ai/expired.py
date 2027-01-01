"""Say so when the last day that a source gives has passed.

INEC's notice about collecting voter cards runs "to Thursday, 31st December, 2026". The page
stays online, so without this check it would go on sending people to its offices afterwards.
On 1 January INEC extended the period with a page that gives only the two dates: "FROM THURSDAY,
THE 31ST OF DECEMBER 2026 TO THURSDAY, THE 7TH OF JANUARY 2027". The latest last day counts, and
an earlier one is never repeated as if it still held.

Code compares the dates, never a model. The day ends at midnight in Nigeria. A notice counts
only for a statement about the same thing, and only for the last day it gives for that.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from .countdown import DATE_PATTERN, LAGOS, dates_in
from .qa_validation import CARD_COLLECTION

# The day must follow straight on: a headline such as "CLOSE OF PVC COLLECTION December 06, 2026" gives
# the day it was published, not a last day.
_PERIOD = re.compile(
    r"\b(?:to|until|till|through|by|before|deadline(?: is| was)?|closes|closed|ends|ended)[:,]? (?:on )?(?:midnight (?:on |of )?)?"
    rf"(?:the )?(?:\w+day,? )?(?:the )?{DATE_PATTERN}", re.IGNORECASE)
_COLLECTION = re.compile(r"\bPVC collection\b|\bcollection of (?:the )?(?:PVCs?|permanent voter)", re.IGNORECASE)
# Downloading or printing a card is something else than collecting one.
_DOWNLOAD = re.compile(r"\b(?:download|print)", re.IGNORECASE)
_COLLECT = re.compile(r"\b(?:collect|pick(?:ing|ed)? (?:it |them )?up)", re.IGNORECASE)
_CARD = re.compile(r"\bPVCs?\b|\bcards?\b", re.IGNORECASE)
_MONTH = "|".join(name for name in calendar.month_name if name)
# Any day, also without its year.
_ANY_DAY = re.compile(
    rf"\b(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?,? (?:of )?(?P<m1>{_MONTH})|(?P<m2>{_MONTH}),? (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?)\b",
    re.IGNORECASE)
# "The election is on 16 January 2027", said on 17 January.
_ELECTION_ON = re.compile(
    rf"\belections? (?:is|are|will (?:be|hold|take place)|takes? place|holds?)\b(?: \w+){{0,3}}? (?:on|for) (?:\w+day,? )?{DATE_PATTERN}",
    re.IGNORECASE)
# Words that say it is over already.
_CLOSED = re.compile(
    r"\b(?:has|have|had) (?:now |already )?(?:ended|closed|passed|expired|stopped)\b|\b(?:is|are) (?:now |already )?over\b"
    r"|\bno longer\b|\btoo late\b|\b(?:ended|closed) (?:on|in|at)\b", re.IGNORECASE)
# "INEC will not extend it beyond 31 December" must not become "beyond 7 January".
_NO_EXTENSION = re.compile(r"(?:\b(?:no|not|never|cannot|without)\b|n['\u2019]t\b)[^.;]*\bexten(?:d|s)", re.IGNORECASE)
_WARDS = re.compile(r"\bwards?\b|\bregistration areas?\b", re.IGNORECASE)
_OFFICES = re.compile(r"\boffices?\b", re.IGNORECASE)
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


Page = tuple[str, str]  # publisher and text of an approved page


@dataclass(frozen=True)
class Latest:
    """The latest last day that approved pages give for something, and the page that gives it."""

    day: date
    page: Page
    earlier: frozenset[date]  # last days that it replaces
    collecting: bool  # it is about collecting voter cards


def latest(statement: str, cited: Iterable[Page], others: Iterable[Page] = ()) -> Latest | None:
    """``cited``: the sources of the statement. ``others``: the rest of the approved text that was found."""
    known = [(day, page) for page in cited if (day := last_day(statement, page[1]))]
    if not known:
        return None
    collecting = any(day == last_day("PVC collection", page[1]) for day, page in known)
    for page in others:
        days = [last_day(statement, page[1])]
        if collecting and _COLLECTION.search(page[1]):
            # An extension may name no office, so it need not share a word with "go to your LGA office".
            days.append(last_day("PVC collection", page[1]))
        known += [(day, page) for day in days if day]
    day, page = max(known, key=lambda item: item[0])
    return Latest(day, page, frozenset(other for other, _ in known if other < day), collecting)


def ended(statement: str, cited: Iterable[Page], asked_at: datetime, others: Iterable[Page] = ()) -> str | None:
    """What to say in place of a statement whose period is over, by the latest day that any page gives."""
    found = latest(statement, cited, others)
    if found is None or found.day >= asked_at.astimezone(LAGOS).date():
        return None
    about = "PVC collection" if found.collecting else "this"
    who = _who(found.page)
    return (f"{who}'s published last day for {about} was {_long(found.day)}. "
            f"Please check with {who} for any extension or other option.")


def extension(found: Latest | None, asked_at: datetime) -> str | None:
    """One sentence about an extension of PVC collection that is still running."""
    if found is None or not found.collecting or not found.earlier or found.day < asked_at.astimezone(LAGOS).date():
        return None
    return f"{_who(found.page)} has extended PVC collection to {_long(found.day)}."


def with_extension(statement: str, found: Latest | None, asked_at: datetime) -> str | None:
    """The statement with the new last day in place of the old one, or None if it can stay as it is."""
    sentence = extension(found, asked_at)
    if sentence is None or _written(found.day).search(statement):
        return None
    old = [day for day in found.earlier if _written(day).search(statement)]
    if not old:
        # "Collection in the wards is over" is true. "PVC collection has ended" is not.
        return sentence if _CLOSED.search(statement) and not _WARDS.search(statement) else None
    if (_CLOSED.search(statement) or _NO_EXTENSION.search(statement)
            or any(_was(day).search(statement) for day in old)):
        return sentence
    text = statement
    for day in old:
        text = _since(day).sub(f"until {_long(found.day)}", text)
        text = _written(day).sub(_long(found.day), text)
    return text


def collection_ended(questions: Iterable[str], cited: Iterable[Page], asked_at: datetime,
                     others: Iterable[Page] = ()) -> str | None:
    """The same as ``ended``, for somebody who asks about collecting a voter card when no other answer was found."""
    if not asks_collection(questions):
        return None
    return ended("PVC collection", [page for page in cited if _COLLECTION.search(page[1])], asked_at, others)


def asks_collection(questions: Iterable[str]) -> bool:
    return any((CARD_COLLECTION.search(question) or _COLLECTION.search(question)) and not _DOWNLOAD.search(question)
               for question in questions)


def collection_details(cited: Iterable[Page], asked_at: datetime, others: Iterable[Page] = ()) -> list[tuple[str, Page]]:
    """INEC's own sentence about the offices with the new last day, and the extension. Empty without an extension.

    For a model that takes the old and the new last day for a contradiction.
    """
    cited = list(cited)
    found = latest("PVC collection", [page for page in cited if _COLLECTION.search(page[1])], others)
    sentence = extension(found, asked_at)
    if sentence is None:
        return []
    said = []
    for page in cited:
        for part in re.split(r"(?<=[.!?;]) ", " ".join(page[1].split())):
            if (_COLLECTION.search(part) and _OFFICES.search(part) and len(part) <= 400
                    and (text := with_extension(part, found, asked_at)) and text != sentence):
                text = re.sub(r"^After this period, ", "", text)
                said.append((text[:1].upper() + text[1:], page))
    return [*said[:1], (sentence, found.page)]


def unsourced_download_day(statement: str, excerpts: Iterable[str]) -> bool:
    """A day for downloading a voter card that no cited page gives for downloading.

    INEC's extension of 1 January 2027 is about collecting. Every number in "Downloading ends on
    7 January 2027" stands on that page, and the sentence is still wrong.
    """
    if not _CARD.search(statement):
        return False
    given = {day for excerpt in excerpts for day, about in _days_about(excerpt) if about == "download"}
    return any(about == "download" and day not in given for day, about in _days_about(statement))


def _days_about(text: str) -> list[tuple[tuple[int, str], str | None]]:
    """Each day in a text, and whether it is about downloading or collecting: the nearest such word before
    it in the sentence, or else the first one after it."""
    found = []
    for sentence in re.split(r"(?<=[.!?;]) ", " ".join(text.split())):
        words = sorted([(m.start(), "download") for m in _DOWNLOAD.finditer(sentence)]
                       + [(m.start(), "collect") for m in _COLLECT.finditer(sentence)])
        for match in _ANY_DAY.finditer(sentence):
            before = [about for at, about in words if at < match.start()]
            after = [about for at, about in words if at > match.start()]
            day = int(match["d1"] or match["d2"]), (match["m1"] or match["m2"]).casefold()
            found.append((day, before[-1] if before else after[0] if after else None))
    return found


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


def _who(page: Page) -> str:
    return "INEC" if page[0] == "Independent National Electoral Commission" else page[0]


def _day_pattern(day: date) -> str:
    """This day however it is written, with or without its weekday and year."""
    name = calendar.month_name[day.month]
    month = rf"{name[:3]}(?:{name[3:]})?\b\.?"
    th = "(?:st|nd|rd|th)?"
    return (rf"(?:\b\w+day,? )?(?:\bthe )?\b(?:{day.day}{th}(?: of)? {month}|{month} {day.day}{th}\b)(?:,? {day.year}\b)?")


def _written(day: date) -> re.Pattern[str]:
    return re.compile(_day_pattern(day), re.IGNORECASE)


def _was(day: date) -> re.Pattern[str]:
    """"The deadline was 31 December 2026", or "after 31 December 2026 nobody can"."""
    return re.compile(rf"\b(?:was|were|after|beyond|past|since) (?:on |set for )?{_day_pattern(day)}", re.IGNORECASE)


def _since(day: date) -> re.Pattern[str]:
    """"from Monday, 14th to Thursday, 31st December, 2026" or "14-31 December": a period up to this day."""
    th = "(?:st|nd|rd|th)?"
    first = rf"(?:\w+day,? )?(?:the )?(?:\d{{1,2}}{th}(?: (?:of )?[a-z]{{3,9}})?|[a-z]{{3,9}} \d{{1,2}}{th})(?:,? 20\d\d)?"
    return re.compile(rf"\b(?:from |between )?{first}(?: (?:to|until|till|through|and) | ?[-\u2013\u2014] ?){_day_pattern(day)}",
                      re.IGNORECASE)
