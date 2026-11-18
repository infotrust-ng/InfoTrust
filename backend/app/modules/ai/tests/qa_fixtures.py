"""Synthetic question-answering fixtures shared by the QA test modules.

Not a test module (no ``test_`` prefix): data builders only, no pipelines.
"""

from datetime import UTC, datetime
from uuid import UUID

from app.modules.ai.qa_schemas import QAEvidence, QuestionInput

ASKED = datetime(2027, 2, 10, 9, 0, tzinfo=UTC)
PUBLISHED = datetime(2027, 1, 5, tzinfo=UTC)
QID = UUID(int=1)
INEC, REPORT, REPORT2, BLOG = UUID(int=10), UUID(int=11), UUID(int=12), UUID(int=13)
CLAIM = UUID(int=50)

Q_TIME = "What time do polling units in Kano open on 20 February 2027?"
EXCERPT = "Polling units in Kano open at 8:30 and close at 14:30 on 20 February 2027."
STATEMENT = "Polling units in Kano open at 8:30 on 20 February 2027."


def ent(kind, words, source):
    start = source.index(words)
    return {"kind": kind, "text": words, "start": start, "end": start + len(words)}


def understanding(**changes):
    value = {
        "intent": "polling_procedure",
        "topics": ["polling_procedure"],
        "entities": [ent("location", "Kano", Q_TIME), ent("date", "20 February 2027", Q_TIME)],
        "ambiguities": [],
        "search_queries_en": ["Kano polling unit opening time 20 February 2027"],
        "instructions_in_question": False,
        "uncertain": False,
    }
    value.update(changes)
    return value


def model_answer(**changes):
    value = {
        "outcome": "answered",
        "statements": [{"text": STATEMENT, "source_ids": ["S1"]}],
        "conflicts": [],
        "instructions_in_evidence": False,
        "uncertain": False,
    }
    value.update(changes)
    return value


def official(eid=INEC, excerpt=EXCERPT, **changes):
    value = {
        "evidence_id": eid,
        "kind": "official_source",
        "review_status": "approved_source",
        "publisher": "INEC",
        "url": f"https://example.invalid/{eid.int}",
        "excerpt": excerpt,
        "language": "en",
        "published_at": PUBLISHED,
        "retrieved_at": PUBLISHED,
    }
    value.update(changes)
    return QAEvidence(**value)


def report(eid=REPORT, label="CONTRADICTED", excerpt=None, **changes):
    value = {
        "evidence_id": eid,
        "kind": "published_report",
        "review_status": "published",
        "publisher": "Verification desk",
        "url": f"https://example.invalid/r/{eid.int}",
        "excerpt": excerpt or "The notice saying results in Ward 4 were cancelled is fabricated.",
        "language": "en",
        "published_at": PUBLISHED,
        "retrieved_at": PUBLISHED,
        "report_label": label,
        "claim_id": CLAIM,
    }
    value.update(changes)
    return QAEvidence(**value)


def unreviewed(eid=BLOG):
    return QAEvidence(
        evidence_id=eid,
        kind="unreviewed_assessment",
        review_status="unreviewed",
        publisher="Verification desk (not reviewed)",
        url="https://example.invalid/pending",
        excerpt="Model draft: results in Ward 4 were cancelled.",
        retrieved_at=PUBLISHED,
        claim_id=CLAIM,
    )


def question(text=Q_TIME, **changes):
    value = {"question_id": QID, "text": text, "selected_language": "en", "asked_at": ASKED}
    value.update(changes)
    return QuestionInput(**value)
