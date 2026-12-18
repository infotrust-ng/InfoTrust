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
