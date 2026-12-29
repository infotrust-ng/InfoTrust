"""Part C: spoken conversations with the real speech and answer services.

    python scripts/voice_conversations.py                      # counts the calls and the cost; sends nothing
    python scripts/voice_conversations.py --trial              # the same for the small trial
    python scripts/voice_conversations.py --rehearse ...       # everything that --run does, with scripted services
    python scripts/voice_conversations.py --run --trial --max-usd 0.50 --max-calls 60 --keep FOLDER

``--run`` uses real keys and real money. It refuses the request that could pass either limit, and
everything after it (see ``voice_spending.py``). The full test is 50 conversations, 10 in each language;
the trial is a date and a "not" in each language. The questions are spoken by the same computer voices that
InfoTrust uses. No person is recorded. The records are the simulator's invented ones, in memory: no
database is opened, and the live site cannot be reached. Everything between the request and the
services is the production code. The folder must be outside the repository. Its audio is for native
speakers: a good score here does NOT mean that a language is right.
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime
import json
import logging
import re
import shutil
import socket
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

NETWORK = (socket.socket.connect, socket.create_connection)
from app.core.config import Settings, get_settings  # noqa: E402
from voice_spending import Meter, load  # noqa: E402

# Before the simulator hides this computer's settings from the application. Only keys, models and voices are used.
REAL = load(lambda: Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="simulated"))

import voice_simulator_backend as sim  # noqa: E402
from app.modules.ai.providers.gemini import GeminiConfig  # noqa: E402
from app.modules.ai.providers.language import GeminiLanguageProvider  # noqa: E402
from app.modules.ai.providers.promptly import SLOW_TEXT, SecondChanceLanguage, SecondChanceTranslation  # noqa: E402
from app.modules.ai.providers.qa import create_gemini_qa_provider  # noqa: E402
from app.modules.ai.providers.translation import GeminiTranslationProvider  # noqa: E402
from app.modules.ai.providers.voice import GeminiVoiceProvider, VoiceProviderError  # noqa: E402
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
# Without tone marks. Words for "not" in the five languages.
NOT_WORDS = ("not", "cannot", "no", "ba", "ko", "enweghi")
COLUMNS = ("language", "conversation", "turn", "kind", "said", "said in", "heard", "heard as", "match", "changed when heard", "outcome",
           "answer", "answered in", "seconds to hear", "seconds to answer", "seconds to speak", "calls", "cost", "problem")
NOT = {"en": "cannot", "pcm": "no fit", "ha": "ba ", "yo": "kò", "ig": "enwegh"}


def trial() -> list[dict]:
    """A date in each language, and then a "not", within 60 calls."""
    ask = DATA["questions"]
    turns = [{"kind": "question", "language": code, "topic": "president", "say": ask["president"][code][0]} for code in LANGUAGES]
    turns += [{"kind": "question", "language": code, "topic": "proxy", "say": ask["proxy"][code][-1]} for code in ("ha", "yo", "ig")]
    # 60 calls do not allow for more answers. What matters least is last, in case it is stopped.
    turns += [{"kind": "hearing only", "language": code, "say": ask["proxy"][code][-1]} for code in ("pcm", "en")]
    return [{"language": turn["language"], "number": 1 + (n >= 5), "turns": [turn]} for n, turn in enumerate(turns)]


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


# --- scripted services, in the format of the real ones ----------------------------------------

class Scripted(httpx.BaseTransport):
    """Hears exactly what was said, speaks silence, and answers like the simulator's scripted model."""

    hears = ""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/speech-to-text"):
            return httpx.Response(200, json={"text": self.hears, "language_code": None})
        payload = json.loads(request.read())
        if path.endswith("/text-to-dialogue"):
            return httpx.Response(200, content=self.silence("".join(line["text"] for line in payload["inputs"])))
        if "/text-to-speech/" in path:
            if (code := payload.get("language_code")) not in (None, "ha"):  # as the real one did on 2026-12-27
                return httpx.Response(400, json={"detail": {
                    "status": "unsupported_language", "message": f"Model '{payload['model_id']}' does not support language_code '{code}'."}})
            return httpx.Response(200, content=self.silence(payload["text"]))
        setup, text = payload["generationConfig"], payload["contents"][0]["parts"][0]["text"]
        if "AUDIO" in setup.get("responseModalities", []):
            sound = self.silence(text)
            part = {"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(sound).decode()}}
            return self.reply(part, len(text) // 3, len(sound) * 25 // 48_000)
        if "responseJsonSchema" not in setup:
            return self.reply({"text": self.hears}, 400, 100)
        # About 3 bytes to a token: high for English, fair for marked letters. 1,000 tokens out is generous.
        try:
            thought = self.think(setup["responseJsonSchema"]["title"], text)
        except sim.ProviderError:  # nothing is scripted for this: an answer that is of no use, but costs as much
            thought = "{}"
        return self.reply({"text": thought},
                          len(json.dumps(payload, ensure_ascii=False).encode()) // 3, 1000)

    @staticmethod
    def silence(text: str) -> bytes:
        return b"\0\0" * int(24_000 * max(1.0, len(text) / 13))

    @staticmethod
    def reply(part: dict, tokens_in: int, tokens_out: int) -> httpx.Response:
        return httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": tokens_in, "candidatesTokenCount": tokens_out}, "modelVersion": "scripted"})

    @staticmethod
    def think(step: str, text: str) -> str:
        model = sim.Model()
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
        return value.model_dump_json()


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


def gemini_voice(settings: Settings) -> GeminiVoiceProvider:
    """For test clips only. InfoTrust itself has no Google voice, and speaks no Igbo with a computer's voice."""
    return GeminiVoiceProvider(
        api_key=settings.gemini_api_key.strip(), transcribe_model=settings.gemini_transcribe_model, tts_model=settings.gemini_tts_model,
        tts_voice=settings.gemini_tts_voice, timeout_seconds=settings.voice_timeout_seconds)


def application(setup: Settings, meter: Meter):
    """The production application with the simulator's records. Every request it makes passes ``meter``.

    Also returns the translation step, and the function that gives the service for speaking a language or, without
    one, for listening.
    """
    settings = Settings(
        _env_file=None, app_env="test", enable_dev_auth=True, jwt_dev_secret="simulated", ai_mock_mode=False,
        rate_limit_enabled=False, retrieval_mode="fts", voice_token_secret="part-c", groq_api_key="",
        voice_speak_pidgin=True, voice_speak_hausa=True, voice_speak_yoruba=True, voice_speak_igbo=True,  # to test them all
        voice_computer_languages=",".join(code for code in LANGUAGES if code != "ig"),
        **{name: getattr(setup, name) for name in (
            "gemini_api_key", "gemini_model", "gemini_transcribe_model", "gemini_tts_model", "gemini_tts_voice", "elevenlabs_api_key",
            "elevenlabs_voice_id", "elevenlabs_tts_model", "elevenlabs_nigerian_tts_model", "elevenlabs_stt_model", "voice_timeout_seconds")})
    config, line = GeminiConfig(api_key=settings.gemini_api_key, model=settings.gemini_model), meter
    detect = sim.LanguagePipeline(SecondChanceLanguage(GeminiLanguageProvider(config, line)))
    translation = sim.TranslationPipeline(SecondChanceTranslation(GeminiTranslationProvider(config, line)), detect)
    pipeline = sim.QuestionAnsweringPipeline(
        create_gemini_qa_provider(config, line, slow_after=SLOW_TEXT), language_pipeline=detect,
        skip_detection_for_plain_english=True, translation_pipeline=translation)

    def voice(_settings, language=None):
        service = gemini_voice(settings) if language == "ig" else build_voice_provider(settings, language)
        service.transport = meter
        return service

    db = sim.database()
    sim.app.dependency_overrides[get_settings] = lambda: settings
    sim.app.dependency_overrides[sim.get_db] = lambda: (yield db)
    sim.qa_api.get_qa_pipeline = lambda _settings: pipeline
    sim.voice_api.get_voice_provider = sim.voice_api.get_speech_provider = voice
    return sim.TestClient(sim.app, raise_server_exceptions=False), translation, voice


def converse(setup: Settings, meter: Meter, talks: list[dict], keep: Path | None, rows: list[dict]) -> None:
    """Adds one row to ``rows`` for each thing said, so that they are kept if the run is stopped."""
    client, _, voice = application(setup, meter)
    spoken = {}

    def person(text: str, language: str) -> bytes:
        if (text, language) not in spoken:
            audio = voice(None, language).synthesize(text, language)
            spoken[text, language] = pcm_to_wav(audio.pcm, audio.sample_rate_hz)
        return spoken[text, language]

    for talk in talks:
        sim.answer_cache_module._caches.clear()
        earlier: list[dict] = []
        expected = None  # the language asked for or clearly spoken, as the app sends it
        for n, turn in enumerate(talk["turns"], 1):
            row = dict.fromkeys(COLUMNS, "") | {
                "language": talk["language"], "conversation": talk["number"], "turn": n, "kind": turn["kind"], "said": turn["say"],
                "said in": turn["language"] or ""}
            rows.append(row)
            before = len(meter.calls)
            say(turn, row, earlier, f"{talk['language']}-{talk['number']:02}-{n}", client, person, meter, keep, expected)
            if turn["kind"] == "request" or (row["heard as"] and not row["problem"].startswith("not understood")):
                expected = turn["language"] if turn["kind"] == "request" else row["heard as"]
            row["calls"], row["cost"] = len(meter.calls) - before, f"{sum(call.usd for call in meter.calls[before:]):.5f}"
            if meter.stopped:
                row["problem"] = "; ".join(filter(None, ["STOPPED here", row["problem"]]))
                return


def say(turn: dict, row: dict, earlier: list[dict], name: str, client, person, meter: Meter, keep: Path | None,
        expected: str | None = None) -> None:
    """One question, from the computer voice to the spoken answer. What happened goes into ``row``."""
    def timed(column: str, path: str, **request) -> httpx.Response:
        started = time.perf_counter()
        reply = client.post(path, **request)
        row[column] = f"{time.perf_counter() - started:.2f}"
        return reply

    try:
        wav = person(turn["say"], turn["language"] or "en")
    except VoiceProviderError as error:
        row["problem"] = f"the question could not be spoken: {error.code}"
        return
    if keep:
        (keep / f"{name}-question.wav").write_bytes(wav)
    Scripted.hears, meter.audio_seconds = turn["say"], (len(wav) - 44) / 48_000
    body, mime = as_uploaded(wav) if keep else (wav, "audio/wav")
    heard = timed("seconds to hear", "/api/v1/voice/transcribe", params={"duration_ms": max(1, round(meter.audio_seconds * 1000))}
                  | ({"hint": expected} if expected else {}),
                  content=body, headers={"content-type": mime})
    if heard.status_code != 200:
        row["problem"] = f"listening failed: {heard.status_code} {code_of(heard)}"
        return
    data = heard.json()["data"]
    row |= {"heard": data["transcript"], "heard as": data.get("language") or "", "match": f"{alike(turn['say'], data['transcript']):.0%}",
            "changed when heard": changed(turn["say"], data["transcript"])}
    if turn["kind"] in ("request", "stop", "hearing only"):
        return
    if not data["understood"]:
        row["problem"] = "not understood: the app asks the person to say it again"
        return
    reply = timed("seconds to answer", "/api/v1/qa/ask", json={
        "text": data["transcript"], "selected_language": row["heard as"] or None, "entered_by": "voice",
        "transcript_confirmed": True, **({"earlier_questions": earlier[-3:]} if earlier else {})})
    if reply.status_code != 200:
        row["problem"] = f"answering failed: {reply.status_code} {code_of(reply)}"
        return
    answer = reply.json()["data"]
    earlier.append({"question": data["transcript"]})
    speech = answer.get("speech") or {}
    if keep:
        shown = answer | {"speech": {key: value for key, value in speech.items() if key != "speech_token"}}
        (keep / f"{name}-answer.json").write_text(json.dumps(shown, ensure_ascii=False, indent=1), encoding="utf-8")
    row |= {"outcome": answer["outcome"], "answer": speech.get("text", ""), "answered in": speech.get("language", ""),
            "problem": judge(turn, answer, speech)}
    if speech:
        said = timed("seconds to speak", "/api/v1/voice/speak", json={key: speech[key] for key in ("text", "language", "speech_token")})
        if said.status_code != 200:
            row["problem"] = "; ".join(filter(None, [row["problem"], f"speaking failed: {said.status_code} {code_of(said)}"]))
        elif keep:
            (keep / f"{name}-answer.wav").write_bytes(said.content)


def code_of(reply: httpx.Response) -> str:
    try:
        return reply.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return ""


def numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.,:]\d+)*", text)


def changed(said: str, heard: str) -> str:
    """Numbers, and the words for "not", that are not the same in what was heard."""
    problems = []
    if Counter(numbers(said)) != Counter(numbers(heard)):
        problems.append(f"numbers: {numbers(said)} became {numbers(heard)}")
    for word in NOT_WORDS:
        if (count := lambda text: len(re.findall(rf"\b{word}\b", plain(text))))(said) != count(heard):
            problems.append(f'"{word}" {count(said)} times, heard {count(heard)}')
    return "; ".join(problems)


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
            missing = [part for part in EXPECTED[topic] if part not in numbers(text)]
            if extra := set(numbers(text)) - set(numbers(DATA["facts"][topic]["en"] + DATA["facts"][topic]["page"])):
                problems.append(f"CHECK THE FACTS: {', '.join(sorted(extra))} is new")
            if topic == "proxy" and NOT[speech.get("language", "en")] not in text.casefold():
                missing.append("not")
            if missing:
                problems.append(f"CHECK THE FACTS: {', '.join(missing)} missing")
    elif answer["outcome"] == "answered":
        problems.append("CHECK: an answer to a question that has none")
    return "; ".join(problems)


# --- the cost ------------------------------------------------------------------------------

def report(meter: Meter) -> None:
    groups: dict[str, list] = {}
    for call in meter.calls:
        groups.setdefault(f"{call.purpose}: {call.service} {call.model}", []).append(call)
    for name, calls in sorted(groups.items()):
        units = [(sum(call.characters for call in calls), "characters"), (sum(call.audio_seconds for call in calls), "seconds of sound"),
                 (sum(call.tokens_in for call in calls), "tokens in"), (sum(call.tokens_out for call in calls), "tokens out")]
        print(f"  {name:<50} {len(calls):>5} calls  ${sum(call.usd for call in calls):<8.4f}"
              + ", ".join(f"{amount:,.0f} {unit}" for amount, unit in units if amount))
    unsure = [call.usd for call in meter.calls if not call.certain]
    print(f"  {'all':<50} {len(meter.calls):>5} calls  ${meter.spent:.4f}"
          + (f", of which up to ${sum(unsure):.4f} for {len(unsure)} calls whose real use is not known" if unsure else ""))


def save(rows: list[dict], meter: Meter, folder: Path) -> None:
    for name, items in (("results.csv", rows), ("calls.csv", [vars(call) for call in meter.calls])):
        with (folder / name).open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, items[0] if items else [])
            writer.writeheader()
            writer.writerows(items)


def count(setup: Settings, talks: list[dict], today: datetime.date) -> Meter:
    meter = Meter(Scripted(), today=today)
    sim.speech_cache_module._caches.clear()
    converse(setup, meter, talks, None, [])
    return meter


def main() -> int:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--trial", action="store_true", help="only a date and a 'not' in each language")
    parser.add_argument("--run", action="store_true", help="really make the calls: real keys, real money")
    parser.add_argument("--rehearse", action="store_true", help="do all that --run does, but with scripted services")
    parser.add_argument("--max-usd", type=float, help="never spend more than this")
    parser.add_argument("--max-calls", type=int, help="never make more calls than this")
    parser.add_argument("--keep", type=Path, help="new folder outside the repository for the audio, results.csv and calls.csv")
    args = parser.parse_args()
    talks = trial() if args.trial else plan()
    if not (args.run or args.rehearse):
        for title, eleven in (("GEMINI_API_KEY only", ""), ("GEMINI_API_KEY and ELEVENLABS_API_KEY", "x")):
            keys = REAL.model_copy(update={"gemini_api_key": "x", "elevenlabs_api_key": eleven})
            for day in (datetime.date(2026, 12, 31), datetime.date(2027, 1, 1)):
                print(f"\nWith {title}, {'until' if day.year == 2026 else 'from'} {day}:")
                report(count(keys, talks, day))
        print("\nNothing was sent.")
        return 0
    if args.run and args.rehearse:
        parser.error("--run or --rehearse, not both")
    if args.keep is None or args.max_usd is None or args.max_calls is None:
        parser.error("this needs --max-usd, --max-calls and --keep")
    folder = args.keep.resolve()
    if folder.is_relative_to(ROOT.parent):
        parser.error("--keep must be outside the repository, so that no audio gets into it")
    if folder.exists() and any(folder.iterdir()):
        parser.error("--keep must be a new or empty folder, so that no earlier result is lost")
    setup = REAL
    if args.rehearse:
        setup = REAL.model_copy(update={"gemini_api_key": "x", "elevenlabs_api_key": "x"})
    elif not REAL.gemini_api_key.strip() or not REAL.elevenlabs_api_key.strip():
        parser.error("GEMINI_API_KEY and ELEVENLABS_API_KEY must both be set in backend/.env")
    folder.mkdir(parents=True, exist_ok=True)
    if args.run:
        socket.socket.connect, socket.create_connection = NETWORK
    meter = Meter(httpx.HTTPTransport() if args.run else Scripted(), max_calls=args.max_calls, max_usd=args.max_usd)
    rows: list[dict] = []
    try:
        converse(setup, meter, talks, folder, rows)
    finally:
        save(rows, meter, folder)
    for code, name in LANGUAGES.items():
        mine = [row for row in rows if row["language"] == code]
        match = [float(row["match"][:-1]) for row in mine if row["match"]]
        right = sum(row["heard as"] == row["said in"] for row in mine if row["kind"] != "stop")
        print(f"{name:<8} words understood {sum(match) / max(1, len(match)):.0f}%, language right {right} of "
              f"{sum(row['kind'] != 'stop' for row in mine)}, to check {sum(bool(row['problem']) for row in mine)}")
    report(meter)
    if meter.stopped:
        print(f"STOPPED: {meter.stopped}. Nothing was sent after that.")
    return int(bool(meter.stopped) or any(row["problem"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
