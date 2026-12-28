"""Days until an election, counted in code from the date the source gives.

A model must not do the sum, and a countdown clock on a web page is never evidence.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta, timezone

LAGOS = timezone(timedelta(hours=1))
COUNTDOWN_ASK = re.compile(
    r"^\W*(?:how\s+(?:many|much)\s+(?:more\s+)?(?:days?|weeks?|months?|time)|how\s+(?:long|soon|far))"
    r"\s+(?:(?:is|are|it|do|we|have|there|left|remaining|more|away|now)\s+)*"
    r"(?:until|till|til|to|before|from now (?:until|to)|is)\s+(?:the\s+)?(?P<event>.*?\belections?\b.*?)\W*$",
    re.IGNORECASE)
_MONTHS = {name.casefold(): number for number, name in enumerate(calendar.month_name) if name}
_NAMES = "|".join(_MONTHS)
DATE_PATTERN = (
    rf"\b(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m1>{_NAMES})|(?P<m2>{_NAMES})\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?)"
    r",?\s+(?P<y>20\d{2})\b")
_DATE = re.compile(DATE_PATTERN, re.IGNORECASE)


def countdown_event(text: str | None) -> str | None:
    """The election a "how long until" question is about, or None."""
    match = COUNTDOWN_ASK.match(text or "")
    return " ".join(match["event"].split()) if match else None


def dates_in(text: str) -> set[date]:
    found = set()
    for match in _DATE.finditer(text):
        try:
            found.add(date(int(match["y"]), _MONTHS[(match["m1"] or match["m2"]).casefold()],
                           int(match["d1"] or match["d2"])))
        except ValueError:
            continue
    return found


def days_left(answer: str, asked_at: datetime) -> str | None:
    """A sentence counting the days to the one date in a checked answer, or None."""
    dates = dates_in(answer)
    if len(dates) != 1:
        return None
    today = asked_at.astimezone(LAGOS).date()
    left = (dates.pop() - today).days
    if left < 0:
        return None
    if left == 0:
        return "That is today."
    return f"That is {left} day{'' if left == 1 else 's'} from today, {today.day} {calendar.month_name[today.month]} {today.year}."
