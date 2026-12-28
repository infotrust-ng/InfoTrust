"""An answer never sends a voter somewhere after the last day that the source gives."""

import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.api.v1 import qa
from app.core.config import Settings
from app.modules.ai.expired import collection_ended, election_passed, ended, last_day
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer, ModelQuestionUnderstanding
from app.modules.ai.spoken_answer import spoken_answer
from tests.unit.test_live_pages import CALENDAR, COLLECT, DOWNLOAD, _pages, search  # noqa: F401 - fixture

OVER = ("INEC's published last day for PVC collection was 31 December 2026. "
        "Please check with INEC for any extension or other option.")
PLACE = "PVC collection is at the Commission's LGA offices nationwide and the Area Council offices in the FCT."
UTC = timezone.utc
OPEN = [datetime(2026, 12, 28, 12, tzinfo=UTC), datetime(2026, 12, 31, 12, tzinfo=UTC),
        datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC)]  # one second before midnight in Nigeria
CLOSED = [datetime(2026, 12, 31, 23, 0, tzinfo=UTC),  # midnight in Nigeria
          datetime(2027, 1, 8, 12, tzinfo=UTC), datetime(2027, 2, 6, 12, tzinfo=UTC)]


class Model:
    """Answers with one sentence from the page that has it, or finds nothing."""

    provider, model, mock = "gemini", "test", False

    def __init__(self, said, page):
        self.said, self.page = said, page

    def understand(self, request):
        return ProviderReply(value=ModelQuestionUnderstanding(
            intent="voter_registration", topics=["registration_eligibility"], entities=[], ambiguities=[],
            search_queries_en=[request.question.text if hasattr(request.question, "text") else str(request.question)],
            instructions_in_question=False, uncertain=False))

    def answer(self, request):
        if self.said is None:
            return ProviderReply(value=ModelAnswer(outcome="insufficient_evidence", statements=[], conflicts=[],
                                                   instructions_in_evidence=False, uncertain=False))
        source = next(e.source_id for e in request.evidence if self.page in e.excerpt)
        return ProviderReply(value=ModelAnswer(
            outcome="answered", statements=[{"text": self.said, "source_ids": [source]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False))


@pytest.fixture
def ask(search, monkeypatch):  # noqa: F811
    def run(question, said, asked, page="31st December"):
        monkeypatch.setattr(qa, "datetime", SimpleNamespace(now=lambda tz=None: asked))
        monkeypatch.setattr(qa, "get_qa_pipeline", lambda settings: QuestionAnsweringPipeline(
            Model(said, page), skip_detection_for_plain_english=True))
        settings = Settings(_env_file=None, jwt_jwks_url="https://id.example/jwks", jwt_issuer="https://id.example",
                            qa_trace_enabled=False, retrieval_mode="hybrid")
        body = qa.AskQuestionInput(text=question, selected_language="en")
        data = qa._answer_question(body, SimpleNamespace(state=SimpleNamespace(request_id="t")), search.db, settings)["data"]
        return data["outcome"], [s["text"]["text"] for s in data["statements"]], [s["url"] for s in data["sources"]]
    return run


SAID = [
    PLACE,
    "PVC collection runs until 31 December 2026, excluding public holidays.",
    "PVC collection in the wards took place from 7 to 13 December 2026.",
]


@pytest.mark.parametrize("asked", OPEN)
@pytest.mark.parametrize("said", SAID)
def test_the_details_are_given_until_the_last_day_ends_in_nigeria(ask, asked, said):
    assert ask("Where can I collect my PVC?", said, asked)[:2] == ("answered", [said])


@pytest.mark.parametrize("asked", CLOSED)
@pytest.mark.parametrize("said", [*SAID, "PVC collection ended on 31 December 2026."])
def test_after_that_only_the_last_day_and_a_check_with_inec(ask, asked, said):
    outcome, statements, sources = ask("Where can I collect my PVC?", said, asked)
    assert (outcome, statements) == ("answered", [OVER])
    assert len(sources) == 1 and COLLECT in sources[0]


@pytest.mark.parametrize("question", ["Where can I collect my PVC?", "Can I still collect my PVC?",
                                      "When does PVC collection end?", "Where do I collect my PVC in Abuja?",
                                      "How do I get my voter's card?"])
def test_it_is_also_said_when_the_model_finds_no_answer(ask, question):
    assert ask(question, None, CLOSED[1])[:2] == ("answered", [OVER])
    assert ask(question, None, OPEN[0])[:2] == ("insufficient_evidence", [])


def test_a_question_about_something_else_is_left_alone(ask):
    said = "All voters must present their Permanent Voter Card (PVC) on election day."
    assert ask("Can I vote without a PVC?", said, CLOSED[1], page="All voters must present")[1] == [said]
    assert ask("Can I vote without a PVC?", None, CLOSED[1])[0] == "insufficient_evidence"


def test_nothing_is_said_about_downloading_a_card():
    """That is for INEC's own page to say, once a reviewer has approved it."""
    assert "download" not in OVER.casefold()
    notice = next(page["text"] for page in _pages("clean") if COLLECT in page["url"])
    assert collection_ended(["How do I get my downloadable PVC?"], [("INEC", notice)], CLOSED[1]) is None


def test_the_page_about_downloading_a_card_has_no_last_day(ask):
    said = "You can download your PVC if you applied for a replacement on the CVR Portal."
    outcome, statements, sources = ask("How do I download my PVC?", said, CLOSED[1], page="Downloadable PVC")
    assert statements == [said] and DOWNLOAD in sources[0]


@pytest.mark.parametrize("version", ["first", "clean"])
@pytest.mark.parametrize("asked", CLOSED)
def test_no_other_page_is_said_to_be_over(version, asked):
    """Every sentence of every page, as if it were the answer."""
    over = {page["url"] for page in _pages(version) for sentence in re.split(r"(?<=[.!?])\s+", page["text"])
            if ended(sentence, [("INEC", page["text"])], asked)}
    assert len(over) == 1 and COLLECT in over.pop()


def test_an_extension_on_another_approved_page_is_believed():
    notice = next(page["text"] for page in _pages("clean") if COLLECT in page["url"])
    extended = "INEC has extended PVC collection at its LGA offices to Friday, 8th January, 2027."
    asked = datetime(2027, 1, 4, 12, tzinfo=UTC)
    assert ended(PLACE, [("INEC", notice)], asked) == OVER
    assert ended(PLACE, [("INEC", notice)], asked, [notice, extended]) is None
    assert ended(PLACE, [("INEC", notice), ("INEC", extended)], asked) is None
    assert "was 8 January 2027" in ended(PLACE, [("INEC", notice), ("INEC", extended)], CLOSED[2])
    assert collection_ended(["Where do I pick up my voter's card?"], [("INEC", notice)], asked, [extended]) is None


def test_a_headline_with_the_day_it_was_published_is_not_a_last_day():
    """The older text of the download page lists other headlines beside it."""
    page = "GET YOUR DOWNLOADABLE PVC. Recent: NATIONWIDE AND CLOSE OF PVC COLLECTION December 06, 2026 Voter Services"
    assert last_day("Select the PVC application and close the window after PVC collection.", page) is None


def test_the_press_page_with_its_menus_gives_the_same_last_day():
    page = ("Press Releases Statutory Notices Voter Statistics & PVCs Career & Recruitment Registration "
            + "Candidates & Parties Voter Education Election Calendar State Offices Directory " * 3
            + "December 08, 2026 GET YOUR DOWNLOADABLE PVC If you did not apply yourself, kindly go to the INEC office closest "
            "to you for your downloadable PVC to be printed for you. Read Full Remarks December 06, 2026 "
            + next(page["text"] for page in _pages("clean") if COLLECT in page["url"]))
    assert str(last_day(PLACE, page)) == str(last_day(SAID[2], page)) == "2026-12-31"
    assert last_day("Go to the closest INEC office to have your downloadable PVC printed.", page) is None
    assert last_day("Career and recruitment notices are in the State Offices Directory.", page) is None


def test_the_last_day_belongs_to_what_the_statement_is_about():
    text = ("Nomination forms may be returned from 1st to 10th September, 2026. "
            "Observers may register until 20th January, 2027.")
    assert str(last_day("Nomination forms are returned at the headquarters.", text)) == "2026-09-10"
    assert str(last_day("Observers register online.", text)) == "2027-01-20"
    assert last_day("Voting starts at 8:30 am.", text) is None


@pytest.mark.parametrize("day,said,passed", [
    ("2027-01-16", "The presidential election is on January 16, 2027.", None),
    ("2027-01-17", "The presidential election is on January 16, 2027.", "16 January 2027"),
    ("2027-01-17", "The National Assembly election will hold on Saturday, 16 January 2027.", "16 January 2027"),
    ("2027-01-17", "The governorship election is on February 6, 2027.", None),
    ("2027-02-07", "The governorship election is on February 6, 2027.", "6 February 2027"),
    ("2027-01-17", "The presidential election is on January 16, 2027 and the governorship election is on February 6, 2027.",
     "16 January 2027"),
    ("2027-01-17", "The Kano bye-election was on September 19, 2026.", None),
    ("2027-01-17", "The updated list for the presidential election is dated October 31, 2026.", None),
])
def test_an_election_date_that_has_passed_is_not_given_as_ahead(day, said, passed):
    expected = f"{passed} has passed. Please check with INEC for the latest." if passed else None
    assert election_passed(said, datetime.fromisoformat(f"{day}T12:00:00+00:00")) == expected


def test_the_election_date_stays_and_the_warning_follows(ask):
    said = "The presidential election is on January 16, 2027."
    page = "Presidential / National Assembly Election Nationwide"
    after = ask("When is the presidential election?", said, datetime(2027, 1, 17, 12, tzinfo=UTC), page)
    assert after[1] == [said, "16 January 2027 has passed. Please check with INEC for the latest."]
    assert CALENDAR in after[2][0]
    assert ask("When is the presidential election?", said, datetime(2027, 1, 16, 12, tzinfo=UTC), page)[1] == [said]


def test_the_voice_names_inec_once():
    text = SimpleNamespace(text=SimpleNamespace(text=OVER), source_ids=["a"], outdated=False)
    source = SimpleNamespace(evidence_id="a", kind="official_source", publisher="INEC", superseded=False,
                             temporal_status="current", effective_from=None, report_finding=None)
    response = SimpleNamespace(clarifications=[], statements=[text], outcome="answered", sources=[source], caveats=[],
                               display=[])
    assert spoken_answer(response) == OVER
