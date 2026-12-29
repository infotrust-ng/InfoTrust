"""A small paid comparison: does it help to tell the speech services the language?

    python scripts/voice_comparison.py                 # counts the calls and the cost; sends nothing
    python scripts/voice_comparison.py --rehearse --keep FOLDER    # everything that --run does, with scripted services
    python scripts/voice_comparison.py --run --max-usd 0.50 --max-calls 60 --keep FOLDER
    ... --rest-of EARLIER_FOLDER       # only what a comparison that was stopped had not done yet
    ... --v4 ha yo                     # also the questions spoken by eleven_v4, in the languages named here
    python scripts/voice_comparison.py --prepared      # instead of all this: the five prepared questions (see below)

In the trial of 2026-12-27 spoken Hausa was partly misheard, and Yoruba came back as Dutch and as Hebrew. That can be the
voice that spoke, or the service that listened. So, in this order:

1. the trial's two Hausa and two Yoruba questions are listened to in three ways: Scribe without a hint, Scribe with the
   hint that the app sends now, and Gemini;
2. the two Hausa questions are spoken again with ``language_code``, and listened to in the same three ways. ElevenLabs
   refused that setting for Yoruba on 2026-12-27, which stopped the first run, so Yoruba keeps the trial's recordings;
3. two people change the language in the middle of a conversation: Hausa to Yoruba, and Yoruba to English;
4. one answer in each language with a date and a "not" is translated, checked, spoken and listened to;
5. with ``--v4``, the questions are spoken once more by eleven_v4 with ``language_code``, and listened to by Scribe with
   the hint. InfoTrust does not use this model. Name only languages that ElevenLabs' models list (``GET /v1/models``,
   free) gives for eleven_v4: a language that it refuses stops everything that is left;
6. Gemini gets one recording in the small format that the app sends (Opus), which is not on Google's list. A refusal
   stops everything, so until then Gemini gets WAV.

With ``--prepared``, only the five prepared questions are tried, in Pidgin, Hausa, Yoruba and Igbo: each is spoken, listened to
once by Scribe with the hint, and given to the matching of the app. The result is one of "answers", "asks: did you mean",
"usual answer" (none of the five: the app looks the question up as usual, or asks to repeat) and "WRONG QUESTION". Two questions
with a "not" that are none of the five are listened to as well, and must match nothing. The trial's recordings of the first
question are used again. If a service refuses a language, that is written down and the rest goes on; a rejected key, the
plan, the bill or a limit still stops everything. No answer is made and eleven_v4 is not used: 38 calls.

What matters least is last, in case a limit is reached. All that is said about keys, money, records and the folder in
``voice_conversations.py`` holds here too. The limits cannot be set above 60 calls and $0.50. No person is recorded. A
good score does NOT mean that a language is right: that is for native speakers, who get ``what_to_listen_to.txt``.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import logging
import socket
import time
import wave
from pathlib import Path
from uuid import uuid4

import httpx

import voice_conversations as part_c
from voice_conversations import DATA, LANGUAGES, NETWORK, REAL, ROOT, Scripted, alike, as_uploaded, changed, report, save, say, sim
from voice_spending import Meter

from app.modules.ai.providers.voice import VoiceProviderError
from app.modules.ai.translation_schemas import TranslationRequest
from app.modules.ai.prepared_texts import PREPARED
from app.modules.ai.question_match import NIGERIAN, match_question
from app.modules.ai.spoken_language import read_language
from app.services.voice import VOICE_LANGUAGES, build_voice_provider, pcm_to_wav

MOST_CALLS, MOST_USD = 60, 0.50
TRIAL = Path("~/infotrust-voice/trial")
ASK, FACTS = DATA["questions"], DATA["facts"]
# The trial's recordings, with what the computer voice was given to say.
OLD = [("ha", "date", "ha-01-1-question.wav", ASK["president"]["ha"][0]), ("ha", "not", "ha-02-1-question.wav", ASK["proxy"]["ha"][-1]),
       ("yo", "date", "yo-01-1-question.wav", ASK["president"]["yo"][0]), ("yo", "not", "yo-02-1-question.wav", ASK["proxy"]["yo"][-1])]
# The first prepared question is what the trial asked first, word for word. A test checks that.
OLD_PREPARED = {code: f"{code}-01-1-question.wav" for code in NIGERIAN}
ENGLISH = ("en-01-1-question.wav", ASK["president"]["en"][0])
ANSWER = f"{FACTS['president']['en']} {FACTS['proxy']['en']}"
WAYS = ("Scribe, no hint", "Scribe, hint", "Gemini")
V4 = "eleven_v4"
COLUMNS = ("part", "language", "about", "audio", "way", "said", "heard", "heard as", "service said", "match", "changed", "seconds", "file",
           "the app", "problem")


def seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as reader:
        return reader.getnframes() / reader.getframerate()


class Rehearsal(Scripted):
    """The scripted translator knows single sentences only."""

    @staticmethod
    def think(step: str, text: str) -> str:
        if step == "ModelTranslation" and (asked := json.loads(text))["original_text"] == ANSWER:
            code = asked["target_language"]
            first = json.loads(Scripted.think(step, json.dumps(asked | {"original_text": FACTS["president"]["en"]})))
            return json.dumps(first | {"translated_text": f"{FACTS['president'][code]} {FACTS['proxy'][code]}"})
        return Scripted.think(step, text)


class Comparison:
    def __init__(self, setup, meter: Meter, old: Path, keep: Path | None, earlier: Path | None = None, v4: tuple[str, ...] = ()):
        self.meter, self.old, self.keep, self.earlier, self.v4 = meter, old, keep, earlier, v4
        self.key = setup.elevenlabs_api_key
        self.rows: list[dict] = []
        self.client, self.translation, self.voice = part_c.application(setup, meter)
        only_gemini = setup.model_copy(update={"elevenlabs_api_key": ""})
        self.gemini = build_voice_provider(only_gemini)
        self.gemini.transport = meter
        self.scribe = self.voice(None)

    def row(self, **values) -> dict:
        self.rows.append(dict.fromkeys(COLUMNS, "") | values)
        return self.rows[-1]

    def refusal(self) -> str:
        """The service's own words, if the last request was refused."""
        last = self.meter.calls[-1] if self.meter.calls else None
        return f" ({last.returned[:200]})" if last and isinstance(last.status, int) and 400 <= last.status < 500 else ""

    def write(self, name: str, wav: bytes) -> str:
        if self.keep:
            (self.keep / name).write_bytes(wav)
        return name

    def listen(self, wav: bytes, said: str, language: str, way: str, **about) -> dict:
        """One request, and what came of it. Nothing is tried again, so that the ways can be compared."""
        row = self.row(said=said, language=language, way=way, **about)
        body, mime = (wav, "audio/wav") if way == "Gemini" else as_uploaded(wav)
        Scripted.hears, self.meter.audio_seconds = said, seconds(wav)
        others = tuple(code for code in VOICE_LANGUAGES if code != language)
        started = time.perf_counter()
        try:
            if way.startswith("Gemini"):
                result = self.gemini.transcribe(body, mime)
            elif way == "Scribe, hint":
                result = self.scribe.transcribe(body, mime, language, others)
            else:
                result = self.scribe.transcribe(body, mime)
        except VoiceProviderError as error:
            row["problem"] = f"listening failed: {error.code}{self.refusal()}"
            return row
        row["seconds"] = f"{time.perf_counter() - started:.2f}"
        reported = "" if way.startswith("Gemini") else self.meter.calls[-1].returned
        try:
            words = json.loads(reported)
            row["service said"] = f"{words.get('language_code')} {words.get('language_probability') or 0:.0%}"
        except ValueError:
            pass
        row |= {"heard": result.text, "heard as": read_language(result.text, result.language)[0] or "",
                "match": f"{alike(said, result.text):.0%}", "changed": changed(said, result.text)}
        return row

    def speak(self, text: str, language: str, name: str, **about) -> bytes | None:
        try:
            audio = self.voice(None, language).synthesize(text, language)
        except VoiceProviderError as error:
            self.row(language=language, said=text, problem=f"speaking failed: {error.code}{self.refusal()}", **about)
            return None
        wav = pcm_to_wav(audio.pcm, audio.sample_rate_hz)
        self.write(name, wav)
        return wav

    def speak_with_v4(self, text: str, language: str) -> bytes:
        """The only address that ElevenLabs documents for this model takes a dialogue; this one has one line."""
        with httpx.Client(transport=self.meter, timeout=60) as client:
            reply = client.post("https://api.elevenlabs.io/v1/text-to-dialogue", params={"output_format": "pcm_24000"},
                                headers={"xi-api-key": self.key}, json={
                                    "model_id": V4, "language_code": language,
                                    "inputs": [{"text": text, "voice_id": self.scribe.voice_id}]})
        if reply.status_code != 200 or not reply.content or len(reply.content) % 2:
            raise VoiceProviderError("MALFORMED_RESPONSE" if reply.status_code == 200 else "PROVIDER_UNAVAILABLE")
        return pcm_to_wav(reply.content, 24_000)

    # --- the parts ------------------------------------------------------------------------------

    def questions(self, which: str, recordings: list[tuple]) -> None:
        # The hint first: whether Scribe takes a list of languages has never been tried.
        for way in ("Scribe, hint", "Scribe, no hint", "Gemini"):
            for language, about, name, said, wav in recordings:
                if self.meter.stopped:
                    return
                self.listen(wav, said, language, way, part="question", about=about, audio=which, file=name)

    def run(self) -> None:
        def recording(name: str) -> bytes:
            return (self.old / name).read_bytes()

        if self.earlier is None:
            self.questions("old", [(code, about, name, said, recording(name)) for code, about, name, said in OLD])
        new = []
        for code, about, _, said in OLD:
            if self.meter.stopped:
                return
            if code != "ha":
                continue
            name = f"new-{code}-{about}-question.wav"
            if self.earlier and (self.earlier / name).is_file():
                wav = (self.earlier / name).read_bytes()
                self.write(name, wav)
            else:
                wav = self.speak(said, code, name, part="question", about=about, audio="new", file=name)
            if wav:
                new.append((code, about, name, said, wav))
        self.questions("new", new)
        self.switches((OLD[2][3], recording(OLD[2][2])), (ENGLISH[1], recording(ENGLISH[0])))
        self.answers()
        self.newest_model()
        if not self.meter.stopped:
            self.listen(recording(ENGLISH[0]), ENGLISH[1], "en", "Gemini, Opus", part="format", about="date", audio="old", file=ENGLISH[0])

    def newest_model(self) -> None:
        for code, about, _, said in OLD:
            if code not in self.v4 or self.meter.stopped:
                continue
            name = f"v4-{code}-{about}-question.wav"
            row = {"part": "question", "about": about, "audio": "v4", "file": name}
            try:
                wav = self.speak_with_v4(said, code)
            except (VoiceProviderError, httpx.HTTPError) as error:
                self.row(language=code, said=said, problem=f"speaking failed: {getattr(error, 'code', type(error).__name__)}", **row)
                continue
            self.write(name, wav)
            self.listen(wav, said, code, "Scribe, hint", **row)

    def switches(self, yoruba: tuple[str, bytes], english: tuple[str, bytes]) -> None:
        """The first question is only listened to, above. Its language is the one the app expects next."""
        for first, second, topic, turn in (("ha", "yo", "president", yoruba), ("yo", "en", "president", english)):
            if self.meter.stopped:
                return
            sim.answer_cache_module._caches.clear()
            said, wav = turn
            row = dict.fromkeys(part_c.COLUMNS, "") | {"problem": ""}
            name = f"switch-{first}-to-{second}"
            say({"kind": "switch", "say": said, "language": second, "topic": topic}, row, [{"question": ASK["proxy"][first][-1]}],
                name, self.client, lambda *_, wav=wav: wav, self.meter, self.keep, expected=first)
            problems = [row["problem"]]
            if row["heard"] and row["heard as"] != second:
                problems.append(f"DID NOT SWITCH: heard as {row['heard as'] or 'none of the five'}")
            elif row["answer"] and row["answered in"] != second:
                problems.append(f"answered in {row['answered in']}")
            self.row(part="switch", language=second, about=f"{LANGUAGES[first]} to {LANGUAGES[second]}", way="the app", said=said,
                     heard=row["heard"], match=row["match"], changed=row["changed when heard"], file=f"{name}-answer.wav",
                     problem="; ".join(filter(None, problems)), **{
                         "heard as": row["heard as"], "seconds": " + ".join(filter(None, (
                             row["seconds to hear"], row["seconds to answer"], row["seconds to speak"])))})
            if row["answer"]:
                self.row(part="answer after the switch", language=row["answered in"], about=topic, said=row["answer"],
                         file=f"{name}-answer.wav")

    def answers(self) -> None:
        spoken = []
        for code in LANGUAGES:
            if self.meter.stopped:
                return
            text, about = ANSWER, {"part": "answer", "about": "date and not"}
            if code != "en":
                result = self.translation.run(TranslationRequest(
                    content_id=uuid4(), original_text=ANSWER, source_language="en", target_language=code, protected_spans=["16 January 2027"]))
                if result.translated_text is None or result.preservation_failures:
                    self.row(language=code, said=result.translated_text or "", problem="translation refused: "
                             + (", ".join(result.preservation_failures) or "no text") + "; the app would answer in English", **about)
                    continue
                text = result.translated_text
            name = f"answer-{code}.wav"
            if wav := self.speak(text, code, name, file=name, **about):
                spoken.append((code, text, name, wav))
        for code, text, name, wav in spoken:
            if self.meter.stopped:
                return
            self.listen(wav, text, code, "Scribe, hint", part="answer", about="date and not", audio="new", file=name)


class Prepared(Comparison):
    """The five prepared questions, as the app hears them."""

    def run(self) -> None:
        for name in PREPARED:
            for code in NIGERIAN:
                if self.meter.stopped:
                    return
                said, file = PREPARED[name].ask[code][0], f"prepared-{name}-{code}.wav"
                about = {"part": "prepared", "about": name}
                if name == "president":
                    file = OLD_PREPARED[code]
                    wav = (self.old / file).read_bytes()
                else:
                    wav = self.speak(said, code, file, audio="new", file=file, **about)
                if wav:
                    self.hear(wav, said, code, name, audio="old" if name == "president" else "new", file=file, **about)
        for code, about, file, said in OLD:
            if about == "not" and not self.meter.stopped:
                self.hear((self.old / file).read_bytes(), said, code, None, part="prepared", about="none of the five", audio="old", file=file)

    def hear(self, wav: bytes, said: str, code: str, name: str | None, **about) -> None:
        row = self.listen(wav, said, code, "Scribe, hint", **about)
        if row["problem"]:
            return
        # As in the app: what reads as clear English is an English question, and unclear words keep the language of the conversation.
        match = match_question(row["heard"], row["heard as"] or code)
        row["the app"] = ("usual answer" if match is None else "WRONG QUESTION: " + match.name if match.name != name
                          else "answers" if match.exact else "asks: did you mean")


def prepared_summary(rows: list[dict]) -> None:
    print("\nThe five prepared questions, spoken by a computer voice:")
    for code in NIGERIAN:
        mine = [row for row in rows if row["language"] == code and row["way"] and row["about"] != "none of the five"]
        counts = {what: sum(row["the app"].startswith(what) for row in mine) for what in ("answers", "asks", "usual", "WRONG")}
        print(f"  {LANGUAGES[code]:<8}" + ", ".join(f"{what} {count}" for what, count in counts.items()) + f"  (of {len(mine)})")
    for row in rows:
        if not row["way"]:
            print(f"  {row['language']}, {row['about']}: {row['problem']}")
        elif row["the app"] != "answers":
            print(f"  {row['language']}, {row['about']}: said “{row['said']}”, heard “{row['heard']}” ({row['heard as'] or 'no language'}): "
                  f"{row['the app'] or row['problem']}")


def summary(rows: list[dict]) -> None:
    asked = [row for row in rows if row["part"] == "question" and row["way"]]
    print("\nWords heard right, and the language they were taken for:")
    print(f"  {'':<22}" + "".join(f"{way:<22}" for way in WAYS))
    for code, about, *_ in OLD:
        for audio in ("old", "new", "v4"):
            cells = {row["way"]: f"{row['match'] or '-':>4} {row['heard as'] or 'none':<5}{'!' if row['changed'] or row['problem'] else ''}"
                     for row in asked if (row["language"], row["about"], row["audio"]) == (code, about, audio)}
            print(f"  {LANGUAGES[code] + ', ' + about + ', ' + audio:<22}" + "".join(f"{cells.get(way, 'not done'):<22}" for way in WAYS))
    for row in rows:
        if row["part"] in ("switch", "answer", "format") and (row["way"] or row["problem"]):
            about = {"switch": row["about"], "answer": LANGUAGES[row["language"]], "format": "Opus to Gemini"}[row["part"]]
            print(f"  {row['part']}, {about}: heard {row['match'] or '-'}"
                  + (f"; {row['changed']}" if row["changed"] else "") + (f"; {row['problem']}" if row["problem"] else ""))


def listening_list(rows: list[dict], old: Path, keep: Path) -> None:
    lines = ["Every voice is a computer voice. Please note for each: is it the right language, is every word right, is the date right,",
             "is the 'not' there?", ""]
    seen = {}
    for row in rows:
        folder = old if row["audio"] == "old" else keep
        if row["file"] and row["part"] != "switch" and (folder / row["file"]).exists():
            seen.setdefault(str(folder / row["file"]), (LANGUAGES.get(row["language"], row["language"]), row["said"]))
    lines += [f"{path}\n    {language}: {said}" for path, (language, said) in seen.items()]
    (keep / "what_to_listen_to.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", action="store_true", help="really make the calls: real keys, real money")
    parser.add_argument("--rehearse", action="store_true", help="do all that --run does, but with scripted services")
    parser.add_argument("--max-usd", type=float, default=MOST_USD, help="never spend more than this")
    parser.add_argument("--max-calls", type=int, default=MOST_CALLS, help="never make more calls than this")
    parser.add_argument("--old", type=Path, default=TRIAL, help="the folder of the trial; it is only read")
    parser.add_argument("--rest-of", type=Path, help="the folder of a comparison that was stopped; it is only read, and nothing in it is done again")
    parser.add_argument("--v4", nargs="+", choices=("ha", "yo"), default=[], help="languages that the models list gives for eleven_v4")
    parser.add_argument("--prepared", action="store_true", help="only the five prepared questions, in the four Nigerian languages")
    parser.add_argument("--keep", type=Path, help="new folder outside the repository for the audio and the results")
    args = parser.parse_args()
    if not 0 < args.max_usd <= MOST_USD or not 0 < args.max_calls <= MOST_CALLS:
        parser.error(f"at most {MOST_CALLS} calls and ${MOST_USD:.2f}")
    if args.run and args.rehearse:
        parser.error("--run or --rehearse, not both")
    old = args.old.expanduser().resolve()
    if args.prepared and (args.rest_of or args.v4):
        parser.error("--prepared goes with neither --rest-of nor --v4")
    needed = (*OLD_PREPARED.values(), *(item[2] for item in OLD)) if args.prepared else (*(item[2] for item in OLD), ENGLISH[0])
    if missing := [name for name in needed if not (old / name).is_file()]:
        parser.error(f"not found in {old}: {', '.join(missing)}")
    earlier = args.rest_of and args.rest_of.expanduser().resolve()
    if earlier and not (earlier / "results.csv").is_file():
        parser.error(f"no results.csv in {earlier}")
    kind = Prepared if args.prepared else Comparison
    scripted = REAL.model_copy(update={"gemini_api_key": "x", "elevenlabs_api_key": "x"})
    if not (args.run or args.rehearse):
        for day in (datetime.date(2026, 12, 31), datetime.date(2027, 1, 1)):
            meter = Meter(Rehearsal(), today=day)
            sim.speech_cache_module._caches.clear()
            sim.kept_translations.clear()
            kind(scripted, meter, old, None, earlier, tuple(args.v4)).run()
            print(f"\n{'Until' if day.year == 2026 else 'From'} {day}:")
            report(meter)
        print("\nNothing was sent.")
        return 0
    if args.keep is None:
        parser.error("this needs --keep")
    keep = args.keep.expanduser().resolve()
    if keep.is_relative_to(ROOT.parent):
        parser.error("--keep must be outside the repository, so that no audio gets into it")
    if keep.exists() and any(keep.iterdir()):
        parser.error("--keep must be a new or empty folder, so that no earlier result is lost")
    if args.run and not (REAL.gemini_api_key.strip() and REAL.elevenlabs_api_key.strip()):
        parser.error("GEMINI_API_KEY and ELEVENLABS_API_KEY must both be set in backend/.env")
    keep.mkdir(parents=True, exist_ok=True)
    if args.run:
        socket.socket.connect, socket.create_connection = NETWORK
    meter = Meter(httpx.HTTPTransport() if args.run else Rehearsal(), max_calls=args.max_calls, max_usd=args.max_usd,
                  languages_may_be_refused=args.prepared)
    test = kind(REAL if args.run else scripted, meter, old, keep, earlier, tuple(args.v4))
    try:
        test.run()
    finally:
        save(test.rows, meter, keep)
        listening_list(test.rows, old, keep)
    (prepared_summary if args.prepared else summary)(test.rows)
    print()
    report(meter)
    if meter.stopped:
        print(f"STOPPED: {meter.stopped}. Nothing was sent after that.")
    return int(bool(meter.stopped))


if __name__ == "__main__":
    raise SystemExit(main())
