"""An answer never sends a voter somewhere after the last day that the source gives."""

import re
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.api.v1 import qa
from app.core.config import Settings
from app.db.models import Document
from app.modules.ai.expired import collection_ended, election_passed, ended, last_day, latest, unsourced_download_day, with_extension
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer, ModelConflict, ModelQuestionUnderstanding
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
        if self.said == "conflict":
            return ProviderReply(value=ModelAnswer(
                outcome="conflicting_evidence", statements=[], instructions_in_evidence=False, uncertain=False,
                conflicts=[ModelConflict(source_ids=[
                    e.source_id for e in request.evidence if "COLLECTION OF PERM" in e.excerpt or "CLOSE OF PVC" in e.excerpt])]))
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


# --- INEC's extension of 1 January 2027 ----------------------------------------

# The whole text that InfoTrust reads from the page. It names no office, and no day for downloading.
EXTENSION = ("EXTENSION OF THE PERIOD FOR THE COLLECTION OF PERMANENT VOTERS' CARD (PVC) THE DATE HAS BEEN EXTENDED FROM THURSDAY, "
             "THE 31ST OF DECEMBER 2026 TO THURSDAY, THE 7TH OF JANUARY 2027 Return to Home")
EXTENDED = "press/extension-of-the-period-for-the-collection-of-permanent-voters-card-pvc"
LONGER = "INEC has extended PVC collection to 7 January 2027."
OVER_NOW = OVER.replace("31 December 2026", "7 January 2027")
STILL_OPEN = [datetime(2027, 1, 1, 15, tzinfo=UTC), datetime(2027, 1, 4, 12, tzinfo=UTC),
              datetime(2027, 1, 7, 22, 59, 59, tzinfo=UTC)]  # one second before midnight in Nigeria
NOW_CLOSED = [datetime(2027, 1, 7, 23, 0, tzinfo=UTC), datetime(2027, 1, 8, 12, tzinfo=UTC),
              datetime(2027, 1, 20, 12, tzinfo=UTC)]
NOTICE = next(page["text"] for page in _pages("clean") if COLLECT in page["url"])
WHERE = ["Where can I collect my PVC?", "Can I still collect my PVC?", "When does PVC collection end?",
         "Where do I collect my PVC in Kano?", "How do I get my voter's card?", "What is the deadline for PVC collection?"]
OLD_DAY = re.compile(r"(?:31(?:st)?(?: of)? Dec|Dec\w* 31)", re.IGNORECASE)


@pytest.fixture
def extended(search):  # noqa: F811
    """The new notice is approved too. The old one stays approved: only it names the offices."""
    at = datetime(2027, 1, 1, 14, tzinfo=UTC)
    first = search.db.query(Document).first()
    page = Document(
        id=uuid.uuid4(), source_id=first.source_id, title="EXTENSION OF THE PERIOD FOR THE COLLECTION OF PERMANENT VOTERS' CARD (PVC)",
        text_content=EXTENSION, canonical_url=f"https://www.inecnigeria.org/{EXTENDED}", content_hash="e" * 64,
        normalisation_version="test", retrieved_at=at - timedelta(hours=1), created_at=at - timedelta(hours=1),
        reviewed_by=first.reviewed_by, reviewed_at=at, is_public=True, jurisdiction="nigeria", election_type="general",
        series_key="extension", version_number=1)
    search.db.add(page)
    search.db.commit()
    yield page
    search.db.delete(page)
    search.db.commit()


@pytest.mark.parametrize("asked", STILL_OPEN)
@pytest.mark.parametrize("said,shown", [
    (PLACE, [PLACE, LONGER]),
    ("PVC collection runs until 31 December 2026, excluding public holidays.",
     ["PVC collection runs until 7 January 2027, excluding public holidays."]),
    ("Collect your PVC at the LGA offices from Monday, 14th to Thursday, 31st December, 2026, excluding public holidays.",
     ["Collect your PVC at the LGA offices until 7 January 2027, excluding public holidays."]),
    ("PVC collection ended on 31 December 2026.", [LONGER]), ("PVC collection has ended.", [LONGER]),
    ("The deadline for PVC collection was December 31, 2026.", [LONGER]),
])
def test_until_the_new_last_day_the_details_are_given_with_that_day(ask, extended, asked, said, shown):
    outcome, statements, sources = ask("Where can I collect my PVC?", said, asked)
    assert (outcome, statements) == ("answered", shown)
    assert any(EXTENDED in url for url in sources)
    assert shown == [LONGER] or any(COLLECT in url for url in sources)


@pytest.mark.parametrize("question", WHERE)
def test_the_old_last_day_never_wins_whatever_is_asked(ask, extended, question):
    for said in [*SAID, "PVC collection ended on 31 December 2026."]:
        outcome, statements, sources = ask(question, said, STILL_OPEN[1])
        assert outcome == "answered" and not OLD_DAY.search(" ".join(statements))
        assert "7 January 2027" in " ".join(statements) and any(EXTENDED in url for url in sources)
        assert ask(question, said, NOW_CLOSED[0])[1] == [OVER_NOW]


@pytest.mark.parametrize("asked", NOW_CLOSED)
@pytest.mark.parametrize("said", [*SAID, "PVC collection ended on 31 December 2026.", "conflict", None])
def test_after_the_new_last_day_it_says_that_this_day_has_passed(ask, extended, asked, said):
    outcome, statements, sources = ask("Where can I collect my PVC?", said, asked)
    assert (outcome, statements) == ("answered", [OVER_NOW])
    assert len(sources) == 1 and EXTENDED in sources[0]


def test_the_model_may_give_the_new_day_itself(ask, extended):
    said = "INEC extended the period for the collection of PVCs to 7 January 2027."
    assert ask("When does PVC collection end?", said, STILL_OPEN[0], page="7TH OF JANUARY")[1] == [said]
    assert ask("When does PVC collection end?", said, NOW_CLOSED[0], page="7TH OF JANUARY")[1] == [OVER_NOW]


def test_an_extension_is_not_taken_for_a_contradiction(ask, extended):
    outcome, statements, sources = ask("Where can I collect my PVC?", "conflict", STILL_OPEN[1])
    assert outcome == "answered" and len(sources) == 2
    assert statements == ["PVC collection will return to the Commission's LGA offices nationwide and the Area Council offices in the "
                          "Federal Capital Territory (FCT) until 7 January 2027, excluding public holidays.", LONGER]


def test_before_the_extension_is_approved_the_old_day_is_all_there_is(ask):
    """Why this may not go live before a reviewer has approved INEC's extension."""
    assert ask("Where can I collect my PVC?", PLACE, STILL_OPEN[1])[1] == [OVER]


def test_downloading_is_left_alone(ask, extended):
    """Its last day is another one. No approved page gives it."""
    said = "You can download your PVC if you applied for a replacement on the CVR Portal."
    for asked in (STILL_OPEN[1], NOW_CLOSED[1]):
        assert ask("How do I download my PVC?", said, asked, page="Downloadable PVC")[1] == [said]


# --- the last day for downloading: nothing is said until INEC's own page with it is approved ---

NO_DAY = ["You can download your PVC until 15 January 2027.", "Downloading a PVC ends on 7 January 2027.",
          "The last day to download your PVC is 7 January.", "You can download your PVC until January 7, 2027.",
          "Downloadable PVCs close on 31 December 2026.", "PVC collection and download end on 7 January 2027."]


@pytest.mark.parametrize("said", NO_DAY)
def test_no_last_day_for_downloading_without_a_page_that_gives_it(ask, extended, said):
    for question, page in (("When does downloading the PVC end?", "Downloadable PVC"), ("How do I download my PVC?", "Downloadable PVC"),
                           ("When does PVC collection and download end?", "7TH OF JANUARY")):
        outcome, statements, _ = ask(question, said, STILL_OPEN[0], page=page)
        assert outcome in ("insufficient_evidence", "unavailable") and statements == [], (question, page, statements)


def test_the_newspapers_day_for_downloading_is_on_no_page_that_was_read():
    texts = [page["text"] for name in ("first", "clean") for page in _pages(name)] + [EXTENSION]
    assert all(unsourced_download_day(said, texts) for said in NO_DAY)


def test_once_inec_publishes_the_day_for_downloading_it_may_be_given():
    page = "The portal for the downloadable PVC closes on Friday, 15th January, 2027. Collection ends on 7th January, 2027."  # made up
    assert not unsourced_download_day("You can download your PVC until 15 January 2027.", [page])
    assert unsourced_download_day("You can download your PVC until 7 January 2027.", [page])


@pytest.mark.parametrize("said", [
    "You can collect your PVC until 7 January 2027.", "You can download your PVC on the portal or collect it until 7 January 2027.",
    "Collection ends on 7 January 2027. Some people can download their PVC.", "You can download your PVC on the CVR Portal.",
    "Download the observers' guide before 10 January 2027.", "PVC collection ends on 7 January 2027, and only some cards can be downloaded."])
def test_other_days_are_not_taken_for_a_download_day(said):
    assert not unsourced_download_day(said, [EXTENSION])


DAYS = ["31 December 2026", "31st December, 2026", "December 31, 2026", "Thursday, 31 December 2026", "Thursday, the 31st of December 2026",
        "31 Dec 2026", "31 December", "December 31st"]


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("sentence", [
    "PVC collection runs until {}.", "PVC collection closes on {}.", "You can collect your PVC from 14 December to {}.",
    "You can collect your PVC from December 14 to {} at the LGA offices.", "PVC collection runs 14 \u2013 {}.",
    "You can collect your PVC between 14 and {}.", "The last day for PVC collection is {}.", "The last day for PVC collection was {}.",
    "PVC collection ended on {}.", "PVC collection closed on {} and you can no longer collect your card.",
    "Collect your PVC by {}, excluding public holidays."])
def test_every_way_to_write_the_old_day_is_replaced(sentence, day):
    asked = STILL_OPEN[1]
    for cited, others in (([("INEC", NOTICE)], [("INEC", EXTENSION)]), ([("INEC", EXTENSION)], [("INEC", NOTICE)]),
                          ([("INEC", NOTICE), ("INEC", EXTENSION)], [])):
        said = sentence.format(day)
        text = with_extension(said, latest(said, cited, others), asked)
        assert text and not OLD_DAY.search(text) and "7 January 2027" in text
        assert not re.search(r"(?:14|between|and) ?[\u2013-]? ?7 January|January 2027,? 20", text)
        assert ended(said, cited, NOW_CLOSED[0], others) == OVER_NOW


@pytest.mark.parametrize("said", [
    "INEC will not extend PVC collection beyond 31 December 2026.", "There is no extension of PVC collection after 31 December 2026.",
    "PVC collection does not continue past December 31, 2026.", "After 31 December 2026 you cannot collect your PVC at the LGA offices.",
    "INEC won't extend the 31 December 2026 deadline for PVC collection."])
def test_what_was_said_about_the_old_day_is_never_said_about_the_new_one(said):
    both = [("INEC", NOTICE), ("INEC", EXTENSION)]
    assert with_extension(said, latest(said, both), STILL_OPEN[1]) == LONGER
    assert ended(said, both, NOW_CLOSED[0]) == OVER_NOW


def test_what_the_extension_does_not_change():
    asked, both = STILL_OPEN[1], [("INEC", NOTICE), ("INEC", EXTENSION)]
    for said in ("PVC collection in the wards took place from 7 to 13 December 2026.", "PVC collection in the wards is over.",
                 "PVC collection is not open on public holidays.", "The date was moved from 31 December 2026 to 7 January 2027.",
                 "The list of observers is dated December 31, 2026."):
        assert with_extension(said, latest(said, both), asked) is None


def test_an_extension_on_another_approved_page_is_believed():
    extended = "INEC has extended PVC collection at its LGA offices to Friday, 8th January, 2027."
    asked = datetime(2027, 1, 4, 12, tzinfo=UTC)
    assert ended(PLACE, [("INEC", NOTICE)], asked) == OVER
    assert ended(PLACE, [("INEC", NOTICE)], asked, [("INEC", NOTICE), ("INEC", extended)]) is None
    assert ended(PLACE, [("INEC", NOTICE), ("INEC", extended)], asked) is None
    assert "was 8 January 2027" in ended(PLACE, [("INEC", NOTICE), ("INEC", extended)], CLOSED[2])
    assert collection_ended(["Where do I pick up my voter's card?"], [("INEC", NOTICE)], asked, [("INEC", extended)]) is None
    # Another thing on the same page keeps its own last day.
    page = NOTICE + " Nomination forms may be returned from 1st to 10th September, 2026."
    assert "10 September 2026" in ended("Nomination forms are returned at the headquarters.", [("INEC", page)], asked, [("INEC", EXTENSION)])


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
