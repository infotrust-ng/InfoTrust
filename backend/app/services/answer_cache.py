"""Reuse a checked answer when the same question is asked again soon.

Many voters ask the same few questions, and the AI services allow only so many calls a
minute. An answer is reused only while the approved evidence is unchanged: approving,
withdrawing, restoring or correcting a page, disabling a source or publishing a report
changes the key at once. So does midnight in Nigeria, because some answers count days.

Kept in memory per process and never shared or stored. The key is a hash, not the text.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AuditEvent, Document, DocumentSupersession, ReportVersion, Source
from app.modules.ai.qa_prompts import ANSWER_VERSION
from app.modules.ai.qa_schemas import QAResponse
from app.services.temporal_query import LAGOS
from app.services.text_terms import STOPWORDS

REUSABLE = frozenset({"answered", "partially_answered"})
BACKUP_SECONDS = 300  # an answer from the backup model makes way for the main one sooner


def evidence_version(db: Session) -> list:
    """Changes whenever an answer could change. Counts and times only."""
    documents = db.execute(
        select(func.count(Document.id), func.max(Document.reviewed_at))
        .join(Source, Document.source_id == Source.id)
        .where(Document.is_public.is_(True), Source.is_enabled.is_(True))).one()
    edges = db.execute(select(
        func.count(DocumentSupersession.id), func.max(DocumentSupersession.approved_at),
        func.max(DocumentSupersession.dismissed_at), func.max(DocumentSupersession.withdrawn_at))).one()
    reports = db.execute(select(func.count(ReportVersion.id), func.max(ReportVersion.published_at))).one()
    use = db.scalar(select(func.max(AuditEvent.created_at)).where(
        AuditEvent.event_type.in_(("document.withdrawn", "document.restored"))))
    return [str(value) for value in (*documents, *edges, *reports, use)]


def answer_key(db: Session, settings: Settings, text: str, language: str | None, now: datetime) -> str:
    question = re.sub(r"\s+", " ", text.casefold()).strip(" \t?.!\"'“”")
    parts = [question, language, now.astimezone(LAGOS).date().isoformat(), settings.gemini_model, settings.groq_model,
             settings.retrieval_mode, ANSWER_VERSION, evidence_version(db)]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


# Everything somebody may say when they only want to know when a national election is.
_ONLY_ASKS_WHEN = frozenset(
    "when what which date day dates exact exactly election elections presidential president governorship governor "
    "governors gubernatorial general nigeria nigerian nigerians hold holds held holding take taking place conduct "
    "conducted conducting scheduled schedule set fixed happen happening coming upcoming next going inec tell know "
    "want like find out will would shall does please polls poll vote voting".split())


# "When was the election fixed?" asks about the day somebody fixed it.
_CHANGES_THE_QUESTION = re.compile(
    r"\b(?:not|if|before|after|did|was|were|had|has|have|been|or|other|another|again|then)\b|n['’]t\b")


def same_question_key(db: Session, settings: Settings, plan, analysis, evidence: list, now: datetime) -> str | None:
    """A key shared by every wording of one question: when is this national election?

    "When is the presidential election?" and "What date did INEC fix for the presidential
    election?" have one answer. The search and the evidence checks still run for each of
    them, and the sources they chose are part of the key. Only the sentence that was already
    written from those sources and checked is not written again. Any other word in the
    question ("in Kano", "postponed", "tomorrow", "did") means there is no shared key.
    """
    wanted = analysis.fact_requests
    if (len(wanted) != 1 or wanted[0].predicate != "election.date" or wanted[0].subject or wanted[0].supplied
            or analysis.clock.mode != "current" or analysis.requires_history or analysis.premise_bearing
            or analysis.states or analysis.parties or analysis.person_names or len(analysis.election_types) != 1
            or plan.result_awaited or plan.without_ai or plan.codes or not evidence):
        return None
    english = [query.text for query in plan.retrieval.queries if query.language == "en"]
    for text in english:
        words = re.findall(r"[^\W_]+", text.casefold())
        if any(word not in _ONLY_ASKS_WHEN and word not in STOPWORDS and word not in map(str, analysis.target_years)
               for word in words) or _CHANGES_THE_QUESTION.search(text.casefold()):
            return None
    parts = ["when", analysis.election_types, analysis.target_years, plan.language, plan.language_source,
             plan.high_impact, plan.as_national_assembly, sorted(str(item.evidence_id) for item in evidence),
             now.astimezone(LAGOS).date().isoformat(), settings.gemini_model, settings.groq_model, ANSWER_VERSION,
             evidence_version(db)]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


class Flight:
    """One question being answered now. ``response`` is set once it has an outcome."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.response: QAResponse | None = None


class AnswerCache:
    def __init__(self, seconds: int, size: int, clock: Callable[[], float] = time.monotonic):
        self.seconds, self.size, self._clock = seconds, size, clock
        self._answers: OrderedDict[str, tuple[float, QAResponse]] = OrderedDict()
        self._flights: dict[str, Flight] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> QAResponse | None:
        with self._lock:
            entry = self._answers.get(key)
            if entry is None:
                return None
            if entry[0] <= self._clock():
                del self._answers[key]
                return None
            self._answers.move_to_end(key)
            return entry[1]

    def put(self, key: str, response: QAResponse) -> None:
        found = response.diagnostics
        # Only answers a model wrote and every check passed; never test data, a fallback
        # used in an outage, a question back, or "we could not find this".
        if response.outcome not in REUSABLE or found.mock or found.answer_prompt_version is None:
            return
        # The English answer stood in for a translation that failed. The next person should
        # get another try, not the same English answer for half an hour.
        if any(caveat.key == "translation_unavailable" for caveat in response.caveats):
            return
        backup = any(version.startswith("groq/") for version in found.model_versions)
        seconds = min(self.seconds, BACKUP_SECONDS) if backup else self.seconds
        with self._lock:
            self._answers[key] = (self._clock() + seconds, response)
            self._answers.move_to_end(key)
            while len(self._answers) > self.size:
                self._answers.popitem(last=False)

    @contextmanager
    def first(self, key: str, wait: float = 30.0) -> Iterator[tuple[bool, Flight]]:
        """``(True, flight)`` for the first caller. Others wait and get the same flight.

        Whatever the first caller got is shared with those who waited, a failure too:
        otherwise one failure would send them all to the AI services at once.
        """
        with self._lock:
            flight = self._flights.get(key)
            leading = flight is None
            if leading:
                flight = self._flights[key] = Flight()
        if not leading:
            flight.done.wait(wait)
            yield False, flight
            return
        try:
            yield True, flight
        finally:
            with self._lock:
                self._flights.pop(key, None)
            flight.done.set()


_caches: dict[int, tuple[weakref.ref, AnswerCache]] = {}
_caches_lock = threading.Lock()


def answer_cache(settings: Settings) -> AnswerCache | None:
    if settings.qa_answer_reuse_seconds <= 0:
        return None
    key = id(settings)
    with _caches_lock:
        entry = _caches.get(key)
        if entry is not None and entry[0]() is settings:
            return entry[1]
        cache = AnswerCache(settings.qa_answer_reuse_seconds, settings.qa_answer_reuse_size)
        _caches[key] = (weakref.ref(settings, lambda _ref, k=key: _caches.pop(k, None)), cache)
        return cache
