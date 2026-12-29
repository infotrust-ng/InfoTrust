"""The comparison of Spitch, ElevenLabs and Gemini, with scripted services. Nothing leaves the computer."""

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEYS = ("SPITCH_API_KEY", "ELEVENLABS_API_KEY", "GEMINI_API_KEY")


def start(*arguments):
    # Without keys, whatever is in backend/.env: a test must never be able to spend money.
    return subprocess.Popen([sys.executable, *map(str, arguments)], cwd=ROOT, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=os.environ | dict.fromkeys(KEYS, ""))


def finish(process):
    out, errors = process.communicate(timeout=120)
    return process.returncode, out, errors


# What the real services may do, one after the other in one process.
CASES = """
import sys; sys.path[:0] = ["scripts", "."]
import httpx, voice_services as v
from app.modules.ai.question_match import match_question, nots
setup = v.REAL.model_copy(update={"gemini_api_key": "x", "elevenlabs_api_key": "x", "spitch_api_key": "x"})
def run(refuse):
    class Service(v.Rehearsal):
        def handle_request(self, request):
            return refuse(request) or super().handle_request(request)
    test = v.Services(setup, Service, None); test.run(); return test

for code, questions in v.NOT_QUESTIONS.items():
    assert len(v.sentences(code)) == 7
    assert all(nots(q, code) and match_question(q, code) is None for q in questions), code

def no_pidgin(request):
    if request.url.host == "api.spitch.app" and b"pcm" in request.read().replace(b"pcm_s16le", b""):
        return httpx.Response(400, json={"detail": "Language 'pcm' is not supported"})
test = run(no_pidgin)
assert not test.stopped and not any(row["speaker"] == row["listener"] for row in test.rows)
refused = [row for row in test.rows if row["problem"]]
assert len(refused) == 7 + 14 and {row["language"] for row in refused} == {"pcm"} and "is not supported" in refused[0]["problem"]
assert "spitch, Pidgin: listening" in v.summary(test.rows)

test = run(lambda request: httpx.Response(402, json={"detail": "no credit"}) if request.url.host == "api.spitch.app" else None)
assert "HTTP 402" in test.stopped and len(test.meters["spitch"].calls) == 1 and len(test.meters["others"].calls) < 60

class Misheard(v.Rehearsal):
    def handle_request(self, request):
        self.hears = {v.NOT_QUESTIONS["ha"][0]: "Yaushe ne za a yi zaɓen shugaban ƙasa?"}.get(self.hears, self.hears)
        return super().handle_request(request)
test = v.Services(setup, Misheard, None); test.run()
told = v.summary(test.rows)
assert "WRONG" in told and '"not" changed by' in told and "0 of 4" not in told and "2 of 4" in told
assert v.words_right("Ìgbà wo ni ìdìbò ààrẹ?", "igba wo idibo") == 0.6
print("all good")
"""


def test_the_comparison(tmp_path):
    keep = tmp_path / "keep"
    counted, rehearsed, cases = (
        start("scripts/voice_services.py", "--earlier"),
        start("scripts/voice_services.py", "--rehearse", "--earlier", "--keep", keep),
        start("-c", CASES))
    code, out, errors = finish(counted)
    assert code == 0 and "Nothing was sent." in out and out.count("  all ") == 2, errors
    code, out, errors = finish(rehearsed)
    assert code == 0 and "STOPPED" not in out, errors
    with (keep / "results.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 4 * 7 * 3 * 2 and len(list(keep.glob("*.wav"))) == 4 * 7 * 3
    code, out, errors = finish(cases)
    assert code == 0 and out.endswith("all good\n"), errors


def test_it_needs_every_key_and_a_folder_outside_the_repository(tmp_path):
    attempts = [start("scripts/voice_services.py", *more) for more in (
        ("--run", "--keep", tmp_path / "a"), ("--run",), ("--rehearse", "--keep", ROOT / "clips"))]
    told = [finish(attempt) for attempt in attempts]
    assert [code for code, *_ in told] == [2, 2, 2]
    assert all(name in told[0][2] for name in KEYS) and "--keep" in told[1][2] and "outside the repository" in told[2][2]


def test_a_second_half_does_only_what_the_first_did_not(tmp_path):
    """ElevenLabs and Gemini first, Spitch later: nothing is paid for twice, and the money of both halves counts."""
    first, second = tmp_path / "first", tmp_path / "second"
    code, out, errors = finish(start("scripts/voice_services.py", "--rehearse", "--earlier", "--without-spitch", "--keep", first))
    assert code == 0 and "spitch-default" not in out, errors
    before = json.loads((first / "spent.json").read_text())
    assert before["spitch"] == 0 < before["others"]
    code, out, errors = finish(start("scripts/voice_services.py", "--rehearse", "--earlier", "--rest-of", first, "--keep", second))
    assert code == 0 and "speaking: elevenlabs" not in out and "speaking: gemini" not in out, errors
    rows = {}
    for folder in (first, second):
        with (folder / "results.csv").open(encoding="utf-8-sig") as file:
            rows[folder] = [(row["speaker"], row["listener"], row["language"], row["about"]) for row in csv.DictReader(file)]
    assert len(rows[first]) == 4 * 7 * 2 and rows[second][:len(rows[first])] == rows[first]
    assert len(rows[second]) == len(set(rows[second])) == 4 * 7 * 3 * 2 and len(list(second.glob("*.wav"))) == 4 * 7 * 3
    after = json.loads((second / "spent.json").read_text())
    assert after["others"] > before["others"] and after["spitch"] > 0
