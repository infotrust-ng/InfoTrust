"""A checked answer is reused only while nothing it depends on has changed."""

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1 import qa
from app.core.config import Settings
from app.db.base import Base
from app.db.models import (
    Assessment, AuditEvent, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report, ReportVersion,
    Source, Submission, User,
)
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer, ModelFollowUp, ModelQuestionUnderstanding
from app.modules.ai.providers.translation import TranslationProviderResponse
from app.modules.ai.translation import TranslationPipeline
from app.modules.ai.translation_schemas import ModelTranslation
from app.services.answer_cache import AnswerCache, answer_key

NOW = datetime.now(timezone.utc)
SAID = "Polling units open nationwide at 8:30 AM and voting ends at 2:30 PM."


class Model:
    provider, model, mock = "gemini", "test", False

    def __init__(self, version="gemini-test", delay=0.0, fail=False):
        self.calls, self.version, self.delay, self.fail = 0, version, delay, fail

    def understand(self, request):
        self.calls += 1
        time.sleep(self.delay)
        if self.fail:
            raise ProviderError("RATE_LIMIT")
        return ProviderReply(value=ModelQuestionUnderstanding(
            intent="polling_procedure", topics=["polling_procedure"], entities=[], ambiguities=[],
            search_queries_en=["polling units opening time"], instructions_in_question=False, uncertain=False),
            model_version=self.version, attempts=1, usage=None)

    def answer(self, request):
        return ProviderReply(value=ModelAnswer(
            outcome="answered", statements=[{"text": SAID, "source_ids": ["S1"]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False), model_version=self.version, attempts=1, usage=None)


@pytest.fixture
def site(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'site.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (
        User, Source, Submission, Document, DocumentSupersession, Claim, ClaimCluster, EvidenceItem, Assessment,
        Report, ReportVersion, AuditEvent)])
    make = sessionmaker(bind=engine, expire_on_commit=False)
    before = NOW - timedelta(hours=1)
    with make() as db:
        reviewer = User(external_subject="r", role="reviewer")
        source = Source(name="INEC", base_url="https://inec.example.invalid", source_type="official", publisher="INEC",
                        crawl_method="http", is_enabled=True, approved_at=before)
        db.add_all([reviewer, source])
        db.flush()
        page = Document(source_id=source.id, title="Voting hours", text_content=SAID, content_hash="a" * 64,
                        canonical_url="https://inec.example.invalid/hours", normalisation_version="t",
                        retrieved_at=before, created_at=before, reviewed_by=reviewer.id, reviewed_at=before,
                        is_public=True, jurisdiction="nigeria", election_type="general")
        db.add(page)
        db.commit()
        ids = SimpleNamespace(source=source.id, page=page.id)
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", gemini_api_key="unused", elevenlabs_api_key="unused",
                        qa_trace_enabled=False)
    model = Model()
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda _: QuestionAnsweringPipeline(model))

    def ask(text="What time do polling units open?", language="en"):
        with make() as db:
            return qa.answer_for_voice(db, settings, text, language=language, correlation_id="c-1")["data"]

    yield SimpleNamespace(ask=ask, model=model, make=make, ids=ids, settings=settings)
    engine.dispose()


def test_the_same_question_is_answered_without_the_model(site):
    first, second = site.ask(), site.ask("  what time do POLLING units open ")
    assert first["outcome"] == second["outcome"] == "answered" and site.model.calls == 1
    assert second["statements"] == first["statements"] and second["sources"] == first["sources"]
    assert second["original_question"].casefold().strip() == "what time do polling units open"
    assert second["question_id"] != first["question_id"]


@pytest.mark.parametrize("text,language", [
    ("What time do polling units close?", "en"), ("What time do polling units open?", "pcm"),
    ("What time do polling units not open?", "en"),
])
def test_a_different_question_or_language_is_never_reused(site, text, language):
    site.ask()
    site.ask(text, language)
    assert site.model.calls == 2


def test_a_withdrawn_page_stops_its_old_answer_at_once(site):
    assert site.ask()["outcome"] == "answered"
    with site.make() as db:
        db.get(Document, site.ids.page).is_public = False
        db.commit()
    assert site.ask()["outcome"] != "answered"


@pytest.mark.parametrize("change", ["source off", "page approved", "audit event", "report"])
def test_any_change_to_the_evidence_asks_the_model_again(site, change):
    site.ask()
    with site.make() as db:
        page = db.get(Document, site.ids.page)
        if change == "source off":
            db.get(Source, site.ids.source).is_enabled = False
        elif change == "page approved":
            page.reviewed_at = NOW
        elif change == "audit event":
            db.add(AuditEvent(actor_type="user", event_type="document.restored", entity_type="document",
                              entity_id=page.id, correlation_id="x", event_payload_json={}))
        else:
            db.add(DocumentSupersession(older_document_id=page.id, newer_document_id=site.ids.source,
                                        provenance="test", dismissed_at=NOW))
        db.commit()
    site.ask()
    assert site.model.calls == 2


def test_the_answer_changes_at_midnight_in_nigeria(site):
    with site.make() as db:
        keys = [answer_key(db, site.settings, "How long?", None, datetime(2026, 12, 18, hour, minute, tzinfo=timezone.utc))
                for hour, minute in ((10, 0), (22, 59), (23, 0))]
    assert keys[0] == keys[1] != keys[2]


def test_a_failure_is_not_kept(site):
    site.model.fail = True
    assert site.ask()["outcome"] == "unavailable"
    site.model.fail = False
    assert site.ask()["outcome"] == "answered"


def test_many_people_asking_at_once_use_one_model_call(site):
    site.model.delay = 0.3
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: site.ask(), range(8)))
    assert {a["outcome"] for a in answers} == {"answered"} and site.model.calls == 1


def test_answers_expire_and_the_oldest_make_room(site):
    clock = [0.0]
    cache = AnswerCache(seconds=1800, size=2, clock=lambda: clock[0])

    def answer(**changes):
        found = {"mock": False, "answer_prompt_version": "v", "model_versions": ["gemini"], **changes}
        kept = [SimpleNamespace(key=key) for key in found.pop("caveats", ())]
        return SimpleNamespace(outcome=found.pop("outcome", "answered"), caveats=kept, diagnostics=SimpleNamespace(**found))

    cache.put("a", answer())
    cache.put("backup", answer(model_versions=["groq/x"]))
    clock[0] = 301
    assert cache.get("backup") is None and cache.get("a") is not None
    clock[0] = 1800
    assert cache.get("a") is None
    for key in "abc":
        cache.put(key, answer())
    assert cache.get("a") is None and cache.get("c") is not None
    for skipped in (answer(mock=True), answer(answer_prompt_version=None), answer(outcome="insufficient_evidence"),
                    answer(outcome="needs_clarification"), answer(outcome="conflicting_evidence"),
                    answer(caveats=["translation_unavailable"])):
        cache.put("skipped", skipped)
        assert cache.get("skipped") is None


def test_waiting_callers_are_released_if_the_first_one_fails():
    cache, started, results = AnswerCache(60, 5), threading.Event(), []

    def lead():
        with pytest.raises(RuntimeError), cache.first("k") as (first, _):
            assert first
            started.set()
            time.sleep(0.1)
            raise RuntimeError

    leader = threading.Thread(target=lead)
    leader.start()
    started.wait()
    with cache.first("k", wait=5) as (first, flight):
        results.append((first, flight.response))
    leader.join()
    assert results == [(False, None)]  # nothing to share, so this caller answers for itself


def test_a_failed_check_never_costs_the_answer(site, monkeypatch):
    def broken(*args):
        raise RuntimeError("database detail")

    monkeypatch.setattr(qa, "answer_key", broken)
    assert site.ask()["outcome"] == site.ask()["outcome"] == "answered" and site.model.calls == 2


def test_reuse_can_be_turned_off(site):
    site.settings.qa_answer_reuse_seconds = 0
    site.ask()
    site.ask()
    assert site.model.calls == 2


def test_the_live_pipeline_detects_plain_english_without_a_model():
    from app.modules.ai.qa_schemas import QuestionInput

    class NoDetector:
        provider = SimpleNamespace(mock=False)

        def run(self, *args):
            raise AssertionError("no model call is needed")

    live = qa.get_qa_pipeline(Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", gemini_api_key="k"))
    assert live.skip_detection_for_plain_english
    live.language_pipeline = NoDetector()
    question = QuestionInput(question_id=uuid.uuid4(), text="What is the INEC phone number?",
                             entered_by="keyboard", asked_at=NOW, correlation_id="c")
    assert live._language(question, []) == ("en", "detected", None, False)


def test_a_failure_is_shared_with_those_waiting_but_not_kept(site):
    site.model.delay, site.model.fail = 0.3, True
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: site.ask(), range(8)))
    assert {a["outcome"] for a in answers} == {"unavailable"} and site.model.calls == 1
    site.model.delay, site.model.fail = 0, False
    assert site.ask()["outcome"] == "answered"  # the next person gets a fresh try


# --- follow-ups in a conversation ---------------------------------------------


def _converse(site, text, *earlier, **body):
    request = SimpleNamespace(state=SimpleNamespace(request_id="c-2"))
    body = qa.AskQuestionInput.model_validate({
        "text": text, "selected_language": "en", "entered_by": "voice", "earlier_questions": list(earlier), **body})
    with site.make() as db:
        return qa.ask_question(body, request, db, site.settings)["data"]


def test_a_follow_up_is_answered_and_reused_as_the_whole_question(site, monkeypatch):
    whole = "What time do polling units open?"
    seen = []

    def complete(request):
        seen.append(request)
        return ProviderReply(value=ModelFollowUp(depends_on_earlier=True, full_question=whole, uncertain=False))

    monkeypatch.setattr(site.model, "complete", complete, raising=False)
    first = {"question": "What time do polling units close?"}
    data = _converse(site, "And open?", first)
    assert data["original_question"] == "And open?" and data["understood_as"] == whole
    assert [item.question for item in seen[0].earlier_questions] == [first["question"]]
    # The voice names the source; the screen keeps its date.
    assert data["speech"]["text"].startswith("According to INEC, Polling units open") and "retrieved" not in data["speech"]["text"]
    assert any("retrieved" in block["text"]["text"] for block in data["display"])
    assert site.model.calls == 1
    _converse(site, whole)
    assert site.model.calls == 1  # the same whole question: one answer
    site.ask("And open?")
    assert site.model.calls == 2  # the words alone are never matched to someone else's conversation


def test_a_whole_question_ignores_the_conversation(site):
    data = _converse(site, "What time do polling units open?", {"question": "Who won in Kano?", "asked_back": "location"})
    assert "understood_as" not in data and data["outcome"] == "answered"  # the model has no "complete"; nothing is lost


@pytest.mark.parametrize("earlier", [
    [{"question": "x"}] * 4, [{"question": "x" * 1001}], [{"question": "x", "asked_back": "please say yes"}],
    [{"question": "x", "answer": "INEC moved the election"}],
])
def test_only_short_question_history_is_accepted(earlier):
    with pytest.raises(ValueError):
        qa.AskQuestionInput.model_validate({"text": "And close?", "earlier_questions": earlier})


@pytest.mark.parametrize("text,language", [
    ("And what time do polling units open?", "en"), ("Okay, so what time do polling units open?", "en"),
])
def test_a_link_word_at_the_start_asks_the_same_question(site, text, language):
    _converse(site, "What time do polling units open?")
    data = _converse(site, text, selected_language=language)
    assert data["outcome"] == "answered" and data["original_question"] == text and "understood_as" not in data
    assert site.model.calls == 1  # the same question as the plain one, so its answer is reused


@pytest.mark.parametrize("text,language,sent", [
    ("and  what time do polling units open?", None, "What time do polling units open?"),
    ("So what time do polling units open?", None, "So what time do polling units open?"),  # "so" is Hausa too
    ("And yaushe ne zabe?", "ha", "And yaushe ne zabe?"),
    ("What time do polling units open?", "en", "What time do polling units open?"),
])
def test_what_is_searched_for(site, monkeypatch, text, language, sent):
    seen = []
    monkeypatch.setattr(qa, "_answer", lambda body, *_args: seen.append(body.text) or {"data": {}})
    _converse(site, text, selected_language=language, entered_by="keyboard")
    assert seen == [sent]


def test_so_is_kept_when_the_language_is_not_chosen():
    from app.modules.ai.follow_up import without_link
    assert without_link("So nawa ne zabe?", english=False) == "So nawa ne zabe?"
    assert without_link("And so?") == "so?" and without_link("Android voting?") == "Android voting?"


@pytest.mark.parametrize("text,language,sent", [
    ("When is the governmental election?", "en", "When is the governorship election?"),  # heard by speech-to-text
    ("When is the governoship election?", None, "When is the governorship election?"),  # typed
    ("When is the local government election?", "en", "When is the local government election?"),
    ("Yaushe ne governmental election?", "ha", "Yaushe ne governmental election?"),  # English names only
])
def test_misheard_election_names_are_read_as_the_election(site, monkeypatch, text, language, sent):
    seen = []
    monkeypatch.setattr(qa, "_answer", lambda body, *_args: seen.append(body.text) or {"data": {}})
    _converse(site, text, selected_language=language, entered_by="keyboard")
    assert seen == [sent]


def test_the_voters_own_words_are_kept_beside_the_reading(site, monkeypatch):
    monkeypatch.setattr(qa, "_answer", lambda body, *_args: {"data": {"original_question": body.text}})
    data = _converse(site, "When is the governmental election?", {"question": "What about the presidental one?"})
    assert data["original_question"] == "When is the governmental election?"
    assert data["understood_as"] == "When is the governorship election?"


# --- the kind of turn --------------------------------------------------------

GOVERNORSHIP = "The Governorship / State House Of Assembly Election is on February 6, 2027."


def _checked(text, statements=(GOVERNORSHIP,), outcome="answered"):
    return {"data": {
        "outcome": outcome, "original_question": text,
        "headline": {"text": "Here is what our sources say.", "lang": "en"},
        "statements": [{"text": {"text": s, "lang": "en"}, "source_ids": ["S1"]} for s in statements],
        "display": [{"role": "headline", "text": {"text": "Here is what our sources say.", "lang": "en"}}]
                   + [{"role": "statement", "text": {"text": s, "lang": "en"}} for s in statements]
                   + [{"role": "source", "text": {"text": "Source: INEC, retrieved 18 December 2026.", "lang": "en"}}],
        "speech": {"text": "According to INEC, " + (statements[0] if statements else "nothing."), "language": "en",
                   "speech_token": "v1.1.old"},
    }}


@pytest.fixture
def turns(site, monkeypatch):
    asked = []

    def answer(body, *_args):
        asked.append(body.text)
        return _checked(body.text, **turns.next) if turns.next else _checked(body.text)

    turns.next = {}
    monkeypatch.setattr(qa, "_answer_follow_up", answer)
    monkeypatch.setattr(qa, "bind_speech", lambda text, language, _settings: {
        "text": text, "language": language, "speech_token": "v1.1.new"})
    return SimpleNamespace(asked=asked, say=lambda text, *earlier: _converse(site, text, *earlier), set=turns)


def test_a_check_that_agrees_with_the_source_starts_with_yes(turns):
    data = turns.say("You sure it's February 6th, 2027?", {"question": "When is the governorship election?"})
    assert data["turn"] == {"type": "check", "verdict": "same"}
    assert data["headline"]["text"] == data["display"][0]["text"]["text"] == "Yes, that's right."
    assert data["speech"]["text"] == f"Yes, that's right. According to INEC, {GOVERNORSHIP}"
    assert data["speech"]["speech_token"] == "v1.1.new"
    assert any(GOVERNORSHIP == block["text"]["text"] for block in data["display"])  # the fact itself is unchanged


def test_a_check_that_differs_says_no_and_gives_the_sources_date(turns):
    data = turns.say("Isn't it February 13th?", {"question": "When is the governorship election?"})
    assert data["turn"] == {"type": "check", "verdict": "differs"}
    assert data["speech"]["text"].startswith("No, not 13 February. According to INEC")


@pytest.mark.parametrize("statements,outcome", [
    ((GOVERNORSHIP, "The Presidential Election is on January 16, 2027."), "answered"),  # two dates: which one?
    (("Polling units open at 8:30 AM.",), "answered"),  # no date to compare
    ((), "insufficient_evidence"),
])
def test_no_yes_or_no_without_exactly_one_checked_date(turns, statements, outcome):
    turns.set.next = {"statements": statements, "outcome": outcome}
    data = turns.say("Is the election on 6 February 2027?")
    assert "turn" not in data and data["headline"]["text"] == "Here is what our sources say."
    assert data["speech"]["speech_token"] == "v1.1.old"


def test_a_question_that_asks_for_a_date_is_not_a_check(turns):
    data = turns.say("When is it, February 6th?")
    assert "turn" not in data


def test_tell_me_more_answers_the_last_question_and_reads_all_of_it(turns):
    data = turns.say("Tell me more", {"question": "What time do polling units open?"},
                     {"question": "When is the governorship election?"})
    assert turns.asked == ["When is the governorship election?"]
    assert data["turn"] == {"type": "more"} and data["original_question"] == "Tell me more"
    assert data["understood_as"] == "When is the governorship election?"
    assert data["speech"]["text"].startswith("Here is what our sources say. The Governorship")
    assert data["speech"]["text"].endswith("retrieved 18 December 2026.")


def test_tell_me_more_with_nothing_before_is_an_ordinary_question(turns):
    data = turns.say("Tell me more")
    assert turns.asked == ["Tell me more"] and "turn" not in data


# --- one question in other words ---------------------------------------------

THE_DATE = "The 2027 presidential election will hold on Saturday, 16 January 2027."
LANGUAGE_SAYS = {
    "ha": "Zaɓen shugaban ƙasa na 2027 zai gudana ranar Saturday, 16 January 2027.",
}


class Dates(Model):
    """Reads the question as given in ``reads``, and writes the date from the source."""

    def __init__(self):
        super().__init__()
        self.reads: dict[str, str] = {}
        self.written = 0

    def understand(self, request):
        reply = super().understand(request)
        return ProviderReply(value=reply.value.model_copy(update={
            "intent": "election_schedule", "topics": [],
            "search_queries_en": [self.reads.get(request.question, request.question)]}),
            model_version=self.version, attempts=1, usage=None)

    def answer(self, request):
        self.written += 1
        said = next(item.excerpt for item in request.evidence)
        return ProviderReply(value=ModelAnswer(
            outcome="answered", statements=[{"text": said, "source_ids": ["S1"]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False), model_version=self.version, attempts=1, usage=None)


class Translator:
    provider, model, mock = "gemini", "test", False

    def __init__(self):
        self.fail, self.asked, self.wrong = False, [], False

    def translate(self, request):
        self.asked.append(request.target_language)
        if self.fail:
            raise ProviderError("PROVIDER_UNAVAILABLE", True)
        text = "when is the presidential election" if request.target_language == "en" else LANGUAGE_SAYS["ha"]
        text = text.replace("16", "17") if self.wrong else text
        return TranslationProviderResponse(translation=ModelTranslation(
            source_language=request.source_language, target_language=request.target_language, translated_text=text,
            confidence=0.95, uncertain=False, abstained=False, ambiguity_flags=[],
            preservation={name: "preserved" for name in ModelTranslation.model_fields["preservation"].annotation.model_fields}),
            model_version="test")


@pytest.fixture
def dates(site, monkeypatch):
    with site.make() as db:
        for number, (title, text, kind) in enumerate((
                ("Date of the presidential election", THE_DATE, "presidential"),
                ("Date of the governorship election",
                 "The 2027 governorship election will hold on Saturday, 6 February 2027.", "governorship"))):
            db.add(Document(
                source_id=site.ids.source, title=title, text_content=text, content_hash=str(number + 1) * 64,
                canonical_url=f"https://inec.example.invalid/{kind}", normalisation_version="t",
                retrieved_at=NOW - timedelta(hours=1), created_at=NOW - timedelta(hours=1),
                reviewed_by=db.query(User).first().id, reviewed_at=NOW - timedelta(hours=1), is_public=True,
                jurisdiction="nigeria", election_type=kind))
        db.commit()
    model, translator = Dates(), Translator()
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda _: QuestionAnsweringPipeline(
        model, translation_pipeline=TranslationPipeline(translator)))
    return SimpleNamespace(ask=site.ask, model=model, make=site.make, translator=translator)


def _said(data):
    return [item["text"]["text"] for item in data["statements"]]


def test_the_same_date_asked_in_other_words_is_written_only_once(dates):
    first = dates.ask("When is the presidential election?")
    again = dates.ask("What date is fixed for the presidential election in Nigeria?")
    assert _said(first) == _said(again) == [THE_DATE]
    assert dates.model.calls == 2 and dates.model.written == 1  # both were read and searched for
    assert again["original_question"].startswith("What date") and again["question_id"] != first["question_id"]


@pytest.mark.parametrize("text", [
    "When is the governorship election?", "When is the presidential election in Kano?",
    "Is the presidential election on 13 February 2027?", "When was the 2023 presidential election?",
    "When is the presidential election not holding?", "When was the presidential election postponed?",
    "When was the presidential election scheduled?", "When did INEC set the presidential election?",
    "When is the presidential election campaign?", "When is the presidential election, and who won it?",
    "How many days until the presidential election?"])
def test_a_question_that_asks_anything_else_never_shares_the_answer(dates, text):
    dates.ask("When is the presidential election?")
    with dates.make() as db:
        dates.model.written = 0
        seen = []
        original = AnswerCache.get
        AnswerCache.get = lambda self, key: seen.append(original(self, key)) or seen[-1]
        try:
            dates.ask(text)
        finally:
            AnswerCache.get = original
        assert not any(seen) and db is not None


def test_a_changed_page_ends_the_shared_answer(dates):
    dates.ask("When is the presidential election?")
    with dates.make() as db:
        page = db.query(Document).filter_by(election_type="presidential").one()
        page.text_content = "The 2027 presidential election will hold on Saturday, 23 January 2027."
        page.reviewed_at = datetime.now(timezone.utc)
        db.commit()
    assert _said(dates.ask("What date is the presidential election?")) == [
        "The 2027 presidential election will hold on Saturday, 23 January 2027."]


def test_each_language_has_its_own_answer_and_a_failed_translation_is_not_kept(dates):
    hausa = "Yaushe ne zaɓen shugaban ƙasa?"
    dates.model.reads[hausa] = "when is the presidential election"
    dates.ask("When is the presidential election?")
    dates.translator.fail = True
    assert dates.ask(hausa, "ha")["statements"][0]["translation"] is None  # English, as before
    dates.translator.fail = False
    # The next person gets the translation, and not the English answer for half an hour.
    assert dates.ask(hausa, "ha")["statements"][0]["translation"]["text"] == LANGUAGE_SAYS["ha"]


def test_a_checked_sentence_is_translated_once(dates):
    asked = ["Yaushe ne zaɓen shugaban ƙasa?", "Shin yaushe ne zaɓen shugaban ƙasa a Kano?"]
    dates.model.reads.update({asked[0]: "when is the presidential election",
                              asked[1]: "when is the presidential election, on which weekday"})
    first = dates.ask(asked[0], "ha")["statements"][0]["translation"]["text"]
    again = dates.ask(asked[1], "ha")
    assert dates.model.written == 2  # another question: the answer itself is written again
    assert dates.translator.asked.count("ha") == 1 and first == LANGUAGE_SAYS["ha"]
    assert all(item["translation"]["text"] == first for item in again["statements"])


def test_a_translation_that_failed_a_check_is_never_kept(dates):
    hausa = "Yaushe ne zaɓen shugaban ƙasa?"
    dates.model.reads[hausa] = "when is the presidential election"
    dates.translator.wrong = True  # another day than the source gives
    assert dates.ask(hausa, "ha")["statements"][0]["translation"] is None
    dates.translator.wrong = False
    assert dates.ask(hausa, "ha")["statements"][0]["translation"]["text"] == LANGUAGE_SAYS["ha"]
