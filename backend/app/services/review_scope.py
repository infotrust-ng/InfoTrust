"""A suggested reviewed scope for a fetched page, so the reviewer need not know it.

Advice only: it pre-fills the approval form, the reviewer still confirms it, and it
is never part of the review digest. Only the title and who published the page are
read, never the body, because a page's body mentions many elections in passing.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from app.services.query_analysis import NIGERIAN_STATES
from app.services.text_terms import contains_term

SCOPE_SUGGESTION_VERSION = "review-scope-v1"
NATIONAL = "nigeria"

# A state's own electoral commission runs local government elections only.
_STATE_COMMISSION = re.compile(r"\bstate independent electoral commission\b|\b[a-z]{2,4}siec\b", re.IGNORECASE)

# Most specific first. "national assembly" has no reviewed type of its own, so it is
# covered by "general" like the other parts of a general election.
_TITLE_TYPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bye_election", re.compile(r"\bbye?[- ]?elections?\b", re.IGNORECASE)),
    ("local_government", re.compile(r"\blocal government (?:council |area )?elections?\b|\barea councils? elections?\b"
                                    r"|\blga elections?\b", re.IGNORECASE)),
    ("state_house_of_assembly", re.compile(r"\bstate (?:houses? of )?assembly\b", re.IGNORECASE)),
    ("house_of_representatives", re.compile(r"\bhouse of representatives\b|\bfederal constituenc", re.IGNORECASE)),
    ("senatorial", re.compile(r"\bsenat(?:e|orial)\b", re.IGNORECASE)),
    ("governorship", re.compile(r"\bgovernorship\b|\bgubernatorial\b", re.IGNORECASE)),
    ("presidential", re.compile(r"\bpresidential\b", re.IGNORECASE)),
)
_LABEL = {
    "bye_election": "a bye-election", "local_government": "local government elections",
    "state_house_of_assembly": "the State House of Assembly election",
    "house_of_representatives": "the House of Representatives election", "senatorial": "the Senate election",
    "governorship": "the governorship election", "presidential": "the presidential election",
}


@dataclass(frozen=True)
class ScopeSuggestion:
    jurisdiction: str
    election_type: str
    reason: str
    version: str = SCOPE_SUGGESTION_VERSION

    def as_dict(self) -> dict:
        return asdict(self)


def _one_state(text: str) -> str | None:
    named = {state for state in NIGERIAN_STATES if contains_term(text, state)}
    return next(iter(named)) if len(named) == 1 else None


def suggest_scope(*, title: str | None, publisher: str | None, source_name: str | None) -> ScopeSuggestion:
    title = title or ""
    who = " ".join(part for part in (publisher, source_name, title) if part)
    if _STATE_COMMISSION.search(who):
        state = _one_state(who)
        if state:
            return ScopeSuggestion(state, "local_government",
                                   f"Published by the {state.title()} State electoral commission, "
                                   "which runs local government elections in that state only.")
    kinds = [kind for kind, pattern in _TITLE_TYPES if pattern.search(title)]
    if len(kinds) == 1:
        return ScopeSuggestion(NATIONAL, kinds[0], f"The title is about {_LABEL[kinds[0]]} only.")
    if len(kinds) > 1:
        return ScopeSuggestion(NATIONAL, "general", "The title names more than one election, so it covers them all.")
    return ScopeSuggestion(NATIONAL, "general", "A national page about elections in general, "
                                                 "like the other approved INEC pages.")
