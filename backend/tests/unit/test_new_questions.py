"""225 questions, asked in four sets that were each written before any of them was run.

The faults of the paid trial (2026-12-27) were fixed, then a new set was run once, what it
showed was fixed, and so on. First scores: 37 of 60, 44 of 55, 44 of 55 and 41 of 55. So of
wordings that nobody has tried yet, expect about one in four to be "not found". That is the
safe way to fail. Twice, in the second set, a page about opening hours came before the one
about voting for others; pages that speak of it now come first.

Each one has the words, what should happen, and what a model might well make of it: its English
search queries and the doubt it raises. They go through the real reading, search, evidence and
translation checks with invented pages. No service is called, so this says nothing about how
well a real model or speech service understands these sentences.

The wording is NOT NATIVE-REVIEWED. It is only ever read by these tests.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import qa
from app.core.config import Settings
from app.db.base import Base
from app.db.models import Document, Source, User
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.providers.translation import TranslationProviderResponse
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer, ModelQuestionUnderstanding
from app.modules.ai.translation import TranslationPipeline
from app.modules.ai.translation_schemas import ModelTranslation

HERE = Path(__file__).resolve()
FACTS = json.loads((HERE.parents[3] / "frontend/tests/simulation/scenarios.json").read_text())["facts"]
QUESTIONS = [(language, *row) for name in ("new_questions.json", "new_questions_2.json", "new_questions_3.json", "new_questions_4.json")
             for language, rows in json.loads((HERE.parent / name).read_text()).items() for row in rows]
INTENTS = {"president": "election_schedule", "governor": "election_schedule", "registered": "voter_registration"}


class Reader:
    """Reads each question as written in the file, and answers from the first source it is given."""

    provider, model, mock = "gemini", "scripted", False

    def __init__(self, want, english, kind, span):
        self.want, self.english, self.kind, self.span = want, english, kind, span

    def understand(self, request):
        intent = INTENTS.get(self.want, "election_schedule" if self.want.startswith("ask") else "polling_procedure")
        return ProviderReply(ModelQuestionUnderstanding(
            intent=intent, topics=[], entities=[], search_queries_en=self.english,
            ambiguities=[{"kind": self.kind, "span": self.span}] if self.kind else [],
            instructions_in_question=False, uncertain=False), model_version="scripted")

    def answer(self, request):
        first = request.evidence[0]
        said = next(fact["en"] for fact in FACTS.values() if fact["en"] in first.excerpt)
        return ProviderReply(ModelAnswer(
            outcome="answered", statements=[{"text": said, "source_ids": [first.source_id]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False), model_version="scripted")


class Translator:
    provider, model, mock = "gemini", "scripted", False

    def __init__(self, english):
        self.english = english

    def translate(self, request):
        to = request.target_language
        text = self.english[-1] if to == "en" else next(f[to] for f in FACTS.values() if f["en"] == request.original_text)
        kept = ModelTranslation.model_fields["preservation"].annotation.model_fields
        return TranslationProviderResponse(translation=ModelTranslation(
            source_language=request.source_language, target_language=to, translated_text=text, confidence=0.9,
            uncertain=False, abstained=False, ambiguity_flags=[], preservation=dict.fromkeys(kept, "preserved")),
            model_version="scripted")


@pytest.fixture(scope="module")
def pages():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        before = datetime.now(timezone.utc) - timedelta(hours=1)
        reviewer = User(external_subject="r", role="reviewer")
        source = Source(name="INEC", base_url="https://inec.example.invalid", source_type="official", publisher="INEC",
                        crawl_method="http", is_enabled=True, approved_at=before)
        db.add_all([reviewer, source])
        db.flush()
        for number, (topic, fact) in enumerate(FACTS.items()):
            db.add(Document(
                source_id=source.id, title=fact["page"].split(".")[0], text_content=fact["page"], language="en",
                content_hash=f"{number}" * 64, canonical_url=f"https://inec.example.invalid/{topic}", publisher="INEC",
                normalisation_version="t", retrieved_at=before, created_at=before, published_at=before,
                reviewed_by=reviewer.id, reviewed_at=before, is_public=True))
        db.commit()
        yield db
    engine.dispose()


# Not found although a page answers them. Strict, so that a fix cannot go unnoticed.
KNOWN_GAPS = {
    "What is the total number of people on the voter register?": "the page says INEC registered so many voters",
    "What day should I keep free to vote for a president?": "too many words that are not on the page",
}


@pytest.mark.parametrize("language,question,want,english,kind,span", [
    pytest.param(*row, marks=pytest.mark.xfail(strict=True, reason=KNOWN_GAPS[row[1]]) if row[1] in KNOWN_GAPS else ())
    for row in QUESTIONS], ids=lambda value: str(value)[:40])
def test_a_new_question(pages, monkeypatch, language, question, want, english, kind, span):
    pipeline = QuestionAnsweringPipeline(Reader(want, english, kind, span),
                                         translation_pipeline=TranslationPipeline(Translator(english)))
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda _settings: pipeline)
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", gemini_api_key="unused",
                        qa_trace_enabled=False, qa_answer_reuse_seconds=0)
    data = qa.answer_for_voice(pages, settings, question, language=language, correlation_id="c")["data"]
    if want.startswith("ask:"):
        assert data["outcome"] == "needs_clarification" and data["statements"] == []
        assert want[4:] in [item["kind"] for item in data["clarifications"]]
        return
    assert data["clarifications"] == [] and data["outcome"] == "answered", data["diagnostics"]["codes"]
    said, *more = data["statements"]
    assert not more or question.startswith("How soon")  # code adds how many days that is
    assert said["text"]["text"] == FACTS[want]["en"] and data["sources"]
    if language != "en":
        assert said["translation"]["text"] == FACTS[want][language]
