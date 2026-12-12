"""Explicit temporal interpretations. Civil dates use the service's Nigerian timezone."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

LAGOS = timezone(timedelta(hours=1))
DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2} [A-Za-z]+ \d{4}|[A-Za-z]+ \d{1,2},? \d{4})\b")
KNOWLEDGE = re.compile(r"\b(?:known|available|recorded|learned|knew)\s+(?:(?:to|by) infotrust\s+)?(?:as of|on|by|before)\b", re.I)
VALID = re.compile(r"\b(?:valid|effective|applicable|in force|applied)\s+(?:as of|on|at|from)\b", re.I)


@dataclass(frozen=True)
class TemporalQuery:
    mode: str
    known_at: datetime
    valid_at: datetime


def interpret(text: str, now: datetime) -> TemporalQuery:
    known, valid = KNOWLEDGE.search(text), VALID.search(text)
    mode = "current"
    if known or valid or re.search(r"\bas of\b", text, re.I):
        mode = "known" if known else "valid" if valid else "ambiguous"
        matches = DATE.findall(text)
        if len(matches) == 1 and not (known and valid):
            for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
                try:
                    day = datetime.strptime(matches[0].replace(",", ""), fmt).replace(tzinfo=LAGOS)
                except ValueError:
                    continue
                # 'before' excludes the named day. 'by/on' includes its last microsecond.
                instant = (day if re.search(r"\bbefore\b", text, re.I) else day + timedelta(days=1)) - timedelta(microseconds=1)
                if mode == "known":
                    if instant > now:
                        break
                    return TemporalQuery(mode, instant, instant)
                if mode == "valid":
                    return TemporalQuery(mode, now, instant)
        mode = "ambiguous"
    elif re.search(r"\b(?:revised|corrected) (?:official )?(?:schedule|guidance|timetable)\b", text, re.I) and not re.search(r"\b(?:between|compare|changed|original and|difference)\b", text, re.I):
        mode = "revised"
    elif re.search(r"\b(?:withdrawn|cancelled guidance|canceled guidance)\b", text, re.I):
        mode = "withdrawn"
    elif re.search(r"\b(?:future.effective|will take effect|will become effective|scheduled to take effect)\b", text, re.I):
        mode = "future"
    elif re.search(r"\b(?:previously announced|originally announced|original schedule)\b", text, re.I):
        mode = "previous"
    return TemporalQuery(mode, now, now)
