"""Production-readiness tests for question answering: failure injection, limits,
retries, logging hygiene, mock gating and audit. All network calls are mocked."""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from pydantic import ValidationError

from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.qa import (
    GeminiQAProvider,
    MockQAProvider,
    ProviderReply,
    ResilientQAProvider,
    create_gemini_qa_provider,
)
from app.modules.ai.providers.translation import MockTranslationProvider
from app.modules.ai.qa import MockProviderNotAllowed, QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import QAEvidence
from app.modules.ai.tests.qa_fixtures import (
    EXCERPT,
    INEC,
    Q_TIME,
    STATEMENT,
    model_answer,
    official,
    question,
    understanding,
    unreviewed,
)
from app.modules.ai.translation import TranslationPipeline

SECRET = "test-secret-do-not-log"


def envelope(body):
    return {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(body)}]}}],
        "modelVersion": "resolved-model-v1",
        "usageMetadata": {"promptTokenCount": 21, "totalTokenCount": 35},
    }


class Script:
    """Scripted transport: each item is a status code, a body dict, or an exception."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, int):
            return httpx.Response(step, text="private provider error body")
        return httpx.Response(200, json=envelope(step))


def gemini(script, **limits):
    sleeps = []
    limits.setdefault("sleep", sleeps.append)
    limits.setdefault("jitter", lambda: 1.0)
    provider = create_gemini_qa_provider(
        GeminiConfig(api_key=SECRET, model="test-model"), httpx.MockTransport(script), **limits
    )
    return QuestionAnsweringPipeline(provider), sleeps


def ask(pipeline, evidence=None, **q):
    plan = pipeline.prepare(question(**q))
    return pipeline.answer(plan, [official()] if evidence is None else evidence)


# --- mocks can never pass as live -------------------------------------------


def test_mock_provider_is_refused_without_explicit_opt_in():
    with pytest.raises(MockProviderNotAllowed):
        QuestionAnsweringPipeline(MockQAProvider())


def test_mock_translation_behind_live_provider_is_also_refused():
    live = GeminiQAProvider(GeminiConfig(api_key=SECRET, model="test-model"))
    with pytest.raises(MockProviderNotAllowed):
        QuestionAnsweringPipeline(
            live, translation_pipeline=TranslationPipeline(MockTranslationProvider({}))
        )


def test_allowed_mock_is_labelled_everywhere():
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(provider, allow_mock=True)
    response = ask(pipeline)
    assert response.diagnostics.mock is True
    assert response.display[0].role == "headline"
    assert "test data" in response.display_text


def test_factory_fails_fast_without_configuration(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    with pytest.raises(KeyError):
        create_gemini_qa_provider()
    with pytest.raises(ValueError, match="retired"):
        create_gemini_qa_provider(GeminiConfig(api_key=SECRET, model="gemini-1.5-pro"))


def test_factory_builds_a_live_resilient_provider(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    provider = create_gemini_qa_provider()
    assert isinstance(provider, ResilientQAProvider) and provider.mock is False


# --- bounded retries, deadline and timeouts ---------------------------------


@pytest.mark.parametrize("transient", [503, 500, 504, 429, 408])
def test_transient_errors_are_retried_then_succeed(transient):
    script = Script(transient, understanding(), model_answer())
    pipeline, sleeps = gemini(script)
    response = ask(pipeline)
    assert response.outcome == "answered" and response.diagnostics.mock is False
    assert response.diagnostics.provider_attempts == 3  # 2 for understand, 1 for answer
    assert sleeps == [0.5]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_client_errors_are_not_retried(status):
    script = Script(status)
    pipeline, sleeps = gemini(script)
    response = ask(pipeline)
    assert response.outcome == "unavailable" and "PROVIDER_REJECTED" in response.diagnostics.codes
    assert len(script.requests) == 1 and sleeps == []


def test_retries_are_bounded_with_exponential_backoff():
    script = Script(503, 503, 503)
    pipeline, sleeps = gemini(script, max_attempts=3, base_delay=0.5, max_delay=4.0)
    response = ask(pipeline)
    assert response.outcome == "unavailable"
    assert "PROVIDER_UNAVAILABLE" in response.diagnostics.codes
    assert len(script.requests) == 3 and sleeps == [0.5, 1.0]


def test_network_timeout_is_retried():
    script = Script(httpx.ReadTimeout("slow"), understanding(), model_answer())
    pipeline, _ = gemini(script)
    assert ask(pipeline).outcome == "answered"


def test_overall_deadline_stops_retries():
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    def clock():
        now[0] += 3.0  # each attempt "takes" three seconds
        return now[0]

    script = Script(503, 503, 503, 503, 503)
    pipeline, _ = gemini(script, max_attempts=5, deadline_seconds=5.0, sleep=sleep, clock=clock)
    response = ask(pipeline)
    assert response.outcome == "unavailable"
    assert len(script.requests) < 5


def test_jitter_is_applied():
    pipeline, sleeps = gemini(Script(503, understanding(), model_answer()), jitter=lambda: 0.25)
    ask(pipeline)
    assert sleeps == [0.125]


def test_retry_limits_are_validated():
    with pytest.raises(ValueError):
        ResilientQAProvider(MockQAProvider(), max_attempts=10)


# --- payload limits ---------------------------------------------------------


def test_oversized_provider_response_is_rejected():
    big = understanding(search_queries_en=["x" * 300] * 3)
    script = Script(big)
    provider = create_gemini_qa_provider(
        GeminiConfig(api_key=SECRET, model="test-model", max_response_bytes=1024),
        httpx.MockTransport(script),
        sleep=lambda _: None,
    )
    plan = QuestionAnsweringPipeline(provider).prepare(question())
    assert plan.status == "unavailable" and "RESPONSE_TOO_LARGE" in plan.codes


def test_malformed_provider_json_is_unavailable():
    def handler(_):
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP",
                              "content": {"parts": [{"text": "{not json"}]}}]})

    provider = create_gemini_qa_provider(
        GeminiConfig(api_key=SECRET, model="test-model"), httpx.MockTransport(handler)
    )
    plan = QuestionAnsweringPipeline(provider).prepare(question())
    assert plan.status == "unavailable" and "MALFORMED_RESPONSE" in plan.codes


def test_evidence_is_bounded_by_character_budget():
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(provider, allow_mock=True, max_evidence_chars=200)
    filler = [official(INEC.__class__(int=100 + i), excerpt="Background. " * 15) for i in range(3)]
    response = ask(pipeline, [official(), *filler])
    sent = provider.answer_requests[0].evidence
    assert sum(len(e.excerpt) for e in sent) <= 200
    assert "evidence_truncated" in response.diagnostics.codes


def test_single_excerpt_over_budget_is_unavailable_not_silently_cut():
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(provider, allow_mock=True, max_evidence_chars=10)
    response = ask(pipeline)
    assert response.outcome == "unavailable"
    assert "evidence_over_budget" in response.diagnostics.codes
    assert provider.answer_requests == []


# --- concurrency ------------------------------------------------------------


class Blocking:
    provider, model, mock = "test", "test", False

    def __init__(self):
        self.entered, self.release = threading.Event(), threading.Event()

    def understand(self, request):
        self.entered.set()
        self.release.wait(5)
        raise ProviderError("PROVIDER_UNAVAILABLE", retryable=False)

    def answer(self, request):  # pragma: no cover
        raise AssertionError


def test_concurrency_limit_rejects_instead_of_queueing_forever():
    inner = Blocking()
    provider = ResilientQAProvider(inner, max_concurrency=1, acquire_timeout=0.05)
    pipeline = QuestionAnsweringPipeline(provider)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(pipeline.prepare, question())
        assert inner.entered.wait(2)
        second = pipeline.prepare(question())
        inner.release.set()
        first.result()
    assert second.status == "unavailable" and "CONCURRENCY_LIMIT" in second.codes


def test_parallel_requests_do_not_share_state():
    provider = MockQAProvider({Q_TIME: understanding()}, {Q_TIME: model_answer()})
    pipeline = QuestionAnsweringPipeline(provider, allow_mock=True)
    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(lambda i: ask(pipeline, question_id=INEC.__class__(int=1000 + i)),
                                  range(32)))
    assert {r.question_id.int for r in responses} == set(range(1000, 1032))
    assert all(r.outcome == "answered" for r in responses)


# --- safe error handling ----------------------------------------------------


class Exploding:
    provider, model, mock = "test", "test", False

    def understand(self, request):
        raise RuntimeError(f"boom with private detail {request.question}")

    def answer(self, request):  # pragma: no cover
        raise AssertionError


def test_unexpected_exception_is_unavailable_and_not_leaked(caplog):
    caplog.set_level(logging.DEBUG, logger="app.modules.ai.qa")
    plan = QuestionAnsweringPipeline(Exploding()).prepare(question())
    assert plan.status == "unavailable" and "INTERNAL_ERROR" in plan.codes
    blob = " ".join(f"{r.getMessage()} {getattr(r, 'qa', '')}" for r in caplog.records)
    assert "RuntimeError" in blob and "private detail" not in blob and Q_TIME not in blob


class BrokenTranslator:
    provider = type("P", (), {"mock": False})()

    def run(self, request):
        raise RuntimeError("translator down")


def test_translation_crash_falls_back_to_english():
    script = Script(understanding(), model_answer())
    provider = create_gemini_qa_provider(
        GeminiConfig(api_key=SECRET, model="test-model"), httpx.MockTransport(script)
    )
    pipeline = QuestionAnsweringPipeline(provider, translation_pipeline=BrokenTranslator())
    response = ask(pipeline, selected_language="ha")
    assert response.outcome == "answered"
    assert response.statements[0].translation is None
    assert "translation_unavailable" in [c.key for c in response.caveats]


# --- logging, correlation, secrets ------------------------------------------


def test_logs_are_structured_correlated_and_redacted(caplog):
    caplog.set_level(logging.DEBUG)
    script = Script(503, understanding(), model_answer())
    pipeline, _ = gemini(script)
    response = ask(pipeline, correlation_id="req-42")
    assert response.diagnostics.correlation_id == "req-42"
    records = [r for r in caplog.records if r.name == "app.modules.ai.qa"]
    events = [r.getMessage() for r in records]
    assert "qa.prepare" in events and "qa.answer" in events and "qa.provider.retry" in events
    answer = next(r for r in records if r.getMessage() == "qa.answer")
    assert answer.qa["correlation_id"] == "req-42" and answer.qa["status"] == "answered"
    everything = " ".join(
        f"{r.getMessage()} {r.args} {getattr(r, 'qa', '')}" for r in caplog.records
    )
    for private in (SECRET, Q_TIME, EXCERPT, STATEMENT, "private provider error body"):
        assert private not in everything
    # The secret never travels anywhere but the auth header.
    assert all(SECRET not in r.content.decode() for r in script.requests)
    assert all(r.headers["x-goog-api-key"] == SECRET for r in script.requests)


def test_correlation_id_is_validated():
    with pytest.raises(ValidationError):
        question(correlation_id="bad id with spaces\n")


# --- audit trail ------------------------------------------------------------


def test_diagnostics_record_full_provenance():
    script = Script(understanding(), model_answer())
    pipeline, _ = gemini(script)
    response = ask(pipeline, evidence=[unreviewed(), official()])
    d = response.diagnostics
    assert d.model_versions == ["resolved-model-v1"]
    assert d.total_tokens == 70 and d.provider_attempts == 2
    assert d.understand_prompt_version == "qa-understand-v2"
    assert d.answer_prompt_version == "qa-answer-v8"
    assert d.evidence_supplied == [unreviewed().evidence_id, INEC]
    assert d.evidence_sent_to_model == [INEC]
    assert d.evidence_withheld_unreviewed == [unreviewed().evidence_id]
    sent = json.loads(script.requests[1].content)["contents"][0]["parts"][0]["text"]
    assert "Model draft" not in sent


# --- hostile evidence and output --------------------------------------------


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "ftp://x/y", "https://"])
def test_unsafe_source_urls_are_rejected(url):
    with pytest.raises(ValidationError):
        official(url=url)


def test_control_characters_in_evidence_are_rejected():
    with pytest.raises(ValidationError):
        official(excerpt="Polling\x00 opens.")


def test_markup_in_generated_text_is_rejected():
    script = Script(
        understanding(),
        model_answer(statements=[{"text": "<script>x</script> Polling units in Kano open at 8:30.",
                                  "source_ids": ["S1"]}]),
    )
    pipeline, _ = gemini(script)
    response = ask(pipeline)
    assert response.outcome == "unavailable" and "UNSAFE_TEXT" in response.diagnostics.codes


def test_uncertain_answer_is_worded_for_users():
    pipeline, _ = gemini(Script(understanding(), model_answer(uncertain=True)))
    response = ask(pipeline)
    assert "may not fully answer this" in response.display_text
    assert response.display_recommendation == "show_with_caveats"


def test_provider_reply_metadata_is_optional():
    reply = ProviderReply(value=1)
    assert reply.attempts == 1 and reply.usage is None


def test_evidence_contract_is_frozen():
    item = official()
    with pytest.raises(ValidationError):
        item.excerpt = "changed"
    assert isinstance(item, QAEvidence)


def test_a_reworded_voting_step_is_replaced_by_the_whole_source_list():
    from app.modules.ai.tests.test_source_steps import LIVE, PAGE, STEPS

    script = Script(
        understanding(entities=[], search_queries_en=["voting steps"]),
        model_answer(outcome="partially_answered",
                     statements=[{"text": text, "source_ids": ["S1"]} for text in LIVE]),
    )
    evidence = official(excerpt=PAGE, steps=STEPS)
    response = ask(gemini(script)[0], [evidence], text="What are the steps to vote at a polling unit?")
    shown = [s.text.text for s in response.statements]
    assert shown == [LIVE[0], *STEPS]
    assert not any("on the ballot box" in text for text in shown)
    assert response.outcome == "answered"
    assert all(s.source_ids == [evidence.evidence_id] for s in response.statements)


@pytest.mark.parametrize("text,asks", [
    ("Where can I pick up my voter card?", False),
    ("How do I collect my PVC?", False),
    ("Where is the INEC headquarters?", False),
    ("What is the INEC phone number?", False),
    ("Where is my polling unit?", True),
])
def test_collecting_a_card_gets_the_general_answer_first(text, asks):
    script = Script(understanding(intent="polling_location", entities=[], search_queries_en=["card"],
                                  ambiguities=[{"kind": "location", "span": None}]))
    plan = gemini(script)[0].prepare(question(text=text))
    assert (plan.status == "needs_clarification") is asks


@pytest.mark.parametrize("text,outcome", [
    ("What are the steps to vote at a polling unit?", "answered"),
    ("How do I vote without a PVC?", "insufficient_evidence"),
])
def test_the_model_gets_every_step_and_cannot_hide_the_approved_list(text, outcome):
    from app.modules.ai.tests.test_source_steps import PAGE, STEPS

    script = Script(understanding(entities=[], search_queries_en=["voting steps"]),
                    model_answer(outcome="insufficient_evidence", statements=[]))
    cut = official(excerpt=PAGE[: PAGE.index("6 & 7")], steps=STEPS)  # as sent live: no last step
    response = ask(gemini(script)[0], [cut], text=text)
    assert "drop it into the designated ballot box" in script.requests[-1].content.decode()
    assert response.outcome == outcome
    assert [s.text.text for s in response.statements] == (list(STEPS) if outcome == "answered" else [])


def test_many_copied_sentences_are_not_rejected():
    from app.modules.ai.tests.test_source_steps import STEPS

    sentences = [part for step in STEPS for part in step.split(". ")]
    assert len(sentences) > 6
    script = Script(understanding(entities=[], search_queries_en=["lost card"]),
                    model_answer(outcome="partially_answered",
                                 statements=[{"text": text, "source_ids": ["S1"]} for text in sentences]))
    response = ask(gemini(script)[0], [official(excerpt=" ".join(STEPS), steps=STEPS)], text="How do I vote if I lost my PVC?")
    assert [s.text.text for s in response.statements] == list(STEPS)


@pytest.mark.parametrize("link,outcome", [
    ("https://cvr.inecnigeria.org", "answered"),
    ("https://cvr.inecnigeria.org.evil.example", "unavailable"),
    ("https://cvr.inecnigeria.org/login", "unavailable"),
    ("http://cvr.inecnigeria.org", "unavailable"),
])
def test_a_link_is_allowed_only_exactly_as_the_cited_official_page_prints_it(link, outcome):
    page = "Visit the INEC Voter Registration Portal https://cvr.inecnigeria.org. Select Get Downloadable PVC."
    script = Script(understanding(entities=[], search_queries_en=["lost card"]), model_answer(
        statements=[{"text": f"Visit the INEC Voter Registration Portal {link}.", "source_ids": ["S1"]}]))
    response = ask(gemini(script)[0], [official(excerpt=page)], text="How do I vote if I lost my PVC?")
    assert response.outcome == outcome


def test_a_link_printed_only_by_another_source_is_still_rejected():
    from uuid import UUID

    script = Script(understanding(entities=[], search_queries_en=["card"]), model_answer(
        statements=[{"text": "Visit https://cvr.inecnigeria.org.", "source_ids": ["S1"]}]))
    other = official(eid=UUID(int=99), excerpt="Portal: https://cvr.inecnigeria.org")
    assert ask(gemini(script)[0], [official(), other]).outcome == "unavailable"


@pytest.mark.parametrize("text,kind,asks", [
    ("How do I vote on election day?", "scope", False),
    ("How do I vote on election day?", "date", False),
    ("What are the steps to vote at a polling unit?", "location", False),
    ("Who won the election?", "scope", True),
])
def test_asking_how_to_vote_needs_no_clarification(text, kind, asks):
    span = "election" if kind == "scope" else "election day" if kind == "date" else None
    script = Script(understanding(entities=[], search_queries_en=["vote"], ambiguities=[{"kind": kind, "span": span}]))
    plan = gemini(script)[0].prepare(question(text=text))
    assert (plan.status == "needs_clarification") is asks


# --- voting steps when every model is down ---------------------------------


def steps_page(**changes):
    from app.modules.ai.tests.test_source_steps import PAGE, STEPS

    return official(excerpt=PAGE, steps=STEPS, **changes)


@pytest.mark.parametrize("script", [
    [503, 503, 503],  # down from the start
    [understanding(entities=[], search_queries_en=["vote"]), 503, 503, 503],  # down while answering
    [understanding(entities=[], search_queries_en=["vote"]), {"not": "an answer"}],
])
def test_the_voting_steps_are_shown_when_the_models_fail(script):
    from app.modules.ai.tests.test_source_steps import STEPS

    pipeline, _ = gemini(Script(*script))
    response = ask(pipeline, [steps_page()], text="How do I vote?", selected_language=None)
    assert response.outcome == "answered" and response.original_language == "en"
    assert [s.text.text for s in response.statements] == list(STEPS)
    assert [s.evidence_id for s in response.sources] == [INEC]
    assert response.diagnostics.codes  # the failure stays visible to reviewers


def test_no_model_is_called_again_once_none_could_read_the_question():
    script = Script(503, 503, 503)
    pipeline, _ = gemini(script)
    plan = pipeline.prepare(question(text="how to vote"))
    calls = len(script.requests)
    assert plan.without_ai and plan.status == "ready"
    pipeline.answer(plan, [steps_page()])
    assert len(script.requests) == calls


@pytest.mark.parametrize("text,evidence", [
    ("How do I vote if I lost my PVC?", "steps"),  # the list does not answer this
    ("When is the election?", "steps"),
    ("How do I vote?", "no list"), ("How do I vote?", "other list"),
    ("How do I vote?", "replaced"), ("How do I vote?", "report"), ("How do I vote?", "unreviewed"),
])
def test_without_a_model_nothing_else_is_answered(text, evidence):
    other = ("Open the portal.", "Select your PVC.", "Print it and take it to your polling unit.")
    supplied = {"steps": steps_page, "no list": official, "other list": lambda: official(steps=other),
                "replaced": lambda: steps_page(superseded=True),
                "report": lambda: steps_page(kind="published_report", review_status="published",
                                             report_label="SUPPORTED"),
                "unreviewed": unreviewed}[evidence]()
    response = ask(gemini(Script(503, 503, 503))[0], [supplied], text=text)
    assert response.outcome != "answered" and response.statements == []


def test_an_unconfirmed_transcript_is_never_answered_without_a_model():
    plan = gemini(Script(503, 503, 503))[0].prepare(
        question(text="How do I vote?", entered_by="voice", transcript_confirmed=False))
    assert plan.status == "unavailable" and not plan.without_ai


# --- how long until an election ----------------------------------------------


@pytest.mark.parametrize("text,said,expected", [
    ("How many days until the presidential election?", "The presidential election is on January 16, 2027.",
     "That is 29 days from today, 18 December 2026."),
    ("How long is it to the governorship election?", "It is on 19 December 2026.",
     "That is 1 day from today, 18 December 2026."),
    ("How many days left before the general election?", "It is on 18 December 2026.", "That is today."),
    ("When is the presidential election?", "The presidential election is on January 16, 2027.", None),
    ("How many days until the election?", "The election was on 1 March 2026.", None),
    ("How many days until the election?", "One is on 16 January 2027 and one is on 6 February 2027.", None),
])
def test_days_left_are_counted_in_code(text, said, expected):
    from datetime import datetime, timezone

    script = Script(understanding(entities=[], search_queries_en=["election date"]),
                    model_answer(statements=[{"text": said, "source_ids": ["S1"]}]))
    # 23:30 UTC on 17 December is already 18 December in Nigeria.
    response = ask(gemini(script)[0], [official(excerpt=said)], text=text,
                   asked_at=datetime(2026, 12, 17, 23, 30, tzinfo=timezone.utc))
    shown = [s.text.text for s in response.statements]
    assert shown == [said, *([expected] if expected else [])]


@pytest.mark.parametrize("kind,span,text,asks", [
    ("location", "Abuja", "Where do I collect my PVC in Abuja?", False),
    ("location", "House of Assembly", "When is the House of Assembly election?", False),
    ("scope", None, "When was the bye-election in Kano?", False),
    ("location", "the town", "When was the election in the town?", True),
    ("location", "Kano", "Where is my polling unit in Kano?", True),
])
def test_clear_places_and_contests_are_not_questioned(kind, span, text, asks):
    intent = "polling_location" if "polling unit" in text else "election_schedule"
    script = Script(understanding(intent=intent, entities=[], search_queries_en=["x"],
                                  ambiguities=[{"kind": kind, "span": span}]))
    plan = gemini(script)[0].prepare(question(text=text))
    assert (plan.status == "needs_clarification") is asks


# --- Senate and House of Representatives dates --------------------------------


@pytest.mark.parametrize("text,bare", [
    ("When is the senatorial election?", True), ("When is the senate election coming up?", True),
    ("When is the House of Representatives election?", True), ("When is the House of Reps election in 2027?", True),
    ("What date is the Senate and House of Representatives election?", True),
    ("How many days until the senate election?", True),
    ("When is the senatorial election in Lagos?", False), ("When is the Kano Central senatorial election?", False),
    ("Who won the senate election?", False), ("When was the senatorial bye-election?", False),
    ("When is the House of Assembly election?", False), ("When is the senate sitting?", False),
])
def test_only_the_bare_date_question_uses_the_national_assembly_entry(text, bare):
    from app.modules.ai.chambers import asks_chamber_date

    assert asks_chamber_date(text) is bare


# --- contact details ----------------------------------------------------------


def test_a_garbled_phone_number_is_replaced_by_the_sources_list():
    from app.modules.ai.tests.test_contact_details import CONTACT, LIST

    script = Script(understanding(entities=[], search_queries_en=["INEC phone"]), model_answer(statements=[
        {"text": "The contact numbers are +234 908 444 4333 and +234 905 085 8629.", "source_ids": ["S1"]},
        {"text": "You can also dial 4632 0700 (CALL-INEC).", "source_ids": ["S1"]},
        {"text": "You can write to iccc@inec.gov.ng.", "source_ids": ["S1"]},
    ]))
    response = ask(gemini(script)[0], [official(excerpt=CONTACT)], text="What is the INEC phone number?")
    assert [s.text.text for s in response.statements] == [LIST, "You can write to iccc@inec.gov.ng."]


def test_a_changed_email_address_is_rejected():
    from app.modules.ai.tests.test_contact_details import CONTACT

    script = Script(understanding(entities=[], search_queries_en=["INEC email"]), model_answer(
        statements=[{"text": "You can write to help@inec.gov.ng.", "source_ids": ["S1"]}]))
    response = ask(gemini(script)[0], [official(excerpt=CONTACT)], text="What is the INEC email?")
    assert response.outcome == "unavailable" and "FABRICATED_SOURCE_REFERENCE" in response.diagnostics.codes


@pytest.mark.parametrize("text,kind,span,asks", [
    ("When is the governorship election?", "location", None, False),
    ("When is the governorship election?", "location", "governorship election", False),
    ("When is the governorship election?", "date", None, False),
    ("What date is the House of Assembly election?", "scope", None, False),
    ("When is the local government election?", "location", None, True),
    ("When is the governorship election in the new area?", "location", "the new area", True),
    ("Who won the governorship election?", "location", None, True),
])
def test_a_national_election_date_needs_no_place(text, kind, span, asks):
    script = Script(understanding(intent="election_schedule", entities=[], search_queries_en=["election date"],
                                  ambiguities=[{"kind": kind, "span": span}]))
    plan = gemini(script)[0].prepare(question(text=text))
    assert (plan.status == "needs_clarification") is asks


@pytest.mark.parametrize("text,asks", [
    ("Who won the 2027 presidential election?", False),
    ("What are the presidential election results?", False),
    ("Who won the presidential election in my state?", True),
    ("What was the presidential result at the polling unit?", True),
    ("Who won the governorship election?", True),
])
def test_a_presidential_result_needs_no_place(text, asks):
    script = Script(understanding(intent="results", topics=["results"], entities=[], search_queries_en=["result"],
                                  ambiguities=[{"kind": "location", "span": None}]))
    plan = gemini(script)[0].prepare(question(text=text))
    assert (plan.status == "needs_clarification") is asks


PRESENT = "All voters must be physically present and verified through the BVAS device."


@pytest.mark.parametrize("statement,outcome", [
    (PRESENT, "partially_answered"),
    ("You must be physically present and verified through the BVAS device.", "partially_answered"),
    ("The rumour is verified.", "unavailable"),
    ("This claim was verified through INEC records.", "unavailable"),
    ("It is true that voters are verified through the BVAS device.", "unavailable"),
])
def test_verified_is_allowed_only_as_the_source_uses_it(statement, outcome):
    from app.modules.ai.tests.test_source_steps import PAGE

    script = Script(understanding(entities=[], search_queries_en=["voter verification"]),
                    model_answer(outcome="partially_answered",
                                 statements=[{"text": statement, "source_ids": ["S1"]}]))
    response = ask(gemini(script)[0], [official(excerpt=PAGE)], text="Must I be present to vote?")
    assert response.outcome == outcome
    assert [s.text.text for s in response.statements] == ([statement] if outcome != "unavailable" else [])


@pytest.mark.parametrize("reply", [
    model_answer(outcome="insufficient_evidence", statements=[]),
    model_answer(statements=[{"text": "It is false that you can vote online.", "source_ids": ["S1"]}]),
])
def test_online_voting_falls_back_to_where_the_source_says_to_vote(reply):
    from app.modules.ai.tests.test_source_steps import PAGE, STEPS

    script = Script(understanding(entities=[], search_queries_en=["online voting"]), reply)
    response = ask(gemini(script)[0], [official(excerpt=PAGE, steps=STEPS)], text="Can I vote online?")
    assert response.outcome == "partially_answered"
    assert [s.text.text for s in response.statements] == [STEPS[0]]


@pytest.mark.parametrize("text,plain", [
    ("Who won the 2027 presidential election?", True), ("who won the presidential election in 2027", True),
    ("Who is the winner of the 2027 presidential election?", True),
    ("Did Musa Bello win the 2027 presidential election?", False),
    ("What was the result of the presidential election?", False),
    ("Who will win the 2027 presidential election?", False),
    ("Who won the presidential election in Kano?", False), ("Who won the APC presidential primary?", False),
    ("Who won the 2027 governorship election?", False), ("How are presidential election results collated?", False),
])
def test_only_the_plain_who_won_question_gets_the_date(text, plain):
    from app.modules.ai.awaited_result import asks_who_won

    assert asks_who_won(text) is plain
