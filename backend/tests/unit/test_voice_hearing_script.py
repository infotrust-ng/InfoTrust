"""The hearing test for speakers' recordings and for Spitch, with scripted services. Nothing leaves the computer."""

import csv
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KEYS = ("SPITCH_API_KEY", "ELEVENLABS_API_KEY", "GEMINI_API_KEY")
SCRIPT = "scripts/voice_hearing.py"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def start(*arguments):
    # Without keys, whatever is in backend/.env: a test must never be able to spend money.
    return subprocess.Popen([sys.executable, *map(str, arguments)], cwd=ROOT, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=os.environ | dict.fromkeys(KEYS, ""))


def finish(process):
    out, errors = process.communicate(timeout=120)
    return process.returncode, out, errors


def sound(path):
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(24_000)
        writer.writeframes(b"\1\0" * 48_000)
    return path


@pytest.fixture
def recordings(tmp_path):
    folder = tmp_path / "from-the-speakers"
    folder.mkdir()
    for name in ("ask-president.ha.7", "ask-hours.ig.7", "ask-president.ha.8"):
        sound(folder / f"{name}.wav")
    return folder


# What a service may hear, one after the other in one process.
CASES = """
import sys; sys.path[:0] = ["scripts", "."]
import httpx, voice_hearing as v
from app.modules.ai.providers.spitch_voice import SPECIAL_WORDS
from app.modules.ai.question_match import nots

assert v.result_of("president", "Yaushe ne zaben shugaban kasa", "ha") == "right"
assert v.result_of("president", "Yaushe ne za a yi shugaban ƙasa?", "ha") == "asked back"
assert v.result_of("governor", "Yaushe ne zaɓen shugaban ƙasa?", "ha") == "WRONG MATCH"
assert v.result_of("none of the five", "Yaushe ne zaɓen shugaban ƙasa?", "ha") == "WRONG MATCH"
assert v.result_of("president", "Me zan ci yau?", "ha") == "another"
assert v.result_of("president", "", "ha") == v.result_of("president", "Ik bouw niet", "ha", False) == "asked back"
assert v.words_right("Ìgbà wo ni ìdìbò ààrẹ?", "igba wo idibo") == 0.6

better = {"right": 4, "words": 0.9, "WRONG MATCH": 0}
worse = {"right": 2, "words": 0.8, "WRONG MATCH": 1}
assert v.clearly_better(better, worse) and not v.clearly_better(worse, better)
assert not v.clearly_better(better | {"WRONG MATCH": 1}, worse) and not v.clearly_better(better | {"right": 3}, worse)

# The words to listen for are within ElevenLabs' limits, and none of them is a "not".
for language, words in SPECIAL_WORDS.items():
    assert len(words) <= 100
    assert all(len(word) <= 50 and len(word.split()) <= 5 and not set(word) & set("<>{}[]\\\\\\\\") for word in words)

setup = v.REAL.model_copy(update={"elevenlabs_api_key": "x", "spitch_api_key": "x"})
sent = []
def service(answer):
    class Service(v.Rehearsal):
        def handle_request(self, request):
            sent.append(request); request.read()
            return answer(request) or super().handle_request(request)
    return Service()

clips = [v.Clip("ha", "president", v.PREPARED["president"].ask["ha"][0], "computer", v.Path(sys.argv[1]))] * 3
for key_terms, price in ((False, 0.20), (True, 0.25)):
    meter, rows = v.Meter(service(lambda _: None), max_usd=1.0), []
    v.hear(setup, meter, clips, "elevenlabs", key_terms, rows)
    assert [row["result"] for row in rows] == ["right"] * 3 and abs(meter.spent - 3 * 2 * price / 3600) < 1e-9
    assert (b"keyterms" in sent[-1].content) is key_terms and b'name="language_code"\\r\\n\\r\\nha' in sent[-1].content

# Spitch alone is asked, and when it refuses the key or the credit is used up, nothing more is sent.
sent.clear()
meter, rows = v.Meter(service(lambda _: httpx.Response(402, json={"detail": "no credit"})), max_usd=1.0), []
v.hear(setup, meter, clips, "spitch", False, rows)
assert len(sent) == len(rows) == 1 and "no credit" in rows[0]["problem"] and "HTTP 402" in meter.stopped
assert {request.url.host for request in sent} == {"api.spitch.app"}
print("all good")
"""


def test_what_counts_as_right_and_what_it_costs(tmp_path):
    code, out, errors = finish(start("-c", CASES, sound(tmp_path / "clip.wav")))
    assert code == 0 and out.endswith("all good\n"), errors


@needs_ffmpeg
def test_only_the_recordings_of_people_who_agreed_are_sent(tmp_path, recordings):
    keep = tmp_path / "keep"
    counted, rehearsed, nobody = (
        start(SCRIPT, "--recordings", recordings, "--agreed", "7"),
        start(SCRIPT, "--recordings", recordings, "--agreed", "7", "--key-terms", "--rehearse", "--keep", keep),
        start(SCRIPT, "--recordings", recordings))
    code, out, errors = finish(counted)
    assert code == 0 and "Nothing was sent." in out and "2 calls" in out, errors
    assert "does not name the speaker: ask-president.ha.8.wav" in out
    code, out, errors = finish(rehearsed)
    assert code == 0 and "elevenlabs with key terms" in out, errors
    with (keep / "results.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert [(row["language"], row["about"], row["speaker"], row["result"]) for row in rows] == [
        ("ig", "hours", "7", "right"), ("ha", "president", "7", "right")] and not list(keep.glob("*.wav"))
    code, _, errors = finish(nobody)
    assert code == 2 and "nothing to send" in errors


def test_what_it_refuses(tmp_path, recordings):
    (tmp_path / "odd").mkdir()
    sound(tmp_path / "odd" / "Aunty Ngozi.wav")
    tries = {
        "SPITCH_API_KEY": ("--computer", "--spitch", "--run", "--keep", tmp_path / "a"),
        "ELEVENLABS_API_KEY": ("--recordings", recordings, "--agreed", "7", "--run", "--keep", tmp_path / "b"),
        "not paid for again": ("--computer",),
        "for ElevenLabs": ("--computer", "--spitch", "--key-terms"),
        "outside the repository": ("--recordings", ROOT / "tests", "--agreed", "7"),
        "must be like ask-president.ha.7.m4a": ("--recordings", tmp_path / "odd", "--agreed", "7"),
        "this needs --keep": ("--recordings", recordings, "--agreed", "7", "--rehearse"),
    }
    started = {why: start(SCRIPT, *arguments) for why, arguments in tries.items()}
    for why, process in started.items():
        code, _, errors = finish(process)
        assert code == 2 and why in errors, (why, errors)
