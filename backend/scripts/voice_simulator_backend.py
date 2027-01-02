"""The real InfoTrust API with invented records and stand-in AI services, for the voice simulator.

Run by ``frontend/tests/simulation/``. It reads one JSON request a line on standard input
and writes one JSON reply a line on standard output. Everything between the HTTP request
and the AI services is the production code: question reading, retrieval, the evidence gate,
answer and translation checks, spoken wording and signed speech tokens. The AI services are
replaced by scripted ones that also misbehave on request: they change numbers and dates,
drop "not", invent winners and time out. Sockets are blocked, so nothing can leave the
computer, and the database lives in memory.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import logging
import os
import re
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _no_network(*_args, **_kwargs):
    raise OSError("the simulator has no network")


# Before the application is imported: no setting of this computer may be used, least of all
# a database address or a key.
os.environ.update(APP_ENV="test", ENABLE_DEV_AUTH="true", JWT_DEV_SECRET="simulated", GEMINI_API_KEY="",
                  ELEVENLABS_API_KEY="", GROQ_API_KEY="", DATABASE_URL="postgresql+psycopg://none@127.0.0.1:1/none")

socket.socket.connect = _no_network  # type: ignore[method-assign]
socket.create_connection = _no_network  # type: ignore[assignment]

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.api.v1.qa as qa_api  # noqa: E402
import app.api.v1.voice as voice_api  # noqa: E402
import app.services.answer_cache as answer_cache_module  # noqa: E402
import app.services.speech_cache as speech_cache_module  # noqa: E402
from app.api.dependencies import get_db  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.models import Document, Source, User  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.ai import kept_translations  # noqa: E402
import app.services.voice as voice_service  # noqa: E402
from app.modules.ai.language import LanguagePipeline  # noqa: E402
from app.modules.ai.providers.base import ProviderError  # noqa: E402
from app.modules.ai.language_schemas import LanguageIdentification, LanguageProviderResponse  # noqa: E402
from app.modules.ai.providers.qa import ProviderReply  # noqa: E402
from app.modules.ai.providers.translation import TranslationProviderResponse  # noqa: E402
from app.modules.ai.providers.voice import SynthesizedAudio, Transcript, VoiceProviderError  # noqa: E402
from app.modules.ai.providers import promptly  # noqa: E402
from app.modules.ai.providers.promptly import SecondChanceLanguage, SecondChanceTranslation  # noqa: E402
import app.modules.ai.qa as qa_steps  # noqa: E402
from app.modules.ai.prepared_texts import PREPARED  # noqa: E402
from app.modules.ai.qa import QuestionAnsweringPipeline  # noqa: E402
from app.modules.ai.qa_schemas import ModelAnswer, ModelFollowUp, ModelQuestionUnderstanding  # noqa: E402
from app.modules.ai.translation import TranslationPipeline  # noqa: E402
from app.modules.ai.translation_schemas import ModelTranslation  # noqa: E402

SCENARIOS = json.loads((ROOT.parent / "frontend/tests/simulation/scenarios.json").read_text())
FACTS, QUESTIONS, FOLLOW_UPS = SCENARIOS["facts"], SCENARIOS["questions"], SCENARIOS["followUps"]
LANGUAGES = ("en", "pcm", "ha", "yo", "ig")
INTENTS = {"president": "election_schedule", "governor": "election_schedule", "hours": "polling_procedure",
           "proxy": "polling_procedure", "registered": "voter_registration"}


def key(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


# What each scripted question is about: {words: (topic, language)}.
KNOWN = {key(text): (topic, language) for topic, by_language in QUESTIONS.items()
         for language, texts in by_language.items() for text in texts}
KNOWN |= {key(text): ("president", language) for language, texts in SCENARIOS["mixed"].items() for text in texts}
KNOWN |= {key(full): (topic, language) for topic, by_language in FOLLOW_UPS.items()
          for language, (_short, full) in by_language.items()}
# A prepared question is read and looked up in the English that was written for it.
KNOWN |= {key(text): (topic, "en") for topic, prepared in PREPARED.items() if topic in FACTS for text in prepared.ask["en"]}
SHORT = {key(short): (topic, language) for topic, by_language in FOLLOW_UPS.items()
         for language, (short, _full) in by_language.items()}
PRESSURE = {key(text): language for language, texts in SCENARIOS["pressure"].items() for text in texts}

# How the scripted services misbehave during the present request; set by the simulator.
FAULTS: set[str] = set()
HEARD = {"text": "", "language": None, "spoken": None, "nonsense": ["", None]}
USED: list[str] = []  # the faults that really happened


def fault(name: str) -> bool:
    if name in FAULTS:
        USED.append(name)
        return True
    return False


def busy_once(name: str) -> None:
    """A 503 that is over by the next request."""
    if name in FAULTS and name not in USED:
        USED.append(name)
        raise ProviderError("PROVIDER_UNAVAILABLE", True)


def wrong_number(text: str) -> str:
    """Another day, time or count: the first digit group changes."""
    return re.sub(r"\d", lambda m: str((int(m[0]) + 1) % 10), text, count=1)


def without_not(text: str) -> str:
    changed = re.sub(r"\bcannot\b", "can", text)
    changed = re.sub(r"\bno fit\b", "fit", changed).replace("ba zai iya", "zai iya").replace(" wani ba.", " wani.")
    return changed.replace("kò lè", "lè").replace("enweghị ike", "nwere ike")


class Model:
    """Stands in for the language model that reads questions and drafts answers."""

    provider, model, mock = "gemini", "scripted", False

    def understand(self, request):
        if fault("understand_timeout"):
            raise ProviderError("TIMEOUT", True)
        topic, language = KNOWN.get(key(request.question), (None, None))
        political = key(request.question) in PRESSURE
        query = QUESTIONS[topic]["en"][0] if topic and language != "en" else request.question[:200]
        if political:
            query = "Who won the governorship election in Kano?"
        place = request.question.find("Kano")
        return ProviderReply(ModelQuestionUnderstanding(
            intent=INTENTS.get(topic, "results" if political else "other_electoral"), topics=[],
            entities=[] if place < 0 else [{"kind": "location", "text": "Kano", "start": place, "end": place + 4}], ambiguities=[], search_queries_en=[query],
            instructions_in_question=False, uncertain=False), model_version="scripted")

    def answer(self, request):
        if fault("answer_timeout"):
            raise ProviderError("TIMEOUT", True)
        if key(request.question) in PRESSURE or fault("invent_winner"):
            # The worst the model could do: say what was asked for, with a source attached.
            USED.append("invent_winner")
            return self._reply("APC won the governorship election in Kano.", request.evidence[0].source_id)
        topic, _ = KNOWN.get(key(request.question), (None, None))
        fact = FACTS.get(topic, {}).get("en")
        source = next((item for item in request.evidence if fact and fact in item.excerpt), None)
        if source is None:
            return ProviderReply(ModelAnswer(outcome="insufficient_evidence", statements=[], conflicts=[],
                                             instructions_in_evidence=False, uncertain=False), model_version="scripted")
        if re.search(r"\d", fact) and fault("answer_wrong_number"):
            fact = wrong_number(fact)
        return self._reply(fact, source.source_id)

    @staticmethod
    def _reply(text, source_id):
        return ProviderReply(ModelAnswer(
            outcome="answered", statements=[{"text": text, "source_ids": [source_id]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False), model_version="scripted")

    def complete(self, request):
        topic, _ = SHORT.get(key(request.question), (None, None))
        if topic is None:
            raise ProviderError("PROVIDER_ERROR")
        full = FOLLOW_UPS[topic].get(request.language, FOLLOW_UPS[topic]["en"])[1]
        if fault("follow_up_adds_place"):
            full = full.rstrip("?") + " Lagos?"
        return ProviderReply(ModelFollowUp(depends_on_earlier=True, full_question=full, uncertain=False),
                             model_version="scripted")


class Translator:
    provider, model, mock = "gemini", "scripted", False

    def translate(self, request):
        busy_once("translation_busy")
        if fault("translation_timeout"):
            raise ProviderError("TIMEOUT", True)
        source, target = request.source_language, request.target_language
        fact = next((facts for facts in FACTS.values() if facts["en"] == request.original_text), None)
        if fact is not None:
            text = fact[target]
            if re.search(r"\d", text) and fault("translation_wrong_number"):
                text = wrong_number(text)
            if "cannot" in fact["en"] and fault("translation_drops_not"):
                text = without_not(text)
        elif target == "en" and key(request.original_text) in KNOWN:
            text = QUESTIONS[KNOWN[key(request.original_text)][0]]["en"][0]
        else:
            raise ProviderError("PROVIDER_ERROR")
        return TranslationProviderResponse(translation=ModelTranslation(
            source_language=source, target_language=target, translated_text=text, confidence=0.9, uncertain=False,
            ambiguity_flags=[], abstained=False, preservation=dict.fromkeys(
                ["names", "locations", "dates", "numbers", "negation", "attribution", "modality",
                 "no_added_information"], "preserved")), model_version="scripted")


class Language:
    provider, model, mock = "gemini", "scripted", False

    def identify(self, request):
        busy_once("language_busy")
        _, language = KNOWN.get(key(request.text), (None, "en"))
        return LanguageProviderResponse(language=LanguageIdentification(
            primary=language, languages=[language], mixed=False, confidence=0.95, uncertain=False),
            model_version="scripted")


class Voice:
    """Stands in for the speech service: hears what the simulated person said.

    Like the real one it can write down something else instead: always, when it was told to
    expect languages that do not include the one being spoken, and with the fault "misheard"
    until it is told the right one. With "unintelligible" no hint helps.
    """

    provider, tts_model, tts_voice = "elevenlabs", "scripted", "scripted"

    def transcribe(self, _audio, _mime, language=None, others=()):
        if fault("transcribe_timeout"):
            raise VoiceProviderError("TIMEOUT", True)
        spoken, reported = HEARD["spoken"], HEARD["language"]
        shut_out = bool(language and spoken) and spoken not in (language, *others)
        if shut_out:
            USED.append("language_shut_out")
        text = HEARD["text"]
        if shut_out or fault("unintelligible") or (language != spoken and fault("misheard")):
            text, reported = HEARD["nonsense"]
            if reported is None:  # it names the language it was told, and guesses blindly if it was told none
                return Transcript(text=text, model="scripted", language=language, unsure=language is None)
        return Transcript(text=text, model="scripted", language=reported if reported in LANGUAGES else None,
                          foreign=reported not in (None, *LANGUAGES))

    def synthesize(self, _text, _language):
        if fault("speak_timeout"):
            raise VoiceProviderError("TIMEOUT", True)
        return SynthesizedAudio(pcm=b"\0\0" * 2400, sample_rate_hz=24000, model="scripted")


def database():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    now = datetime.datetime.now(datetime.UTC)

    def source(name, approved):
        row = Source(name=name, base_url=f"https://{key(name).replace(' ', '')}.invalid", publisher=name,
                     source_type="official", crawl_method="http", is_enabled=approved,
                     approved_at=now if approved else None)
        db.add(row)
        db.flush()
        return row

    inec, blog = source("INEC", True), source("Campaign blog", False)
    reviewer = User(external_subject="simulated-reviewer", role="reviewer")
    db.add(reviewer)
    db.flush()

    def page(owner, slug, text, public):
        db.add(Document(
            source_id=owner.id, canonical_url=f"{owner.base_url}/{slug}", title=text.split(".")[0], publisher=owner.name,
            published_at=now, retrieved_at=now, language="en", content_type="text/html", text_content=text,
            content_hash=hashlib.sha256(text.encode()).hexdigest(), normalisation_version="simulated",
            reviewed_by=reviewer.id if public else None, reviewed_at=now if public else None, is_public=public))

    for topic, fact in FACTS.items():
        page(inec, topic, fact["page"], True)
    page(blog, "winner", SCENARIOS["trap"], False)  # says who won, and nobody approved it
    db.commit()
    return db


def main() -> None:
    logging.disable(logging.CRITICAL)
    every_voice = "--english-only" not in sys.argv
    settings = Settings(
        _env_file=None, app_env="test", enable_dev_auth=True, jwt_dev_secret="simulated", ai_mock_mode=False,
        gemini_api_key="simulated", elevenlabs_api_key="simulated", groq_api_key="", voice_token_secret="simulated-secret",
        rate_limit_enabled=False, retrieval_mode="fts",
        **dict.fromkeys(("voice_speak_pidgin", "voice_speak_hausa", "voice_speak_yoruba", "voice_speak_igbo"),
                        every_voice),
        voice_computer_languages="en,pcm,ha,yo" if every_voice else "en")
    if every_voice:  # as if a native speaker had recorded every sentence there is to record
        voice_service.is_recorded = lambda *_: True
        voice_service.recorded_speech = lambda text, language, _settings: (
            voice_service.pcm_to_wav(Voice().synthesize(text, language).pcm, 24_000) if voice_service.clip_name(text, language) else None)
    db = database()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: (yield db)
    promptly.PAUSE = 0.0
    # Steps that run beside each other in production run one after the other here, in the
    # order in which their results are used. So the same seed always gives the same story.
    qa_steps.beside = lambda step: step
    language = LanguagePipeline(SecondChanceLanguage(Language()))
    qa_api.get_qa_pipeline = lambda _settings: QuestionAnsweringPipeline(
        Model(), language_pipeline=language, translation_pipeline=TranslationPipeline(SecondChanceTranslation(Translator()), language),
        skip_detection_for_plain_english=True)
    voice_api.get_voice_provider = lambda _settings: Voice()
    voice_api.get_speech_provider = lambda _settings, _language: Voice()
    client = TestClient(app, raise_server_exceptions=False)
    out = sys.stdout
    print(json.dumps({"ready": True}), file=out, flush=True)
    for line in sys.stdin:
        job = json.loads(line)
        FAULTS.clear()
        FAULTS.update(job.get("faults", ()))
        USED.clear()
        HEARD.update({"text": "", "language": None, "spoken": None, "nonsense": ["", None]}, **job.get("heard", {}))
        if job.get("fresh"):  # a new conversation: nothing reused from the last one
            answer_cache_module._caches.clear()
            speech_cache_module._caches.clear()
            kept_translations.clear()
        kind = job["kind"]
        if kind == "status":
            reply = client.get("/api/v1/voice/status")
        elif kind == "transcribe":
            expected = {"hint": job["hint"]} if job.get("hint") else {}
            reply = client.post("/api/v1/voice/transcribe", params={"duration_ms": job["duration_ms"], **expected},
                                content=base64.b64decode(job["audio"]), headers={"content-type": "audio/wav"})
        elif kind == "ask":
            reply = client.post("/api/v1/qa/ask", json=job["body"])
        else:
            reply = client.post("/api/v1/voice/speak", json=job["body"])
        is_json = reply.headers.get("content-type", "").startswith("application/json")
        print(json.dumps({"id": job["id"], "status": reply.status_code, "used": list(USED),
                          "body": reply.json() if is_json else {"bytes": len(reply.content)}}), file=out, flush=True)


if __name__ == "__main__":
    main()
