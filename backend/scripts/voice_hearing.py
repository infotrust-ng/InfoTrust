"""How well a speech service hears the five prepared questions in Pidgin, Hausa, Yoruba and Igbo.

    python scripts/voice_hearing.py --recordings FOLDER --agreed 7 8 9      # counts the calls and the cost; sends nothing
    ... --rehearse --keep NEW_FOLDER       # everything that --run does, with a scripted service
    ... --run --keep NEW_FOLDER            # real key, real money
    ... --key-terms                        # tells ElevenLabs which election words to expect; costs a quarter more
    ... --against EARLIER_FOLDER           # shows an earlier result for the same files beside this one
    python scripts/voice_hearing.py --computer --spitch      # the private test of Spitch, in Hausa, Yoruba and Igbo

FOLDER holds the questions that native speakers recorded, named as in Docs/RECORDING_GUIDE.md with the speaker's number:
``ask-president.ha.7.m4a``. Only recordings of the speakers in ``--agreed`` are sent: those whose signed form says yes to
exactly this company. Every other file stays here, and is listed.

ElevenLabs hears them as it does in the app, with the language of the conversation as a hint, and the app's own matching
decides what comes of it:

    right          the right question, letter for letter: it is answered at once
    asked back     "Did you mean ...?" with the right question, or "ask me once more"
    WRONG MATCH    another of the five questions, asked back or answered
    another        none of the five: it is looked up as an ordinary question

``--computer`` uses the computer-made questions that ElevenLabs heard on 2026-12-29, and shows what it heard then. Nothing is
paid for twice. ElevenLabs itself spoke those in Hausa and Yoruba, which helps it; Google spoke the Igbo ones.

Spitch is switched off in the app, and this does not switch it on. It gets at most its free credit of $1.00, ElevenLabs at most
$0.25. A rejected key, a billing error or a limit stops everything. FOLDER and NEW_FOLDER must be outside the repository.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import httpx

from voice_comparison import OLD, OLD_PREPARED, seconds
from voice_conversations import LANGUAGES, NETWORK, REAL, ROOT, Scripted, as_uploaded, report
from voice_recordings import TYPES, Refused, as_wav
from voice_spending import Meter

from app.modules.ai.prepared_texts import PREPARED
from app.modules.ai.providers.spitch_voice import SPECIAL_WORDS, SpitchVoiceProvider
from app.modules.ai.providers.voice import VoiceProviderError
from app.modules.ai.question_match import NIGERIAN, match_question
from app.modules.ai.spoken_language import read_language, words_of
from app.services import voice as voice_service

MOST_USD = {"spitch": 1.00, "elevenlabs": 0.25}
EARLIER, TRIAL = Path("~/infotrust-voice/prepared-2026-12-29"), Path("~/infotrust-voice/trial")
SPITCH_TEST = ("ha", "yo", "ig")
RESULTS = ("right", "asked back", "WRONG MATCH", "another")
COLUMNS = ("service", "language", "about", "speaker", "said", "heard", "words right", "result", "seconds", "file", "problem")
# Fixed before the first run. With so few recordings, less than this is chance.
MORE_RIGHT, MORE_WORDS = 2, 0.10
_NAME = re.compile(r"ask-(?P<about>[a-z]+)\.(?P<language>[a-z]+)\.(?P<speaker>\d+)")


@dataclass(frozen=True)
class Clip:
    language: str
    about: str  # one of the five, or "none of the five"
    said: str
    speaker: str  # a number, or "computer"
    path: Path

    def sound(self) -> bytes:
        return self.path.read_bytes() if self.speaker == "computer" else as_wav(self.path)


def computer_clips(folder: Path, trial: Path) -> list[Clip]:
    """The questions that ElevenLabs has already heard, word for word."""
    found = [Clip(code, name, prepared.ask[code][0], "computer",
                  trial / OLD_PREPARED[code] if name == "president" else folder / f"prepared-{name}-{code}.wav")
             for code in SPITCH_TEST for name, prepared in PREPARED.items()]
    found += [Clip(code, "none of the five", said, "computer", trial / name) for code, about, name, said in OLD if about == "not"]
    if missing := [str(clip.path) for clip in found if not clip.path.is_file()]:
        raise Refused("not found: " + ", ".join(missing))
    return found


def recorded_clips(folder: Path, agreed: set[str]) -> tuple[list[Clip], list[str]]:
    """The recordings that may be sent, and the names of those that may not."""
    found, kept_back = [], []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in TYPES:
            continue
        name = _NAME.fullmatch(path.name[: -len(path.suffix)].lower())
        if name is None or name["about"] not in PREPARED or name["language"] not in NIGERIAN:
            raise Refused(f"{path.name}: the name must be like ask-president.ha.7.m4a. See Docs/RECORDING_GUIDE.md.")
        if name["speaker"] not in agreed:
            kept_back.append(path.name)
            continue
        found.append(Clip(name["language"], name["about"], PREPARED[name["about"]].ask[name["language"]][0], name["speaker"], path))
    return found, kept_back


def words_right(said: str, heard: str) -> float:
    """The share of the words said that were heard, in order, without tone marks."""
    a, b = words_of(said), words_of(heard)
    row = [0] * (len(b) + 1)
    for one in a:
        last = row[:]
        for k, other in enumerate(b, 1):
            row[k] = max(last[k - 1] + (one == other), last[k], row[k - 1])
    return row[-1] / max(len(a), 1)


def result_of(about: str, heard: str, language: str, understood: bool = True) -> str:
    if not understood or not heard.strip():
        return "asked back"
    match = match_question(heard, language)
    if match is None:
        return "another"
    if match.name != about:
        return "WRONG MATCH"
    return "right" if match.exact else "asked back"


def by_elevenlabs(setup, meter: Meter, clip: Clip, body: bytes, mime: str, length: float, key_terms: bool) -> tuple[str, str]:
    """As in the app: with the hint, and listened to once more if it makes no sense."""
    settings = setup.model_copy(update={"spitch_hears": "", "spitch_speaks": ""})
    provider = voice_service.build_voice_provider(settings)
    provider.transport = meter
    provider.key_terms = SPECIAL_WORDS[clip.language] if key_terms else ()
    heard = voice_service.transcribe(provider, body, mime, round(length * 1000), None, settings, hint=clip.language)
    language = heard.language if heard.language and heard.language_clear else clip.language
    return heard.transcript, result_of(clip.about, heard.transcript, language, heard.understood)


def by_spitch(setup, meter: Meter, clip: Clip, body: bytes, mime: str) -> tuple[str, str]:
    provider = SpitchVoiceProvider(api_key=setup.spitch_api_key, voice="", pidgin_code=setup.spitch_pidgin_code)
    provider.transport = meter
    heard = provider.transcribe(body, mime, clip.language).text
    return heard, result_of(clip.about, heard, clip.language)


def hear(setup, meter: Meter, clips: list[Clip], service: str, key_terms: bool, rows: list[dict]) -> None:
    """Adds one row to ``rows`` for each clip, so that they are kept if the run is stopped."""
    for clip in clips:
        if meter.stopped:
            break
        wav = clip.sound()
        body, mime = as_uploaded(wav)
        meter.audio_seconds, meter.inner.hears = seconds(wav), clip.said
        row = dict.fromkeys(COLUMNS, "") | {
            "service": service + (" with key terms" if key_terms else ""), "language": clip.language, "about": clip.about,
            "speaker": clip.speaker, "said": clip.said, "file": clip.path.name}
        rows.append(row)
        started = time.perf_counter()
        try:
            heard, result = (by_spitch(setup, meter, clip, body, mime) if service == "spitch"
                             else by_elevenlabs(setup, meter, clip, body, mime, meter.audio_seconds, key_terms))
        except (VoiceProviderError, voice_service.VoiceUnavailable) as error:
            last = meter.calls[-1] if meter.calls else None
            row["problem"] = f"{error.code} {last.returned[:200] if last and last.status != 200 else ''}".strip()
            continue
        row |= {"heard": heard, "result": result, "words right": f"{words_right(clip.said, heard):.2f}",
                "seconds": f"{time.perf_counter() - started:.2f}"}


def earlier_rows(folder: Path, clips: list[Clip]) -> list[dict]:
    """What ElevenLabs, or this script, heard before in the same files."""
    with (folder / "results.csv").open(encoding="utf-8-sig") as file:
        listed = {row["file"]: row for row in csv.DictReader(file) if row.get("heard")}
    rows = []
    for clip in clips:
        if (old := listed.get(clip.path.name)) is None:
            continue
        # The run of 2026-12-29 has no results of this kind. Clear English was taken for English there, as in the app.
        result = old.get("result") or result_of(clip.about, old["heard"], read_language(old["heard"])[0] or clip.language)
        rows.append(dict.fromkeys(COLUMNS, "") | {
            "service": old.get("service") or "elevenlabs", "language": clip.language, "about": clip.about, "speaker": clip.speaker,
            "said": clip.said, "heard": old["heard"], "words right": f"{words_right(clip.said, old['heard']):.2f}", "result": result,
            "seconds": old.get("seconds", ""), "file": clip.path.name})
    return rows


def score(rows: list[dict]) -> dict:
    done = [row for row in rows if row["result"]]
    five = [row for row in done if row["about"] in PREPARED]
    return {name: sum(row["result"] == name for row in five) for name in RESULTS if name != "WRONG MATCH"} | {
        "WRONG MATCH": sum(row["result"] == "WRONG MATCH" for row in done), "of": len(five),
        "words": sum(float(row["words right"]) for row in done) / len(done) if done else 0.0,
        "seconds": median(float(row["seconds"]) for row in done if row["seconds"]) if any(row["seconds"] for row in done) else 0.0}


def clearly_better(new: dict, old: dict) -> bool:
    return (not new["WRONG MATCH"] and new["right"] - old["right"] >= MORE_RIGHT and round(new["words"] - old["words"], 6) >= MORE_WORDS)


def summary(rows: list[dict], before: list[dict]) -> str:
    lines = [f"  {'':<34}{'right':>7}{'asked back':>12}{'WRONG MATCH':>13}{'another':>9}{'of':>5}{'words':>8}{'delay':>8}"]
    for code in NIGERIAN:
        scores = {}
        for part in (before, rows):
            for service in dict.fromkeys(row["service"] for row in part):
                mine = [row for row in part if (row["language"], row["service"]) == (code, service)]
                if any(row["result"] for row in mine):
                    s = scores[service, part is rows] = score(mine)
                    lines.append(f"  {LANGUAGES[code] + ', ' + service + ('' if part is rows else ' before'):<34}{s['right']:>7}{s['asked back']:>12}"
                                 f"{s['WRONG MATCH']:>13}{s['another']:>9}{s['of']:>5}{s['words']:>8.0%}{s['seconds']:>7.1f}s")
        if len(scores) == 2:
            old, new = scores.values()
            lines.append(f"    {'CLEARLY BETTER' if clearly_better(new, old) else 'not clearly better'}: {new['right'] - old['right']:+} right, "
                         f"{100 * (new['words'] - old['words']):+.0f} points of words")
    lines += ["", f"Clearly better means: no wrong match, {MORE_RIGHT} or more questions more right, and {MORE_WORDS:.0%} more of the words.", ""]
    heard = {row["file"]: row for row in before}
    for row in rows:
        lines.append(f"  {row['language']}, {row['about']}, {row['speaker']}: said “{row['said']}”")
        for one in filter(None, (heard.get(row["file"]), row)):
            lines.append(f"      {one['service']}: {one['problem'] or '“' + one['heard'] + '” -> ' + one['result']}")
    return "\n".join(lines)


def save(rows: list[dict], before: list[dict], spent: dict[str, float], keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    with (keep / "results.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    (keep / "spent.json").write_text(json.dumps(spent))
    (keep / "summary.txt").write_text(summary(rows, before) + "\n", encoding="utf-8")


class Rehearsal(Scripted):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.spitch.app":
            return httpx.Response(200, json={"text": self.hears, "detected_language": None})
        return super().handle_request(request)


def main(arguments: list[str] | None = None) -> int:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--recordings", type=Path, help="the folder with the speakers' questions")
    what.add_argument("--computer", action="store_true", help="the computer-made questions of 2026-12-29; only with --spitch")
    parser.add_argument("--agreed", nargs="+", default=[], metavar="NUMBER", help="the speakers whose signed form says yes to this company")
    parser.add_argument("--spitch", action="store_true", help="Spitch instead of ElevenLabs: a private test, with its free credit only")
    parser.add_argument("--key-terms", action="store_true", help="ElevenLabs only: also send the election words, for a quarter more money")
    parser.add_argument("--against", type=Path, help="the folder of an earlier result, shown beside this one")
    parser.add_argument("--clips", type=Path, nargs=2, default=(EARLIER, TRIAL), help="where the computer-made questions are; only read")
    parser.add_argument("--run", action="store_true", help="really make the calls: real key, real money")
    parser.add_argument("--rehearse", action="store_true", help="do all that --run does, but with a scripted service")
    parser.add_argument("--keep", type=Path, help="new folder outside the repository for the results")
    args = parser.parse_args(arguments)
    if args.run and args.rehearse:
        parser.error("--run or --rehearse, not both")
    if args.computer and not args.spitch:
        parser.error("ElevenLabs has already heard the computer-made questions; they are not paid for again")
    if args.spitch and args.key_terms:
        parser.error("--key-terms is for ElevenLabs. Spitch always gets these words, at no extra cost")
    service = "spitch" if args.spitch else "elevenlabs"
    keep, kept_back = args.keep and args.keep.expanduser().resolve(), []
    if args.run or args.rehearse:
        if keep is None:
            parser.error("this needs --keep")
        if keep.is_relative_to(ROOT.parent):
            parser.error("--keep must be outside the repository")
        if keep.exists() and any(keep.iterdir()):
            parser.error("--keep must be a new or empty folder, so that no earlier result is lost")
    if args.run and not getattr(REAL, f"{service}_api_key").strip():
        parser.error(f"not set in backend/.env: {service.upper()}_API_KEY")
    try:
        if args.computer:
            clips = computer_clips(*(folder.expanduser().resolve() for folder in args.clips))
        else:
            folder = args.recordings.expanduser().resolve()
            if folder.is_relative_to(ROOT.parent):
                parser.error("--recordings must be outside the repository")
            clips, kept_back = recorded_clips(folder, set(args.agreed))
        against = args.against or (args.clips[0] if args.computer else None)
        before = earlier_rows(against.expanduser().resolve(), clips) if against else []
        if kept_back:
            print(f"Not sent, because --agreed does not name the speaker: {', '.join(kept_back)}")
        if not clips:
            raise Refused("There is nothing to send.")
        if args.run:
            socket.socket.connect, socket.create_connection = NETWORK
        scripted = REAL.model_copy(update={"gemini_api_key": "", "elevenlabs_api_key": "x", "spitch_api_key": "x"})
        meter = Meter(httpx.HTTPTransport() if args.run else Rehearsal(), max_usd=MOST_USD[service], max_calls=2 * len(clips),
                      languages_may_be_refused=True)
        rows: list[dict] = []
        try:
            hear(REAL if args.run else scripted, meter, clips, service, args.key_terms, rows)
        finally:
            if keep:
                save(rows, before, {service: meter.spent}, keep)
    except Refused as error:
        parser.error(str(error))
    if keep:
        print(summary(rows, before))
    report(meter)
    if not (args.run or args.rehearse):
        print("\nNothing was sent.")
    if meter.stopped:
        print(f"STOPPED: {meter.stopped}. Nothing was sent after that.")
    return int(bool(meter.stopped))


if __name__ == "__main__":
    raise SystemExit(main())
