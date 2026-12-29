"""Spitch, ElevenLabs and Gemini side by side, in Pidgin, Hausa, Yoruba and Igbo.

    python scripts/voice_services.py                              # counts the calls and the cost; sends nothing
    python scripts/voice_services.py --rehearse --keep FOLDER     # everything that --run does, with scripted services
    python scripts/voice_services.py --run --keep FOLDER          # real keys, real money
    ... --without-spitch                                          # only ElevenLabs and Gemini, on each other's voices
    ... --rest-of EARLIER_FOLDER                                  # only what such a run has not done; its results are taken over

Each service speaks the five prepared questions and two with a "not", in each language. The two other services then
listen to each clip: none is tested on its own voice. Clips that the run of 2026-12-29 already paid for are used
again. Each service is asked as InfoTrust asks it, and what was heard is matched as InfoTrust does.

Spitch may cost at most $1.00, its free credit. ElevenLabs and Gemini share $0.50, of which $0.0436 went on 2026-12-29. A
service that refuses a language is noted, and the rest goes on. A rejected key, a billing error or a limit stops
everything. The folder must be outside the repository. Every voice is a computer voice: a good score here does NOT
mean that a language is right. That is for native speakers.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import socket
import threading
import time
from pathlib import Path
from statistics import median

import httpx

from voice_comparison import OLD_PREPARED, seconds
from voice_conversations import LANGUAGES, NETWORK, REAL, ROOT, Scripted, as_uploaded, report
from voice_spending import Meter

from app.modules.ai.prepared_texts import PREPARED
from app.modules.ai.providers.voice import VoiceProviderError
from app.modules.ai.question_match import NIGERIAN, match_question, nots
from app.modules.ai.spoken_language import read_language, words_of
from app.services.voice import VOICE_LANGUAGES, build_spitch, build_voice_provider, pcm_to_wav

SERVICES = ("spitch", "elevenlabs", "gemini")
MOST_USD = {"spitch": 1.00, "others": 0.45}
A_MINUTE = 150.0  # Spitch allows 180 seconds of sound a minute at first
GEMINI_SPEAKS_EVERY = 7.0  # seconds; its limit for speech is lower than for text, and only shown in AI Studio
# Not reviewed by native speakers. Each looks like a prepared question and must never be taken for it.
NOT_QUESTIONS = {
    "pcm": ("When dem no go do presidential election?", "Wetin I no suppose carry go vote?"),
    "ha": ("Yaushe ne ba za a yi zaɓen shugaban ƙasa ba?", "Me bai kamata in zo da shi domin kaɗa ƙuri'a ba?"),
    "yo": ("Ìgbà wo ni kò ní sí ìdìbò ààrẹ?", "Kí ni kò yẹ kí n mú wá láti dìbò?"),
    "ig": ("Kedu mgbe a na-agaghị eme ntuli aka onyeisi ala?", "Gịnị ka m na-ekwesịghị iweta iji tụọ vootu?"),
}
EARLIER = Path("~/infotrust-voice/prepared-2026-12-29"), Path("~/infotrust-voice/trial")
MADE_BY = {"pcm": "elevenlabs", "ha": "elevenlabs", "yo": "elevenlabs", "ig": "gemini"}  # as the app was on that day
COLUMNS = ("language", "about", "said", "speaker", "seconds to speak", "listener", "seconds to hear", "heard", "words right",
           "question", "not kept", "file", "problem")


def sentences(code: str) -> list[tuple[str, str]]:
    return [(name, prepared.ask[code][0]) for name, prepared in PREPARED.items()] + [
        (f"not-{number}", text) for number, text in enumerate(NOT_QUESTIONS[code], 1)]


def words_right(said: str, heard: str) -> float:
    """The share of the words said that were heard, in order, without tone marks."""
    a, b = words_of(said), words_of(heard)
    row = [0] * (len(b) + 1)
    for one in a:
        last = row[:]
        for k, other in enumerate(b, 1):
            row[k] = max(last[k - 1] + (one == other), last[k], row[k - 1])
    return row[-1] / max(len(a), 1)


class Rehearsal(Scripted):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.spitch.app":
            return super().handle_request(request)
        if request.url.path.endswith("/transcriptions"):
            return httpx.Response(200, json={"text": self.hears, "detected_language": None})
        return httpx.Response(200, content=self.silence(json.loads(request.read())["text"]))


class Services:
    def __init__(self, setup, inner, keep: Path | None, earlier: tuple[Path, ...] = (), limits: bool = True,
                 spitch: bool = True, rest_of: Path | None = None):
        self.spitch, self.rest_of = spitch, rest_of
        before = json.loads((rest_of / "spent.json").read_text()) if rest_of else dict.fromkeys(MOST_USD, 0.0)
        self.setup, self.keep, self.earlier = setup.model_copy(update={
            "spitch_hears": ",".join(NIGERIAN), "spitch_speaks": ",".join(NIGERIAN)}), keep, earlier
        self.inner = {name: inner() for name in MOST_USD}
        self.meters = {name: Meter(self.inner[name], max_usd=most - before[name] if limits else None, languages_may_be_refused=True)
                       for name, most in MOST_USD.items()}
        self.clips: dict[tuple[str, str, str], tuple[bytes, float | None, str]] = {}
        self.before = before
        self.rows: list[dict] = list(csv.DictReader((rest_of / "results.csv").open(encoding="utf-8-sig"))) if rest_of else []
        self.done = {(row["speaker"], row["listener"], row["language"], row["about"]) for row in self.rows}
        self.sound: list[tuple[float, float]] = []  # when, and how many seconds of it Spitch got

    @property
    def stopped(self) -> str:
        return " / ".join(meter.stopped for meter in self.meters.values() if meter.stopped)

    def service(self, name: str, language: str | None):
        """The service as InfoTrust uses it, to listen or to speak a language."""
        if name == "spitch":
            made = build_spitch(self.setup, language)
        else:
            other = {"elevenlabs": "gemini_api_key", "gemini": "elevenlabs_api_key"}[name]
            made = build_voice_provider(self.setup.model_copy(update={other: "", "spitch_speaks": ""}), language)
        made.transport = self.meters["spitch" if name == "spitch" else "others"]
        return made

    def row(self, **values) -> dict:
        self.rows.append(dict.fromkeys(COLUMNS, "") | values)
        return self.rows[-1]

    def spent(self) -> dict[str, float]:
        return {name: self.before[name] + meter.spent for name, meter in self.meters.items()}

    def pace(self, name: str, wanted: float) -> None:
        if name != "spitch" or isinstance(self.inner["spitch"], Scripted):
            return
        while sum(length for at, length in self.sound if at > time.monotonic() - 60) + wanted > A_MINUTE:
            time.sleep(1)
        self.sound.append((time.monotonic(), wanted))

    def problem(self, name: str, error: VoiceProviderError) -> str:
        last = self.meters["spitch" if name == "spitch" else "others"].calls[-1:]
        words = last[0].returned[:200] if last and isinstance(last[0].status, int) and last[0].status >= 400 else ""
        return f"{error.code} {words}".strip()

    def earlier_clip(self, code: str, about: str) -> bytes | None:
        names = [f"prepared-{about}-{code}.wav"] + ([OLD_PREPARED[code]] if about == "president" else [])
        return next((path.read_bytes() for folder in self.earlier for name in names if (path := folder / name).is_file()), None)

    def speak(self, names: tuple[str, ...]) -> None:
        for name in names:
            for code in NIGERIAN:
                for about, said in sentences(code):
                    file = f"{about}-{code}-{name}.wav"
                    if (name, "", code, about) in self.done:
                        continue  # it could not speak this before
                    if self.rest_of and (self.rest_of / file).is_file():
                        self.clips[name, code, about] = (self.rest_of / file).read_bytes(), None, file
                    elif MADE_BY[code] == name and (wav := self.earlier_clip(code, about)):
                        self.clips[name, code, about] = wav, None, file
                    else:
                        if self.stopped:
                            return
                        self.pace(name, len(said) / 12)
                        started = time.perf_counter()
                        try:
                            made = self.service(name, code).synthesize(said, code)
                        except VoiceProviderError as error:
                            self.row(language=code, about=about, said=said, speaker=name, problem="speaking: " + self.problem(name, error))
                            continue
                        wav = pcm_to_wav(made.pcm, made.sample_rate_hz)
                        self.clips[name, code, about] = wav, time.perf_counter() - started, file
                        if name == "gemini" and not isinstance(self.inner["others"], Scripted):
                            time.sleep(max(0.0, GEMINI_SPEAKS_EVERY - (time.perf_counter() - started)))
                    if self.keep:
                        (self.keep / file).write_bytes(self.clips[name, code, about][0])

    def listen(self, names: tuple[str, ...]) -> None:
        for name in names:
            meter = self.meters["spitch" if name == "spitch" else "others"]
            for (speaker, code, about), (wav, took, file) in self.clips.items():
                if speaker == name or (speaker, name, code, about) in self.done:
                    continue
                if self.stopped:
                    return
                said = dict(sentences(code))[about]
                row = self.row(language=code, about=about, said=said, speaker=speaker, listener=name, file=file,
                               **{"seconds to speak": "" if took is None else f"{took:.2f}"})
                body, mime = (wav, "audio/wav") if name == "gemini" else as_uploaded(wav)
                meter.audio_seconds = seconds(wav)
                meter.inner.hears = said
                self.pace(name, meter.audio_seconds)
                started = time.perf_counter()
                try:
                    heard = self.service(name, None).transcribe(body, mime, code, tuple(c for c in VOICE_LANGUAGES if c != code))
                except VoiceProviderError as error:
                    row["problem"] = "listening: " + self.problem(name, error)
                    continue
                row["seconds to hear"] = f"{time.perf_counter() - started:.2f}"
                # As in the app: clear English is an English question; what Spitch heard is in the language that it was told.
                language = code if name == "spitch" else read_language(heard.text, heard.language)[0] or code
                match = match_question(heard.text, language)
                wanted = about if about in PREPARED else None
                row |= {"heard": heard.text, "words right": f"{words_right(said, heard.text):.2f}",
                        "question": "WRONG: " + match.name if match and match.name != wanted
                        else ("usual answer" if match is None else "answers" if match.exact else "asks"),
                        "not kept": "" if wanted else "yes" if nots(heard.text, code) == nots(said, code) else "NO"}

    def run(self) -> None:
        for step in (self.speak, self.listen):
            workers = [threading.Thread(target=step, args=(names,)) for names in ((("spitch",),) if self.spitch else ()) + (("gemini", "elevenlabs"),)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()


def _middle(values: list[str]) -> str:
    numbers = [float(value) for value in values if value]
    return f"{median(numbers):.1f} s" if numbers else "-"


def summary(rows: list[dict]) -> str:
    lines = []
    for title, role, other, delay in (("Hearing, on the voices of the two others", "listener", "speaker", "seconds to hear"),
                                      ("Speaking, as the two others heard it", "speaker", "listener", "seconds to speak")):
        lines += ["", title + ":", f"  {'':<20}{'words':>7}{'answers':>9}{'asks':>6}{'usual':>7}{'WRONG':>7}{'not kept':>10}{'delay':>8}{'failed':>8}"]
        for code in NIGERIAN:
            for name in SERVICES:
                mine = [row for row in rows if row["language"] == code and row[role] == name]
                done = [row for row in mine if row["words right"]]
                asked = [row for row in done if row["about"] in PREPARED]
                turned = [row for row in done if row["about"] not in PREPARED]
                words = f"{100 * sum(float(row['words right']) for row in done) / len(done):.0f}%" if done else "-"
                kinds = [sum(row["question"] == kind for row in asked) for kind in ("answers", "asks", "usual answer")]
                wrong = sum(row["question"].startswith("WRONG") for row in done)
                kept = f"{sum(row['not kept'] == 'yes' for row in turned)} of {len(turned)}"
                delays = {row["file"]: row[delay] for row in done} if role == "speaker" else {i: row[delay] for i, row in enumerate(done)}
                lines.append(f"  {LANGUAGES[code] + ', ' + name:<20}{words:>7}{kinds[0]:>9}{kinds[1]:>6}{kinds[2]:>7}{wrong:>7}{kept:>10}"
                             f"{_middle(list(delays.values())):>8}{sum(bool(row['problem']) for row in mine):>8}")
    problems = {(row["speaker"] if row["problem"].startswith("speaking") else row["listener"], row["language"], row["problem"]) for row in rows
                if row["problem"]}
    lines += ["", *(f"  {name}, {LANGUAGES[code]}: {problem}" for name, code, problem in sorted(problems))]
    lines += [f"  WRONG {row['listener']} on {row['speaker']}, {row['language']}: said “{row['said']}”, heard “{row['heard']}”: {row['question']}"
              for row in rows if row["question"].startswith("WRONG")]
    lines += [f"  \"not\" changed by {row['listener']} on {row['speaker']}, {row['language']}: said “{row['said']}”, heard “{row['heard']}”"
              for row in rows if row["not kept"] == "NO"]
    return "\n".join(lines)


def main() -> int:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", action="store_true", help="really make the calls: real keys, real money")
    parser.add_argument("--rehearse", action="store_true", help="do all that --run does, but with scripted services")
    parser.add_argument("--earlier", type=Path, nargs="*", default=EARLIER, help="folders with clips that were already paid for; only read")
    parser.add_argument("--keep", type=Path, help="new folder outside the repository for the clips and the results")
    parser.add_argument("--without-spitch", action="store_true", help="only ElevenLabs and Gemini; Spitch can follow with --rest-of")
    parser.add_argument("--rest-of", type=Path, help="the folder of an earlier run; it is only read, and nothing in it is paid for again")
    args = parser.parse_args()
    if args.run and args.rehearse:
        parser.error("--run or --rehearse, not both")
    earlier = tuple(folder.expanduser().resolve() for folder in args.earlier)
    scripted = REAL.model_copy(update={"gemini_api_key": "x", "elevenlabs_api_key": "x", "spitch_api_key": "x"})
    keep = args.keep and args.keep.expanduser().resolve()
    if args.run or args.rehearse:
        if keep is None:
            parser.error("this needs --keep")
        if keep.is_relative_to(ROOT.parent):
            parser.error("--keep must be outside the repository, so that no audio gets into it")
        if keep.exists() and any(keep.iterdir()):
            parser.error("--keep must be a new or empty folder, so that no earlier result is lost")
    if args.run:
        wanted = () if args.without_spitch else ("spitch_api_key",)
        if missing := [name for name in (*wanted, "elevenlabs_api_key", "gemini_api_key") if not getattr(REAL, name).strip()]:
            parser.error(f"not set in backend/.env: {', '.join(name.upper() for name in missing)}")
        socket.socket.connect, socket.create_connection = NETWORK
    if keep:
        keep.mkdir(parents=True, exist_ok=True)
    test = Services(REAL if args.run else scripted, httpx.HTTPTransport if args.run else Rehearsal, keep, earlier, limits=bool(keep),
                    spitch=not args.without_spitch, rest_of=args.rest_of and args.rest_of.expanduser().resolve())
    try:
        test.run()
    finally:
        if keep:
            with (keep / "results.csv").open("w", newline="", encoding="utf-8-sig") as file:
                writer = csv.DictWriter(file, COLUMNS)
                writer.writeheader()
                writer.writerows(test.rows)
            (keep / "spent.json").write_text(json.dumps(test.spent()))
    if keep:
        print(summary(test.rows))
        (keep / "summary.txt").write_text(summary(test.rows) + "\n", encoding="utf-8")
    for meter in test.meters.values():
        report(meter)
    if not (args.run or args.rehearse):
        print("\nNothing was sent.")
    if test.stopped:
        print(f"STOPPED: {test.stopped}. Nothing was sent after that.")
    return int(bool(test.stopped))


if __name__ == "__main__":
    raise SystemExit(main())
