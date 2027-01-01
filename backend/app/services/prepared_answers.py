"""Uses an approved text for one of the five prepared questions, or does nothing.

The question is still answered as always: the search, the evidence checks and the sources on
the screen are those of the normal answer. Only then may an approved text take the place of its
wording. Any doubt (another wording of the question, a changed page, another source, a missing
number, a date that has passed) leaves the normal answer as it is.
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy.orm import Session

from app.modules.ai import prepared_texts as texts
from app.modules.ai.qa_schemas import QAResponse
from app.modules.ai.question_match import match_question
from app.modules.ai.spoken_language import words_of
from app.services.saved_answers import unchanged_pages
from app.services.temporal_query import LAGOS

_NUMBER = re.compile(r"\d+(?::\d+)?")


def _asked(question: str, language: str) -> str | None:
    """Exactly one of the listed wordings. Capitals, spaces, tone marks and punctuation do not count."""
    if language == "en":
        words = words_of(question)
        return next((name for name, prepared in texts.PREPARED.items()
                     if any(words == words_of(wording) for wording in prepared.ask["en"])), None)
    match = match_question(question, language)
    return match.name if match and match.exact else None


def prepared_answer(db: Session, response: QAResponse, question: str, now: datetime) -> str | None:
    """The approved words for this answer in the language it was asked in, or None."""
    language = response.original_language
    name = _asked(question, language) if texts.APPROVED else None
    if name is None or response.outcome != "answered" or not texts.approved(name, language):
        return None
    prepared = texts.PREPARED[name]
    if now.astimezone(LAGOS).date() > prepared.last_day:
        return None
    # A second source, or a caveat about dates, may say something that the text does not.
    if not response.sources or any(source.url not in prepared.pages or source.superseded or source.temporal_status != "record"
                                   for source in response.sources):
        return None
    if any(caveat.key in ("outdated_evidence", "uncertain_answer", "related_under_review") for caveat in response.caveats):
        return None
    said = set(_NUMBER.findall(" ".join(statement.text.text for statement in response.statements)))
    if not set(_NUMBER.findall(prepared.say["en"])) <= said:
        return None
    # Approved, public and in use: as in the search, a newer approved copy replaces the older one.
    return prepared.say[language] if set(prepared.pages) <= set(unchanged_pages(db, now)) else None
