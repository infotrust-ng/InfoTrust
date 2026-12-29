"""Whether what was heard is a prepared question, may be one, or is another question."""

import json
import random
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.api.v1 import qa
from app.core.config import Settings
from app.modules.ai.prepared_texts import PREPARED, check
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.providers.qa import MockQAProvider, ProviderReply
from app.modules.ai.qa_schemas import ModelQuestionUnderstanding, QuestionInput
from app.modules.ai.question_match import NIGERIAN, match_question
from app.modules.ai.spoken_language import fold
from app.services import voice as voice_service

ASKED = [(name, language, wording) for name, prepared in PREPARED.items() for language in NIGERIAN for wording in prepared.ask[language]]


@pytest.mark.parametrize("name,language,wording", ASKED)
def test_the_same_letters_are_the_same_question(name, language, wording):
    for written in (wording, fold(wording).upper(), wording.rstrip("?") + ".", wording.replace(" ", "", 1), f"Hey InfoTrust, {wording}"):
        for told in (language, None):
            match = match_question(written, told)
            assert match and (match.name, match.language, match.exact) == (name, language, True), written


@pytest.mark.parametrize("language,heard,name", [  # what the speech service made of them in the paid trials
    ("ha", "Yau shi ne zan shuga ban ƙasa.", "president"), ("ha", "Yaushe ne za a yi shugaban ƙasa?", "president"),
    ("ha", "Yauchen ezayan sugoban kasa.", "president"),
])
def test_a_misheard_question_is_only_asked_about(language, heard, name):
    match = match_question(heard, language)
    assert (match.name, match.exact) == (name, False)
    assert match_question(heard, None) is None and match_question(heard, "en") is None


@pytest.mark.parametrize("language,other", [
    # with a "not" more or less
    ("pcm", "I fit vote with PVC?"), ("pcm", "If the machine read my fingerprint nko?"), ("pcm", "When dem no go do presidential election?"),
    ("pcm", "I no fit vote without PVC?"),
    ("ha", "Zan iya kaɗa ƙuri'a tare da PVC?"), ("ha", "Yaushe ba za a yi zaɓen shugaban ƙasa ba?"),
    ("ha", "Idan na'urar ta karanta zanen yatsana fa?"), ("ha", "Ba zan iya kaɗa ƙuri'a ba tare da PVC ba?"),
    ("yo", "Ṣé mo lè dìbò pẹ̀lú PVC?"), ("yo", "Tí ẹ̀rọ náà bá ka ìka ọwọ́ mi ńkọ́?"), ("yo", "Ṣé mi ò lè dìbò láìsí PVC?"),
    ("yo", "Ọjọ́ wo ni wọn kò ní dìbò yan ààrẹ?"), ("yo", "Ọjọ́ wo ni wọ́n má dìbò yan ààrẹ?"),
    ("ig", "Enweghị m ike ịtụ vootu na-enweghị PVC?"), ("ig", "Kedu mgbe a na-agaghị eme ntuli aka onyeisi ala?"),
    ("ig", "Ọ bụrụ na igwe ahụ agụọ akara mkpịsị aka m?"),
    # another election, or none
    ("yo", "Ìgbà wo ni ìdìbò máa wáyé?"), ("ha", "Yaushe ne zaɓen?"), ("ig", "Kedu mgbe a ga-eme ntuli aka?"),
    ("pcm", "When election go be?"), ("pcm", "When dem go do senatorial election?"), ("ha", "Yaushe ne zaɓen majalisar dattawa?"),
    # a place or a year
    ("ha", "Yaushe ne zaɓen gwamna a Kano?"), ("yo", "Ìgbà wo ni ìdìbò gómìnà ní Èkó?"), ("ig", "Kedu mgbe a ga-eme ntuli aka gọvanọ 2023?"),
    ("yo", "Ik bouw niet in die boare."), ("ha", ""), ("ig", "?"),
])
def test_another_question_is_not_even_asked_about(language, other):
    assert match_question(other, language) is None


def test_no_other_question_is_taken_for_a_prepared_one():
    seen = 0
    for number in ("", "_2", "_3", "_4"):
        for language, rows in json.loads((Path(__file__).parent / f"new_questions{number}.json").read_text()).items():
            for question, want, *_ in rows:
                match = match_question(question, language)
                seen += 1
                assert match is None or match.name == want, question
    assert seen == 225


SOUNDS = {"b": "p", "p": "b", "d": "t", "t": "d", "g": "k", "k": "g", "z": "s", "s": "z", "a": "e", "e": "a", "o": "u", "u": "o",
          "i": "e", "n": "m", "m": "n", "l": "r", "r": "l"}


def _misheard(text, share, rnd):
    heard = []
    for letter in fold(text):
        luck = rnd.random() / share
        heard.append(letter if luck >= 1 else "" if letter == " " or luck > 0.8 else SOUNDS.get(letter, letter) if luck < 0.6 else letter * 2)
    return "".join(heard)


def test_mistakes_never_lead_to_the_wrong_question():
    rnd, found = random.Random(5), Counter()
    for share in (0.05, 0.1, 0.15, 0.2, 0.3):
        for name, language, wording in ASKED * 5:
            match = match_question(_misheard(wording, share, rnd), language)
            found[share, match and match.name == name] += 1
    assert not any(result is False for _, result in found)
    assert found[0.1, True] / (found[0.1, True] + found[0.1, None]) > 0.75  # and most are still recognised


# --- in the answer ------------------------------------------------------------------------------

class Listener(MockQAProvider):
    """Notes what a model is asked, and understands the English of the prepared questions only."""

    def __init__(self):
        super().__init__()
        self.asked = []

    def understand(self, request):
        self.asked.append((request.question, request.language))
        return ProviderReply(ModelQuestionUnderstanding(
            intent="election_schedule", topics=[], entities=[], search_queries_en=["presidential election date"], ambiguities=[],
            instructions_in_question=False, uncertain=False), model_version="t")


@pytest.fixture
def ask(monkeypatch):
    model = Listener()
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda _settings: QuestionAnsweringPipeline(model, allow_mock=True))
    monkeypatch.setattr(qa, "record_retrieval_run", lambda *_, **kept: ask.traces.append(kept))
    monkeypatch.setattr(qa, "_answer_turn", lambda body, *_: ("goes on", body.text, body.selected_language))

    def ask(text, language, entered_by="voice", **switches):
        settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="x", **switches)
        body = qa.AskQuestionInput(text=text, selected_language=language, entered_by=entered_by)
        return qa._answer_in_conversation(body, SimpleNamespace(state=SimpleNamespace(request_id="c")), None, settings, None)

    ask.traces, ask.model = [], model
    return ask


def test_a_near_match_is_asked_about_in_that_language_and_nothing_is_answered(ask):
    data = ask("Yau shi ne zan shuga ban ƙasa.", "ha")["data"]
    question = PREPARED["president"].ask["ha"][0]
    assert data["did_you_mean"] == {"question": question, "language": "ha"}
    assert (data["outcome"], data["statements"], data["sources"]) == ("needs_clarification", [], [])
    assert data["local"]["answer"] == check("president", "ha") and question in data["local"]["answer"]
    assert data["speech"] is None and [item["kind"] for item in data["clarifications"]] == ["did_you_mean"]
    assert "When is the presidential election?" in data["clarifications"][0]["prompt"]["text"]
    assert ask.model.asked == [] and ask.traces[0]["outcome"] == "needs_clarification"
    # After the yes, exactly that question is asked.
    assert ask(question, "ha") == ("goes on", question, "ha")


def test_the_check_is_spoken_only_by_a_recording(ask, monkeypatch):
    switches = {"voice_speak_hausa": True, "voice_computer_languages": "en,ha"}
    assert ask("Yau shi ne zan shuga ban ƙasa.", "ha", **switches)["data"]["speech"] is None
    monkeypatch.setattr(voice_service, "is_recorded", lambda *_: True)
    assert ask("Yau shi ne zan shuga ban ƙasa.", "ha", **switches)["data"]["speech"]["text"] == check("president", "ha")


@pytest.mark.parametrize("text,language,entered_by,into", [
    ("Yaushe ne zaɓen shugaban ƙasa?", None, "voice", "ha"),  # the words themselves say which language
    ("Yaushe ne zaɓen gwamna a Kano?", "ha", "voice", "ha"),  # any other question goes on as always
    ("Yau shi ne zan shuga ban ƙasa.", "ha", "keyboard", "ha"),  # typed questions are not asked about
])
def test_everything_else_goes_on_to_the_checked_answer(ask, text, language, entered_by, into):
    assert ask(text, language, entered_by) == ("goes on", text, into)


@pytest.mark.parametrize("language", NIGERIAN)
@pytest.mark.parametrize("told", [True, False])
def test_a_prepared_question_is_understood_from_its_own_english(language, told):
    model = Listener()
    pipeline = QuestionAnsweringPipeline(model, allow_mock=True)
    plan = pipeline.prepare(QuestionInput(
        question_id=uuid.uuid4(), text=PREPARED["president"].ask[language][1],
        selected_language=language if told else None, entered_by="keyboard", asked_at=datetime(2027, 1, 8, tzinfo=timezone.utc)))
    assert model.asked == [("When is the presidential election?", "en")]
    assert (plan.status, plan.language) == ("ready", language)
    assert [(query.text, query.language) for query in plan.retrieval.queries][1] == ("When is the presidential election?", "en")
