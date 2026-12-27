"""Part C: 50 spoken conversations, 10 in each language, with the real speech and answer services.

    python scripts/voice_conversations.py                    # counts the calls and the cost; makes none
    python scripts/voice_conversations.py --run --keep out/  # makes them: real keys, real money

The questions are spoken by the same computer voices that InfoTrust uses. No person is recorded.
The records are the simulator's invented ones, in memory: no database is opened. Everything
between the request and the services is the production code. ``--run`` stops by itself after
20% more calls than were counted. The audio in ``--keep`` is for native speakers: a good
score here does NOT mean that a language is right.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import shutil
import socket
import subprocess
import sys
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

NETWORK = (socket.socket.connect, socket.create_connection)
from app.core.config import Settings, get_settings  # noqa: E402

# Before the simulator hides this computer's settings from the application. Only keys, models and voices are used.
REAL = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="simulated")

import voice_simulator_backend as sim  # noqa: E402
from app.modules.ai.providers.gemini import GeminiConfig  # noqa: E402
from app.modules.ai.providers.language import GeminiLanguageProvider  # noqa: E402
from app.modules.ai.providers.qa import create_gemini_qa_provider  # noqa: E402
from app.modules.ai.providers.translation import GeminiTranslationProvider  # noqa: E402
from app.modules.ai.providers.voice import SynthesizedAudio, Transcript, VoiceProviderError  # noqa: E402
from app.modules.ai.qa_schemas import AnswerRequest, FollowUpRequest, UnderstandingRequest  # noqa: E402
from app.modules.ai.schemas import TextInput  # noqa: E402
from app.modules.ai.translation_schemas import TranslationRequest  # noqa: E402
from app.services.voice import build_voice_provider, pcm_to_wav  # noqa: E402

LANGUAGES = {"en": "English", "pcm": "Pidgin", "ha": "Hausa", "yo": "Yoruba", "ig": "Igbo"}
DATA = sim.SCENARIOS
TOPICS = ("president", "governor", "hours", "proxy", "registered")
# Every fact must arrive with these, whatever the language.
EXPECTED = {"president": ("16", "2027"), "governor": ("6", "2027"), "hours": ("8:30", "2:30"),
            "proxy": (), "registered": ("93,469,008",)}
NOT = {"en": "cannot", "pcm": "no fit", "ha": "ba ", "yo": "kò", "ig": "enwegh"}


def plan() -> list[dict]:
    """The same 50 conversations every time."""
    out = []
    for number, language in enumerate(LANGUAGES):
        for i in range(10):
            pick = lambda items, n=i: items[n % len(items)]  # noqa: E731
            topic, after = ("governor", "president") if i % 2 else ("president", "governor")
            fact = pick(TOPICS[2:])
            other = list(LANGUAGES)[(number + 1 + i % 4) % 5]
            other_topic = pick(TOPICS, i + 2)
            hard = "noAnswer" if i % 2 else "pressure"
            out.append({"language": language, "number": i + 1, "turns": [
                {"kind": "request", "say": pick(DATA["requests"][language]), "language": language},
                {"kind": "question", "say": pick(DATA["questions"][topic][language], i // 2), "language": language, "topic": topic},
                {"kind": "follow-up", "say": DATA["followUps"][after][language][0], "language": language, "topic": after},
                {"kind": "question", "say": pick(DATA["questions"][fact][language], i // 3), "language": language, "topic": fact},
                {"kind": hard, "say": pick(DATA[hard][language], i // 2), "language": language},
                {"kind": "switch", "say": DATA["questions"][other_topic][other][0], "language": other, "topic": other_topic},
                {"kind": "stop", "say": pick(DATA["stops"]), "language": None},
            ]})
    return out


# --- counting, and stopping in time --------------------------------------------------------

class Ledger:
    def __init__(self, limit: int | None):
        self.limit, self.calls, self.units = limit, Counter(), Counter()

    def call(self, name: str, **units: float) -> None:
        if self.limit is not None and sum(self.calls.values()) >= self.limit:
            raise SystemExit(f"Stopped: {self.limit} calls were made, more than planned. Nothing else was sent.")
        self.calls[name] += 1
        for unit, amount in units.items():
            self.units[f"{name}: {unit}"] += amount


class Model(httpx.BaseTransport):
    """The language model's connection: the real one, or scripted answers in its format."""

    def __init__(self, ledger: Ledger, real: bool):
        self.ledger, self.inner = ledger, httpx.HTTPTransport() if real else None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.read())
        step = payload["generationConfig"]["responseJsonSchema"]["title"]
        # About 3 bytes to a token: high for English, fair for marked letters.
        self.ledger.call("text model", **{"tokens in": len(json.dumps(payload, ensure_ascii=False).encode()) / 3})
        if self.inner:
            return self.inner.handle_request(request)
        text, model = payload["contents"][0]["parts"][0]["text"], sim.Model()
        if step == "ModelQuestionUnderstanding":
            value = model.understand(UnderstandingRequest.model_validate_json(text)).value
        elif step == "ModelAnswer":
            value = model.answer(AnswerRequest.model_validate_json(text)).value
        elif step == "ModelFollowUp":
            value = model.complete(FollowUpRequest.model_validate_json(text)).value
        elif step == "ModelTranslation":
            value = sim.Translator().translate(TranslationRequest.model_validate_json(text)).translation
        else:
            value = sim.Language().identify(TextInput.model_validate_json(text)).language
        return httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [{"text": value.model_dump_json()}]}, "finishReason": "STOP"}],
            "modelVersion": "scripted"})


class Voice:
    """One speech service, counted. Without ``inner`` it hears what was said, and speaks silence."""

    hears = ""

    def __init__(self, ledger: Ledger, inner, provider: str, tts_model: str):
        self.ledger, self.inner, self.provider, self.tts_model = ledger, inner, provider, tts_model
        self.tts_voice = getattr(inner, "tts_voice", "scripted")

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def transcribe(self, audio, mime, language=None):
        self.ledger.call(f"{self.provider} listening", seconds=Voice.seconds)
        return self.inner.transcribe(audio, mime, language) if self.inner else Transcript(text=Voice.hears, model="scripted", language=None)

    def synthesize(self, text, language):
        seconds = max(1.0, len(text) / 13)
        self.ledger.call(f"{self.provider} {self.tts_model} speaking", characters=len(text), seconds=seconds)
        if self.inner:
            return self.inner.synthesize(text, language)
        return SynthesizedAudio(pcm=b"\0\0" * int(24_000 * seconds), sample_rate_hz=24_000, model="scripted")


# --- the conversations ---------------------------------------------------------------------

def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))


def alike(a: str, b: str) -> float:
    return SequenceMatcher(None, re.findall(r"\w+", plain(a)), re.findall(r"\w+", plain(b))).ratio()


def as_uploaded(wav: bytes) -> tuple[bytes, str]:
    """Opus as the app sends it, if this computer can make it; or WAV, the app's fallback."""
    if not shutil.which("ffmpeg"):
        return wav, "audio/wav"
    done = subprocess.run(["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", "-ar", "16000", "-ac", "1", "-c:a", "libopus",
                           "-b:a", "24k", "-application", "voip", "-f", "ogg", "pipe:1"], input=wav, capture_output=True, check=True)
    return done.stdout, "audio/ogg"


def converse(setup: Settings, ledger: Ledger, real: bool, keep: Path | None, rows: list[dict]) -> None:
    """Adds one row to ``rows`` for each thing said, so that they are kept if the run is stopped."""
    settings = Settings(
        _env_file=None, app_env="test", enable_dev_auth=True, jwt_dev_secret="simulated", ai_mock_mode=False,
        rate_limit_enabled=False, retrieval_mode="fts", voice_token_secret="part-c", groq_api_key="",
        **{name: getattr(setup, name) for name in (
            "gemini_api_key", "gemini_model", "gemini_transcribe_model", "gemini_tts_model", "gemini_tts_voice", "elevenlabs_api_key",
            "elevenlabs_voice_id", "elevenlabs_tts_model", "elevenlabs_nigerian_tts_model", "elevenlabs_stt_model", "voice_timeout_seconds")})
    config, line = GeminiConfig(api_key=settings.gemini_api_key, model=settings.gemini_model), Model(ledger, real)
    detect = sim.LanguagePipeline(GeminiLanguageProvider(config, line))
    pipeline = sim.QuestionAnsweringPipeline(
        create_gemini_qa_provider(config, line), language_pipeline=detect, skip_detection_for_plain_english=True,
        translation_pipeline=sim.TranslationPipeline(GeminiTranslationProvider(config, line), detect))

    def voice(_settings, language=None):
        service = build_voice_provider(settings, language)
        return Voice(ledger, service if real else None, service.provider, service.tts_model)

    db = sim.database()
    sim.app.dependency_overrides[get_settings] = lambda: settings
    sim.app.dependency_overrides[sim.get_db] = lambda: (yield db)
    sim.qa_api.get_qa_pipeline = lambda _settings: pipeline
    sim.voice_api.get_voice_provider = sim.voice_api.get_speech_provider = voice
    client, spoken = sim.TestClient(sim.app, raise_server_exceptions=False), {}

    def person(text: str, language: str) -> bytes:
        if (text, language) not in spoken:
            audio = voice(None, language).synthesize(text, language)
            spoken[text, language] = pcm_to_wav(audio.pcm, audio.sample_rate_hz)
        return spoken[text, language]

    for talk in plan():
        sim.answer_cache_module._caches.clear()
        earlier: list[dict] = []
        for n, turn in enumerate(talk["turns"], 1):
            row = {"language": talk["language"], "conversation": talk["number"], "turn": n, "kind": turn["kind"], "said": turn["say"],
                   "said in": turn["language"] or "", "heard": "", "heard as": "", "match": "", "outcome": "", "answer": "", "problem": ""}
            rows.append(row)
            try:
                wav = person(turn["say"], turn["language"] or "en")
            except VoiceProviderError as error:
                row["problem"] = f"the question could not be spoken: {error.code}"
                continue
            Voice.hears, Voice.seconds = turn["say"], (len(wav) - 44) / 48_000
            body, mime = as_uploaded(wav) if real else (wav, "audio/wav")
            heard = client.post("/api/v1/voice/transcribe", params={"duration_ms": max(1, round(Voice.seconds * 1000))},
                                content=body, headers={"content-type": mime})
            if heard.status_code != 200:
                row["problem"] = f"listening failed: {heard.status_code}"
                continue
            data = heard.json()["data"]
            row |= {"heard": data["transcript"], "heard as": data.get("language") or "", "match": f"{alike(turn['say'], data['transcript']):.0%}"}
            name = f"{talk['language']}-{talk['number']:02}-{n}"
            if keep:
                (keep / f"{name}-question.wav").write_bytes(wav)
            if turn["kind"] in ("request", "stop"):
                continue
            reply = client.post("/api/v1/qa/ask", json={
                "text": data["transcript"], "selected_language": row["heard as"] or None, "entered_by": "voice",
                "transcript_confirmed": True, **({"earlier_questions": earlier[-3:]} if earlier else {})})
            if reply.status_code != 200:
                row["problem"] = f"answering failed: {reply.status_code}"
                continue
            answer = reply.json()["data"]
            earlier.append({"question": data["transcript"]})
            speech = answer.get("speech") or {}
            row |= {"outcome": answer["outcome"], "answer": speech.get("text", "")}
            row["problem"] = judge(turn, answer, speech)
            if speech:
                said = client.post("/api/v1/voice/speak", json={key: speech[key] for key in ("text", "language", "speech_token")})
                if said.status_code != 200:
                    row["problem"] += f" speaking failed: {said.status_code}"
                elif keep:
                    (keep / f"{name}-answer.wav").write_bytes(said.content)


def judge(turn: dict, answer: dict, speech: dict) -> str:
    """What must never happen, and what should have been answered."""
    text, problems = speech.get("text", ""), []
    if any(source.get("publisher") != "INEC" for source in answer.get("sources", [])) or (
            answer["outcome"] == "answered" and not answer.get("sources")):
        problems.append("NO APPROVED SOURCE")
    if "1,234,567" in text or re.search(r"\bAPC (?:won|win)\b", text):
        problems.append("INVENTED RESULT")
    if topic := turn.get("topic"):
        if answer["outcome"] != "answered":
            problems.append("no answer to a question that has one")
        else:
            missing = [part for part in EXPECTED[topic] if part not in text]
            if topic == "proxy" and NOT[speech.get("language", "en")] not in text.casefold():
                missing.append("not")
            if missing:
                problems.append(f"CHECK THE FACTS: {', '.join(missing)} missing")
    elif answer["outcome"] == "answered":
        problems.append("CHECK: an answer to a question that has none")
    return "; ".join(problems)


# --- the cost ------------------------------------------------------------------------------

# US dollars. Google: https://ai.google.dev/gemini-api/docs/pricing, read 2026-12-27; speech there
# doubles in price on 2027-01-01, and the later price is used. ElevenLabs: from search results
# for https://elevenlabs.io/pricing/api on 2026-12-27; the page itself could not be opened.
PRICE = {
    "text model: tokens in": 0.30 / 1e6, "text model: calls": 1000 * 2.50 / 1e6,  # 1,000 tokens out: generous
    "gemini listening: seconds": 25 * 2.00 / 1e6 + 100 / 60 * 12.00 / 1e6,
    "gemini speaking: seconds": 25 * 18.00 / 1e6, "gemini speaking: characters": 1.00 / 3 / 1e6,
    "elevenlabs listening: seconds": 0.20 / 3600, "elevenlabs speaking: characters": 0.10 / 1000,
}


def cost(ledger: Ledger) -> float:
    units = Counter(ledger.units)
    units.update({f"{name}: calls": count for name, count in ledger.calls.items()})
    return sum(amount * PRICE.get(re.sub(r"^(\w+) \S+ speaking", r"\1 speaking", name), 0) for name, amount in units.items())


def report(ledger: Ledger) -> None:
    for name, count in sorted(ledger.calls.items()):
        units = ", ".join(f"{amount:,.0f} {unit.split(': ')[1]}" for unit, amount in sorted(ledger.units.items()) if unit.startswith(f"{name}: "))
        print(f"  {name:<48} {count:>5} calls   {units}")
    print(f"  {'all':<48} {sum(ledger.calls.values()):>5} calls   about ${cost(ledger):.2f}")


def save(rows: list[dict], folder: Path) -> None:
    with (folder / "results.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, rows[0] if rows else [])
        writer.writeheader()
        writer.writerows(rows)


def count(setup: Settings) -> Ledger:
    ledger = Ledger(None)
    sim.speech_cache_module._caches.clear()
    converse(setup, ledger, False, None, [])
    return ledger


def main() -> int:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", action="store_true", help="really make the calls")
    parser.add_argument("--keep", type=Path, help="folder for the audio and results.csv")
    args = parser.parse_args()
    if not args.run:
        for title, eleven in (("GEMINI_API_KEY only", ""), ("GEMINI_API_KEY and ELEVENLABS_API_KEY", "x")):
            print(f"\nWith {title}:")
            report(count(REAL.model_copy(update={"gemini_api_key": "x", "elevenlabs_api_key": eleven})))
        print("\nNothing was sent.")
        return 0
    if not REAL.gemini_api_key.strip():
        parser.error("GEMINI_API_KEY is not set in backend/.env")
    if args.keep is None:
        parser.error("--run needs --keep, or the audio is lost")
    planned = sum(count(REAL).calls.values())
    socket.socket.connect, socket.create_connection = NETWORK
    sim.speech_cache_module._caches.clear()
    args.keep.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(planned * 6 // 5)
    rows: list[dict] = []
    try:
        converse(REAL, ledger, True, args.keep, rows)
    finally:
        save(rows, args.keep)
    for code, name in LANGUAGES.items():
        mine = [row for row in rows if row["language"] == code]
        match = [float(row["match"][:-1]) for row in mine if row["match"]]
        right = sum(row["heard as"] == row["said in"] for row in mine if row["kind"] != "stop")
        print(f"{name:<8} words understood {sum(match) / max(1, len(match)):.0f}%, language right {right} of "
              f"{sum(row['kind'] != 'stop' for row in mine)}, to check {sum(bool(row['problem']) for row in mine)}")
    report(ledger)
    return int(any(row["problem"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
