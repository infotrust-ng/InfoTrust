"""A few common questions whose answers a phone may keep for use without the internet.

The facts are INEC's, from the approved pages in ``PAGES``. English follows the approved page.
Any other language may be added only after a native speaker of it has approved exactly that
text: put the text in ``say`` and who approved it, and when, in ``checked``. Nobody has done
so yet, so there is only English. ``app.services.saved_answers`` offers a text only while the
page behind it is in use and unchanged.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date

CALENDAR = "https://www.inecnigeria.org/elections/calendar"
VOTING = "https://www.inecnigeria.org/voters/education"


def fingerprint(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()


# The pages these texts were written from, as approved on 19 December 2026.
PAGES = {
    CALENDAR: "8dc543675abb0dd7e982a8bfebdc1edd33cef58ebea9a62a105680d09e12be84",
    VOTING: "a1ebf98f9902fb5550995ac6aeb92c1639507e73764c290f788fcff6459152ff",
}


@dataclass(frozen=True)
class Common:
    pages: tuple[str, ...]
    last_day: date  # after this day the text is not true any more
    ask: dict[str, tuple[str, ...]]
    say: dict[str, str]
    checked: dict[str, str] = field(default_factory=dict)  # language -> native speaker's number and date

    def languages(self) -> list[str]:
        return [name for name in self.say if name == "en" or self.checked.get(name)]


COMMON: dict[str, Common] = {
    "president": Common(
        pages=(CALENDAR,), last_day=date(2027, 1, 16),
        ask={"en": ("When is the presidential election?", "What is the date of the presidential election?")},
        say={"en": "According to INEC, the presidential election is on 16 January 2027."}),
    # INEC's calendar says "Participating States": not every state votes for a governor.
    "governor": Common(
        pages=(CALENDAR,), last_day=date(2027, 2, 6),
        ask={"en": ("When is the governorship election?", "What is the date of the governorship election?")},
        say={"en": "According to INEC, the governorship election is on 6 February 2027, in the states that are "
                   "taking part."}),
    "hours": Common(
        pages=(CALENDAR, VOTING), last_day=date(2027, 2, 6),
        ask={"en": ("What time do polling units open and close?", "What time does voting start and end?")},
        say={"en": "According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. "
                   "If you are already in the queue by 2:30, you can still vote."}),
    "pvc": Common(
        pages=(CALENDAR, VOTING), last_day=date(2027, 2, 6),
        ask={"en": ("What must I bring to vote?", "What do I need to bring to vote?")},
        say={"en": "You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it."}),
    "fingerprint": Common(
        pages=(VOTING,), last_day=date(2027, 2, 6),
        ask={"en": ("What if the machine does not read my fingerprint?", "What if my fingerprint does not work?")},
        say={"en": "According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face "
                   "instead."}),
}
