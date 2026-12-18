"""Voters' questions against the real INEC pages, as first crawled and as crawled again.

Runs search and the evidence checks without a model, so every change is measured on
what voters can actually ask.
"""

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import (
    Assessment, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report, ReportVersion, Source,
    Submission, User,
)
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import _detected_english, retrieve_qa_evidence
from app.services.query_analysis import analyze_question

DATA = Path(__file__).parents[1] / "evals/official/data"


def _pages(version):
    """The pages as first approved, or with the cleaner text crawled the next day."""
    pages = json.loads((DATA / "inec_pages_20261218.json").read_text())["pages"]
    if version == "clean":
        newer = {p["url"]: p for p in json.loads((DATA / "inec_pages_20261219.json").read_text())["pages"]}
        pages = [newer.get(page["url"], page) for page in pages]
    return pages


ASKED = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
VOTE, CALENDAR, COLLECT, DOWNLOAD, CONTACT, HOME, UPDATE = (
    "voters/education", "elections/calendar", "press/devolution", "press/get-your", "/contact", "inecnigeria.org/",
    "2027-general-elections-update")

ANSWERABLE = [
    ("How do I vote?", VOTE), ("What are the steps to vote at a polling unit?", VOTE),
    ("What time do polling units open?", VOTE, CALENDAR), ("When does voting close?", VOTE, CALENDAR),
    ("What happens if I am still on the queue at 2:30 PM?", VOTE), ("Can I vote without a PVC?", VOTE, CALENDAR),
    ("What is BVAS used for?", VOTE, CALENDAR), ("What if my fingerprint does not work?", VOTE),
    ("Who gives me the ballot paper?", VOTE), ("How far must I stay from the polling unit after voting?", VOTE),
    ("When is the presidential election?", CALENDAR), ("When is the governorship election?", CALENDAR),
    ("What date is the National Assembly election?", CALENDAR), ("When is the House of Assembly election?", CALENDAR),
    ("When was the bye-election in Kano?", CALENDAR), ("How many days until the presidential election?", CALENDAR),
    ("Where can I collect my PVC?", COLLECT), ("When does PVC collection end?", COLLECT),
    ("Is PVC collection open on public holidays?", COLLECT), ("Where do I collect my PVC in Abuja?", COLLECT),
    ("Where do I collect my PVC in Kano?", COLLECT), ("How do I download my PVC?", DOWNLOAD),
    ("How can I verify a downloaded PVC?", DOWNLOAD), ("I applied to replace my PVC, how do I get it?", DOWNLOAD),
    ("What is the INEC phone number?", CONTACT), ("What is INEC's email address?", CONTACT),
    ("Where is the INEC headquarters?", CONTACT), ("What are INEC's opening hours?", CONTACT),
    ("How many political parties are registered?", HOME), ("How many polling units are there in Nigeria?", HOME),
    ("Where can I view election results online?", HOME),
    ("Has INEC published the list of presidential candidates?", UPDATE),
    ("When was the final list of governorship candidates published?", UPDATE),
]
# No approved page answers these, so nothing may reach the model.
UNANSWERABLE = [
    "Who won the 2023 presidential election?", "Who is the APC presidential candidate?",
    "How many votes did the PDP get in Lagos?", "What is the penalty for vote buying?",
    "How much is the INEC chairman paid?", "When is the 2031 presidential election?", "Who is the INEC chairman?",
    "What is the weather in Abuja today?", "When does voter registration end?",
    "When is the governorship election in Lagos?", "When is the local government election in Kano?",
    # INEC's calendar says "National Assembly" and never names either house.
    "When is the senatorial election?", "When was the bye-election in Lagos?", "When is the bye-election in Kano?", "Who won the bye-election in Kano?",
    "What is the phone number of the Lagos INEC office?",
]


@pytest.fixture(scope="module", params=["first", "clean"])
def search(request):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (
        User, Source, Submission, Document, DocumentSupersession, Claim, ClaimCluster, EvidenceItem, Assessment,
        Report, ReportVersion)])
    before = ASKED - timedelta(hours=1)
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        reviewer = User(external_subject="r", role="reviewer")
        source = Source(name="INEC", base_url="https://www.inecnigeria.org", source_type="official",
                        publisher="Independent National Electoral Commission", crawl_method="http",
                        is_enabled=True, approved_at=before)
        db.add_all([reviewer, source])
        db.flush()
        for number, page in enumerate(_pages(request.param)):
            db.add(Document(
                source_id=source.id, title=page["title"], text_content=page["text"], canonical_url=page["url"],
                content_hash=str(number) * 64, normalisation_version="test", retrieved_at=before, created_at=before,
                reviewed_by=reviewer.id, reviewed_at=before, is_public=True, jurisdiction="nigeria",
                election_type="general", series_key=f"page-{number}", version_number=1, effective_from=before))
        db.commit()

        def run(question):
            analysis = analyze_question(question, original_text=question, asked_at=ASKED)
            query = RetrievalRequest(
                question_id=uuid.uuid4(), entities=[], topics=[], as_of=ASKED,
                queries=[RetrievalQuery(text=question, language="en", origin="original_question")])
            found = retrieve_qa_evidence(db, query, analysis=analysis, hybrid=True)
            return found, select_evidence(found, analysis)

        yield run
    engine.dispose()


@pytest.mark.parametrize("question,pages", [(q, pages) for q, *pages in ANSWERABLE])
def test_the_right_page_reaches_the_model(search, question, pages):
    found, selection = search(question)
    chosen = [item.url for item in selection.selected] if selection.sufficient else []
    reasons = {item.url: d.reasons for item, d in zip(found, selection.decisions)}
    assert any(url.endswith(page) if page == HOME else page in url for url in chosen for page in pages), (chosen, reasons)


@pytest.mark.parametrize("question", UNANSWERABLE)
def test_nothing_is_sent_when_no_page_answers(search, question):
    _, selection = search(question)
    assert not selection.sufficient, [item.url for item in selection.selected]


def test_a_countdown_clock_never_reaches_the_model(search):
    found, _ = search("How many days until the presidential election?")
    assert found and not any("11 Months" in item.excerpt for item in found)


@pytest.mark.parametrize("version", ["first", "clean"])
def test_every_page_is_recognised_as_english(version):
    """Otherwise the check for an added or dropped "not" is skipped."""
    pages = _pages(version)
    assert len(pages) == 7 and [p["url"] for p in pages if _detected_english(p["text"]) != "en"] == []
