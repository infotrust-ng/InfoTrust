"""Groq backup: used only for transient Gemini failures on English questions."""

import json

import httpx
import pytest

from app.modules.ai.config import GeminiConfig
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.language_schemas import LanguageIdentification
from app.modules.ai.providers.groq import (
    BackupLanguageProvider,
    BackupQAProvider,
    GroqConfig,
    GroqProvider,
    strict_schema,
)
from app.modules.ai.providers.language import GeminiLanguageProvider
from app.modules.ai.providers.qa import create_gemini_qa_provider
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer, ModelQuestionUnderstanding
from app.modules.ai.tests.qa_fixtures import model_answer, official, question, understanding
from app.modules.ai.tests.test_qa_production import Script

KEY = "groq-test-secret"
ENGLISH = {"primary": "en", "languages": ["en"], "mixed": False, "confidence": 0.95, "uncertain": False}
HAUSA = {**ENGLISH, "primary": "ha", "languages": ["ha"]}


class Groq:
    """Scripted Groq transport: a status code, a reply body, or (body, finish_reason)."""

    def __init__(self, *steps):
        self.steps, self.requests = list(steps), []

    def __call__(self, request):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, int):
            return httpx.Response(step, text="private provider error body")
        body, reason = step if isinstance(step, tuple) else (step, "stop")
        return httpx.Response(200, json={
            "choices": [{"finish_reason": reason, "message": {"role": "assistant", "content": json.dumps(body)}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}})


def build(gemini, groq):
    config = GeminiConfig(api_key="gemini-test", model="test-model")
    backup = GroqProvider(GroqConfig(api_key=KEY), httpx.MockTransport(groq))
    primary = create_gemini_qa_provider(config, httpx.MockTransport(gemini), max_attempts=2, sleep=lambda _: None)
    language = BackupLanguageProvider(GeminiLanguageProvider(config, httpx.MockTransport(gemini)), backup)
    return QuestionAnsweringPipeline(BackupQAProvider(primary, backup), language_pipeline=LanguagePipeline(language))


def ask(pipeline, **changes):
    return pipeline.answer(pipeline.prepare(question(**changes)), [official()])


def test_rate_limited_gemini_is_covered_and_recorded():
    groq = Groq(understanding(), model_answer())
    response = ask(build(Script(429, 429, 429, 429), groq))
    assert response.outcome == "answered" and response.statements
    assert response.diagnostics.model_versions == ["groq/openai/gpt-oss-120b"]
    assert response.diagnostics.total_tokens == 60
    sent = json.loads(groq.requests[0].content)
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert str(groq.requests[0].url) == "https://api.groq.com/openai/v1/chat/completions"
    assert KEY not in response.model_dump_json()


def test_healthy_gemini_never_calls_the_backup():
    groq = Groq()
    assert ask(build(Script(understanding(), model_answer()), groq)).outcome == "answered"
    assert groq.requests == []


@pytest.mark.parametrize("step", [
    model_answer(outcome="insufficient_evidence", statements=[]),  # abstained
    400,  # rejected
    {"unexpected": True},  # broke the contract
])
def test_backup_is_not_a_second_opinion(step):
    groq = Groq()
    response = ask(build(Script(understanding(), step), groq))
    assert response.outcome in ("insufficient_evidence", "unavailable") and not response.statements
    assert groq.requests == []


def test_backup_answer_with_an_invented_citation_is_refused():
    bad = model_answer(statements=[{"text": "Polls open at 8:30.", "source_ids": ["S9"]}])
    response = ask(build(Script(understanding(), 503, 503), Groq(bad)))
    assert response.outcome == "unavailable" and not response.statements


@pytest.mark.parametrize("step", [429, 401, (model_answer(), "length"), {"wrong": 1}])
def test_failed_backup_reports_the_original_problem(step):
    response = ask(build(Script(understanding(), 429, 429), Groq(step)))
    assert response.outcome == "unavailable" and "RATE_LIMIT" in response.diagnostics.codes


def test_other_languages_do_not_use_the_backup():
    groq = Groq()
    response = ask(build(Script(429, 429), groq), selected_language="ha")
    assert response.outcome == "unavailable" and groq.requests == []


@pytest.mark.parametrize("detected,outcome", [(ENGLISH, "answered"), (HAUSA, "needs_clarification")])
def test_backup_language_detection_is_trusted_for_english_only(detected, outcome):
    gemini = Script(429, understanding(), model_answer())
    assert ask(build(gemini, Groq(detected)), selected_language=None).outcome == outcome


@pytest.mark.parametrize("model", [ModelAnswer, ModelQuestionUnderstanding, LanguageIdentification])
def test_schemas_meet_the_strict_mode_rules(model):
    def check(node):
        if isinstance(node, list):
            [check(item) for item in node]
        elif isinstance(node, dict):
            assert not {"maxItems", "minLength", "maximum", "default"} & node.keys()
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            [check(child) for child in node.values()]

    check(strict_schema(model.model_json_schema()))


@pytest.mark.parametrize("text,kind,span,asks", [
    ("Who is the APC presidential candidate for 2027?", "date", "2027", False),
    ("Who is the APC presidential candidate for 2027?", "scope", None, False),
    ("Who is the APC candidate?", "scope", None, True),
    ("When is the election on 5 March?", "date", "5 March", True),
    # Asked live on 2026-12-18 and wrongly sent back to the voter.
    ("when is the presidential election coming up?", "reference", "presidential election", False),
    ("when is the presidential election coming up?", "date", "presidential election", False),
    ("when is the presidential election coming up?", "date", None, False),
    ("How do I get my downloadable PVC?", "reference", "PVC", False),
    ("How do I get my downloadable PVC?", "reference", "downloadable PVC", False),
    ("When is the governorship election?", "scope", "governorship election", False),
    # Still open: a pointing word, an unnamed election, a partial date, a shared name.
    ("Is it open in my ward?", "reference", "it", True),
    ("When will dat thing start?", "reference", "dat thing", True),
    ("When is the election?", "scope", "election", True),
    ("Will offices open that Monday?", "date", "that Monday", True),
    ("Did Musa withdraw?", "name", "Musa", True),
])
def test_a_named_year_and_contest_need_no_clarification(text, kind, span, asks):
    model = understanding(intent="candidates_parties", entities=[], ambiguities=[{"kind": kind, "span": span}])
    plan = build(Script(model), Groq()).prepare(question(text=text))
    assert (plan.status == "needs_clarification") is asks
