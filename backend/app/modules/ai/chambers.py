"""Dates of the Senate and House of Representatives elections.

The Senate and the House of Representatives together are the National Assembly
(Constitution, section 47), and INEC's calendar lists one National Assembly election.
A plain question about either date can use that entry, and the answer says so.
"""

from __future__ import annotations

import re

_CHAMBER = r"(?:senat(?:e|orial)|(?:federal )?house of rep(?:resentative)?s|(?:house of )?reps)"
_ASK = re.compile(
    r"\W*(?:when(?:['’]s| is| are| will| does| do)?|(?:what|which) (?:date|day) (?:is|are|will)|what(?:['’]s| is) the date (?:of|for)"
    r"|how (?:many|much) (?:more )?(?:days?|weeks?|months?|time) (?:(?:is|are|left|there|remaining|we|have|do) )*(?:until|till|to|before)"
    r"|how long (?:(?:is|it|left) )*(?:until|till|to|before))"
    rf" (?:the )?(?:next |upcoming |coming )?(?:2027 )?{_CHAMBER}(?: (?:and|or|&|/) (?:the )?{_CHAMBER})?"
    r"(?: district)? (?:elections?|polls?)"
    r"(?: (?:in 2027|in nigeria|coming up|coming|taking place|take place|holding|hold|be held|be|scheduled|scheduled for|going to hold))*\W*",
    re.IGNORECASE)
AS_NATIONAL_ASSEMBLY = "When is the National Assembly election?"
NOTE = ("INEC lists this as the National Assembly election. The Senate and the House of Representatives "
        "together are the National Assembly.")


def asks_chamber_date(question: str | None) -> bool:
    """Only the bare date question: a named state or district needs its own page."""
    return _ASK.fullmatch(" ".join((question or "").split())) is not None
