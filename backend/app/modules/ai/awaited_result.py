"""Questions about who won an election that has not been held yet.

No page names a winner before the vote, so "Who won the 2027 presidential election?" found
nothing. The date on INEC's calendar answers it better: the vote is still ahead. The date
always comes from an approved page, so a postponement or the day itself changes the answer.
Only the presidential election is covered: it has one date and one result for the country.
"What are the results?" and "Did X win?" are left alone: they already find INEC pages.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime

from .countdown import LAGOS, dates_in

WHEN_IS_IT = "When is the presidential election?"
_CONTEST = r"(?:nigerian?(?:['’]?s)? )?(?:20\d{2} )?(?:nigerian? )?presidential (?:election|poll|race|vote)s?"
_ASK = re.compile(
    r"(?:(?:and|but|so|then|okay|ok),? )*"
    r"(?:who (?:has |have )?(?:won|win)(?: in)?"
    r"|who (?:is|was|are|were) the winners? (?:of|in)|who (?:has )?emerged (?:as )?(?:the )?winner (?:of|in))"
    rf" (?:the )?{_CONTEST}"
    r"(?: (?:in|of|for) (?:20\d{2}|nigeria))*",
    re.IGNORECASE)


def asks_who_won(question: str | None) -> bool:
    """Only the plain question: a named state or a primary needs its own page."""
    return _ASK.fullmatch(" ".join((question or "").split()).strip(" ?.!")) is not None


def still_ahead(question: str, statements: Iterable[str], asked_at: datetime) -> str | None:
    """What to add after the election date, or None if that date does not answer the question."""
    dates = dates_in(" ".join(statements))
    if len(dates) != 1:
        return None
    day = dates.pop()
    if any(int(year) != day.year for year in re.findall(r"\b20\d{2}\b", question)):
        return None  # asked about another election
    today = asked_at.astimezone(LAGOS).date()
    if day > today:
        return "It has not taken place yet, so there is no winner."
    if day == today:
        return "That is today. Our sources do not have a result yet."
    return None
