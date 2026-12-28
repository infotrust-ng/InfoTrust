"""Voters' questions against the real INEC pages, as first crawled and as crawled again.

Runs search and the evidence checks without a model, so every change is measured on
what voters can actually ask.
"""

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import qa
from app.core.config import Settings
from app.db.base import Base
from app.db.models import (
    Assessment, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report, ReportVersion, Source,
    Submission, User,
)
from app.modules.ai.countdown import already_over
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer, ModelQuestionUnderstanding, RetrievalQuery, RetrievalRequest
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

        run.db = db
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


# --- who won an election that is still ahead ----------------------------------

DATE = "The presidential election is on January 16, 2027."
AHEAD = "It has not taken place yet, so there is no winner."
TODAY = "That is today. Our sources do not have a result yet."


class DateModel:
    """Reads every question as one about results and answers only with the date."""

    provider, model, mock = "gemini", "test", False

    def understand(self, request):
        return ProviderReply(value=ModelQuestionUnderstanding(
            intent="results", topics=["results"], entities=[], ambiguities=[{"kind": "location", "span": None}],
            search_queries_en=["presidential election winner"], instructions_in_question=False, uncertain=False))

    def answer(self, request):
        assert request.question == "When is the presidential election?"
        return ProviderReply(value=ModelAnswer(
            outcome="answered", statements=[{"text": DATE, "source_ids": ["S1"]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False))


@pytest.mark.parametrize("question,asked,said", [
    ("Who won the 2027 presidential election?", ASKED, [DATE, AHEAD]),
    ("Who won the presidential election?", ASKED, [DATE, AHEAD]),
    ("Who is the winner of the 2027 presidential election?", ASKED, [DATE, AHEAD]),
    # 23:30 UTC on 15 January is already election day in Nigeria.
    ("Who won the 2027 presidential election?", datetime(2027, 1, 15, 23, 30, tzinfo=timezone.utc), [DATE, TODAY]),
    ("Who won the 2027 presidential election?", datetime(2027, 1, 17, 12, tzinfo=timezone.utc), []),
    ("Who won the 2023 presidential election?", ASKED, []),
])
def test_who_won_says_when_the_election_is_still_ahead(search, monkeypatch, question, asked, said):
    monkeypatch.setattr(qa, "datetime", SimpleNamespace(now=lambda tz=None: asked))
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda settings: QuestionAnsweringPipeline(
        DateModel(), skip_detection_for_plain_english=True))
    settings = Settings(_env_file=None, jwt_jwks_url="https://id.example/jwks", jwt_issuer="https://id.example",
                        qa_trace_enabled=False, retrieval_mode="hybrid")
    body = qa.AskQuestionInput(text=question, selected_language="en")
    data = qa._answer_question(body, SimpleNamespace(state=SimpleNamespace(request_id="t")), search.db, settings)["data"]
    assert [s["text"]["text"] for s in data["statements"]] == said
    assert data["outcome"] == ("answered" if said else "insufficient_evidence")
    assert all("elections/calendar" in source["url"] for source in data["sources"]) and bool(data["sources"]) is bool(said)


# --- a period that has ended --------------------------------------------------------------------

ENDED = ("The last date that our source gives for this, 31 December 2026, has passed. "
         "Please ask INEC what applies now.")


class CollectionModel(DateModel):
    said = "PVC collection is at the Commission's LGA offices nationwide."

    def understand(self, request):
        return ProviderReply(value=ModelQuestionUnderstanding(
            intent="voter_registration", topics=["registration_eligibility"], entities=[], ambiguities=[],
            search_queries_en=["where to collect a PVC"], instructions_in_question=False, uncertain=False))

    def answer(self, request):
        source = next(e.source_id for e in request.evidence if "31st December" in e.excerpt or "31 December" in e.excerpt)
        return ProviderReply(value=ModelAnswer(
            outcome="answered", statements=[{"text": self.said, "source_ids": [source]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False))


@pytest.mark.parametrize("asked,said,warned", [
    (datetime(2026, 12, 31, 12, tzinfo=timezone.utc), None, False),
    (datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc), None, True),  # already 1 January in Nigeria
    (datetime(2027, 1, 8, 12, tzinfo=timezone.utc), None, True),
    (datetime(2027, 1, 8, 12, tzinfo=timezone.utc), "PVC collection runs until 31 December 2026, excluding public holidays.", True),
    (datetime(2027, 1, 8, 12, tzinfo=timezone.utc), "PVC collection ended on 31 December 2026, excluding public holidays.", False),
])
def test_nobody_is_sent_to_collect_a_card_after_the_last_day(search, monkeypatch, asked, said, warned):
    model = CollectionModel()
    model.said = said or model.said
    monkeypatch.setattr(qa, "datetime", SimpleNamespace(now=lambda tz=None: asked))
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda settings: QuestionAnsweringPipeline(
        model, skip_detection_for_plain_english=True))
    settings = Settings(_env_file=None, jwt_jwks_url="https://id.example/jwks", jwt_issuer="https://id.example",
                        qa_trace_enabled=False, retrieval_mode="hybrid")
    body = qa.AskQuestionInput(text="Where do I collect my PVC in Abuja?", selected_language="en")
    data = qa._answer_question(body, SimpleNamespace(state=SimpleNamespace(request_id="t")), search.db, settings)["data"]
    assert [s["text"]["text"] for s in data["statements"]] == [model.said, *([ENDED] if warned else [])]


def test_only_that_notice_is_over_in_january(search):
    """The calendar, the voting steps and the rest say nothing that stops being true before the elections."""
    over = [doc.canonical_url for doc in search.db.query(Document)
            if already_over(["No date here."], [doc.text_content], datetime(2027, 1, 8, 12, tzinfo=timezone.utc))]
    assert len(over) == 1 and COLLECT in over[0]


@pytest.mark.parametrize("day,said,warned", [
    ("2027-01-16", "The presidential election is on January 16, 2027.", False),
    ("2027-01-17", "The presidential election is on January 16, 2027.", True),
    ("2027-01-17", "The presidential election is on January 16, 2027. The governorship election is on February 6, 2027.", False),
    ("2027-02-10", "Voting starts at 8:30 AM and ends at 2:30 PM.", False),  # the calendar's dates are not a period
    ("2027-01-08", "The Kano bye-election was on September 19, 2026.", False),
])
def test_a_date_that_has_passed_is_said_to_have_passed(day, said, warned):
    calendar = next(page["text"] for page in _pages("clean") if CALENDAR in page["url"])
    over = already_over([said], [calendar], datetime.fromisoformat(f"{day}T12:00:00+00:00"))
    assert bool(over) is warned and (not warned or "16 January 2027, has passed" in over)
