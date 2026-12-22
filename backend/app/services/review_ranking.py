"""Advisory ranking of pages waiting for review: which to read first.

A reviewer sees, for each pending page, a score out of 100 and its rank. The score
never changes what approval means: the reviewer still reads the page and attests to
the exact version shown. It is not part of the review digest.

Two parts, each explained on screen:

- Coverage (up to 60): common voter questions the page answers. A question counts as
  answered when one passage holds every required group of words. A question that no
  approved page answers yet is worth 20 points; one already answered is worth 5, at
  most 15 in all. Site menus and footers are removed first: a run of 8 words found
  on 3 or more pages of the same source is treated as site furniture, not content.
  The questions are written here, not taken from users: InfoTrust does not store
  what people ask.
- Quality (up to 40): publisher type, readable text, and whether its dates are current.

Warnings (past years only, duplicate text, newer version, countdown, list of people)
are shown beside the score so the reviewer knows what to check.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from typing import Iterable, Sequence

from app.services.passages import extract_passages
from app.services.text_terms import COUNTDOWN

RANKING_VERSION = "review-rank-v2"
NEW_POINTS, KNOWN_POINTS, KNOWN_MAX, COVERAGE_MAX = 20, 5, 15, 60
SHINGLE, SHARED_PAGES = 8, 3
PUBLISHER_POINTS = {"official": 20, "civil_society": 10, "media": 8}
PUBLISHER_MAX, TEXT_MAX, CURRENT_MAX = 20, 10, 10
PASSAGE_CHARS, PASSAGE_OVERLAP = 800, 80

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = (rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH},?\s+20\d\d\b"
         rf"|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d\d\b"
         r"|\b\d{1,2}/\d{1,2}/20\d\d\b")
_TIME = r"\b\d{1,2}(?::\d{2})?\s*(?:am|a\.m\.?|pm|p\.m\.?)"
_STATES = ("abia", "adamawa", "akwa ibom", "anambra", "bauchi", "bayelsa", "benue", "borno",
           "cross river", "delta", "ebonyi", "edo", "ekiti", "enugu", "gombe", "imo", "jigawa",
           "kaduna", "kano", "katsina", "kebbi", "kogi", "kwara", "lagos", "nasarawa", "niger",
           "ogun", "ondo", "osun", "oyo", "plateau", "rivers", "sokoto", "taraba", "yobe", "zamfara")
_STATE = re.compile(r"\b(?:" + "|".join(s.replace(" ", r"[\s-]+") for s in _STATES) + r")\b", re.I)


@dataclass(frozen=True)
class Question:
    text: str
    groups: tuple[str, ...]  # every group must match inside one passage
    min_states: int = 0      # and at least this many different state names


def _q(text: str, *groups: str, min_states: int = 0) -> Question:
    return Question(text, groups, min_states)


QUESTIONS: tuple[Question, ...] = (
    _q("What is an election?", r"\belections?\b", r"\belect(?:ing|ed)?\b|\bchoos|\bleaders?\b",
       r"\bcivic\b|\bdemocra|\bleaders?\b|\bcitizens?\b"),
    _q("What does INEC do?", r"\binec\b|\bcommission\b",
       r"\bconduct|\borgani[sz]e|\bfunctions?\b|\bresponsib|\boversee"),
    _q("When is the presidential election?", r"\bpresidential\b", r"\belections?\b", _DATE),
    _q("When is the governorship election?", r"\bgovernorship\b", r"\belections?\b", _DATE),
    _q("When is the State House of Assembly election?", r"\bhouses? of assembly\b", r"\belections?\b", _DATE),
    _q("Which states hold a governorship election?", r"\bgovernorship\b", min_states=5),
    _q("Who conducts local government elections?",
       r"\blocal government\b|\barea councils?\b|\bcouncil elections?\b",
       r"\bsiecs?\b|\bstate independent electoral commission"),
    _q("When is the local government election?", r"\blocal government\b|\bcouncil\b",
       r"\belections?\b|\bpolls?\b", _DATE),
    _q("Who can vote?", r"\beligib|\b18 years\b|\bqualif", r"\bvot(?:e|er|ers|ing)\b|\bregist"),
    _q("How do I register to vote?", r"\bregist", r"\bvoters?\b|\bvote\b",
       r"\bcvr\b|\bcentres?\b|\bcenters?\b|\bonline\b|\bportal\b|\bbiometric"),
    _q("How do I get my PVC?", r"\bpvcs?\b|\bpermanent voters?'?s? cards?\b",
       r"\bcollect|\bdownload|\bpick up\b|\bobtain"),
    _q("What time do polling units open?", r"\bpolling units?\b|\bpolls?\b",
       r"\bopens?\b|\bcommence|\bstarts?\b", _TIME),
    _q("What do I need to bring to vote?", r"\bpvcs?\b|\bpermanent voters?'?s? cards?\b",
       r"\bpolling units?\b", r"\bbring\b|\bwith you\b|\bcarry\b|\bensure you have\b"),
    _q("How do I vote on election day?", r"\bpolling units?\b", r"\baccredit",
       r"\bballot|\bthumbprint|\bcast\b"),
    _q("What is BVAS?", r"\bbvas\b|\bbimodal voter accreditation"),
    _q("How are results announced?", r"\bresults?\b", r"\bcollat|\bdeclar|\bannounc"),
    _q("Is my vote secret?", r"\bsecret|\bsecrecy\b", r"\bvot(?:e|ing)\b|\bballot"),
    _q("What is the penalty for vote buying?", r"\bvote[\s-]buying\b|\bbuy(?:ing)? votes?\b|\bsell(?:ing)? (?:your |their )?votes?\b",
       r"\bpenalt|\boffen[cs]e|\bfine\b|\bimprison"),
    # INEC must be named beside the details: a state commission's own phone numbers
    # do not tell anyone how to reach INEC.
    _q("How do I contact INEC?", r"\binec\b|\bindependent national electoral commission\b|\biccc\b",
       r"\bcontact|\bcall\b|\bphone|\be-?mail",
       r"\b0\d{3}[\s-]?\d{3}[\s-]?\d{4}\b|\b[\w.+-]+@[\w-]+\.[\w.]+\b|\+234"),
    _q("Can I vote with a temporary voter card?", r"\btemporary voter|\btvcs?\b", r"\bvot(?:e|ing)\b|\bvalid"),
    _q("How do I transfer my voter registration?", r"\btransfer", r"\bregistration\b|\bpolling units?\b|\bvoters?\b"),
    _q("How do I find my polling unit?", r"\bpolling units?\b", r"\bcheck|\blocate|\bfind\b|\blook ?up"),
    _q("Can persons with disabilities get help to vote?", r"\bdisabilit|\bpwds?\b",
       r"\bassist|\bhelp\b|\bpriority\b|\bbraille|\bmagnif"),
)
_COMPILED = tuple((tuple(re.compile(g, re.I) for g in q.groups), q) for q in QUESTIONS)


@dataclass(frozen=True)
class RankInput:
    """What the ranker reads about one page. Built by the caller from the database."""
    id: str
    text: str | None
    source_type: str | None
    source_id: str | None = None
    url: str | None = None
    series_key: str | None = None
    version_number: int | None = None
    created_at: datetime | None = None
    may_list_people: bool = False


@dataclass
class Ranked:
    id: str
    score: int
    coverage_points: int
    quality_points: int
    covers: list[dict] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    rank: int = 0

    def as_dict(self) -> dict:
        return {"document_id": self.id, "rank": self.rank, "score": self.score,
                "coverage_points": self.coverage_points, "quality_points": self.quality_points,
                "covers": self.covers, "checks": self.checks, "flags": self.flags}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# From the end of the previous sentence (or a "+"/"−" FAQ toggle) up to a "?".
_QUESTION_SENTENCE = re.compile(r"[^.?!+−]*\?")


@lru_cache(maxsize=512)
def _answered(digest: str, text: str) -> frozenset[int]:
    """Indexes of QUESTIONS that one passage of this text answers. Questions in the
    text are dropped first: an FAQ title with a collapsed answer answers nothing."""
    del digest  # cache key only
    found: set[int] = set()
    statements = _QUESTION_SENTENCE.sub(" ", COUNTDOWN.sub(" ", text))
    for chunk in extract_passages(statements, max_chars=PASSAGE_CHARS,
                                  overlap_chars=PASSAGE_OVERLAP):
        body = chunk.text
        for index, (patterns, question) in enumerate(_COMPILED):
            if index in found:
                continue
            if all(p.search(body) for p in patterns) and (
                    not question.min_states
                    or len({m.group(0).casefold().replace("-", " ") for m in _STATE.finditer(body)})
                    >= question.min_states):
                found.add(index)
    return frozenset(found)


def answered_questions(text: str | None) -> frozenset[int]:
    return _answered(_sha(text), text) if text else frozenset()


def _years(text: str) -> list[int]:
    return [int(y) for y in re.findall(r"\b(20[0-4]\d)\b", text)]


def _shingles(words: list[str]) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def _furniture(pages: Sequence[RankInput]) -> dict[str | None, set[tuple[str, ...]]]:
    """Per source, the 8-word runs found on SHARED_PAGES or more different pages.
    Versions of one page count once, so a page's own text never becomes furniture."""
    seen: dict[str | None, dict[tuple[str, ...], set[str]]] = {}
    for page in pages:
        if page.source_id is None or not page.text:
            continue
        owner = page.series_key or page.url or page.id
        for run in _shingles(page.text.casefold().split()):
            seen.setdefault(page.source_id, {}).setdefault(run, set()).add(owner)
    return {source: {run for run, owners in runs.items() if len(owners) >= SHARED_PAGES}
            for source, runs in seen.items()}


def _content(page: RankInput, furniture: dict[str | None, set[tuple[str, ...]]]) -> str:
    """The page text without the source's shared menus and footers."""
    text = page.text or ""
    shared = furniture.get(page.source_id)
    if not shared:
        return text
    words = text.split()
    folded = [w.casefold() for w in words]
    keep = [True] * len(words)
    for i in range(len(words) - SHINGLE + 1):
        if tuple(folded[i:i + SHINGLE]) in shared:
            keep[i:i + SHINGLE] = [False] * SHINGLE
    return " ".join(w for w, k in zip(words, keep) if k)


def rank_pending(pending: Sequence[RankInput], approved: Iterable[RankInput], *,
                 now: datetime | None = None) -> list[Ranked]:
    """Score and rank pending pages against the approved pages in use."""
    year = (now or datetime.now(timezone.utc)).year
    approved = list(approved)
    furniture = _furniture([*approved, *pending])
    known: set[int] = set()
    approved_text = {}
    approved_series = {}
    for page in approved:
        known |= answered_questions(_content(page, furniture))
        if page.text:
            approved_text[_sha(page.text)] = page
        if page.series_key:
            approved_series[page.series_key] = max(approved_series.get(page.series_key, 0),
                                                   page.version_number or 0)
    results = []
    for page in pending:
        duplicate = bool(page.text) and _sha(page.text) in approved_text
        text = _content(page, furniture)
        covers = []
        for index in sorted(answered_questions(text)):
            covers.append({"question": QUESTIONS[index].text, "new": index not in known and not duplicate})
        covers.sort(key=lambda c: not c["new"])
        fresh = sum(1 for c in covers if c["new"])
        coverage = min(COVERAGE_MAX, fresh * NEW_POINTS + min(KNOWN_MAX, (len(covers) - fresh) * KNOWN_POINTS))

        publisher = PUBLISHER_POINTS.get(page.source_type or "", 0)
        words = len(text.split())
        readable = TEXT_MAX if words >= 300 else TEXT_MAX // 2 if words >= 100 else 0
        years = _years(text)
        newest = max(years) if years else None
        current = CURRENT_MAX if newest is not None and newest >= year else (
            CURRENT_MAX // 2 if newest is None else 0)
        checks = [
            {"label": {"official": "Official publisher", "civil_society": "Civil society publisher",
                       "media": "News publisher"}.get(page.source_type or "", "Unknown publisher type"),
             "points": publisher, "max": PUBLISHER_MAX},
            {"label": f"{words:,} words of readable text", "points": readable, "max": TEXT_MAX},
            {"label": (f"Mentions {newest}" if newest is not None and newest >= year
                       else f"Newest year mentioned is {newest}" if newest is not None
                       else "No year mentioned"), "points": current, "max": CURRENT_MAX},
        ]
        flags = []
        if newest is not None and newest < year:
            flags.append(f"Only mentions past years (newest {newest}). Check that old dates are not "
                         "given as current.")
        if duplicate:
            flags.append("Same text as a page already in use.")
        elif page.series_key and page.series_key in approved_series:
            flags.append(f"Newer version of a page already in use (v{approved_series[page.series_key]} "
                         f"→ v{page.version_number or '?'}).")
        if COUNTDOWN.search(page.text or ""):
            flags.append("Has a live countdown. Its numbers are ignored when answering.")
        if page.may_list_people:
            flags.append("Address suggests a list of people. Check it holds no personal details.")
        if not covers:
            flags.append("Answers none of the common voter questions.")
        quality = publisher + readable + current
        results.append(Ranked(page.id, coverage + quality, coverage, quality, covers, checks, flags))

    order = {page.id: (page.created_at or datetime.min.replace(tzinfo=timezone.utc), page.id)
             for page in pending}
    results.sort(key=lambda r: (-r.score, order[r.id]))
    for position, item in enumerate(results, start=1):
        item.rank = position
    return results
