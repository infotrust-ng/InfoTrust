"""The paid comparison, rehearsed. Nothing here leaves the computer and nothing is spent."""

import csv
import io
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from app.modules.ai.prepared_texts import PREPARED
from app.modules.ai.question_match import match_question
from app.modules.ai.spoken_language import read_language

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
OLD = ("ha-01-1", "ha-02-1", "yo-01-1", "yo-02-1", "en-01-1", "pcm-01-1", "ig-01-1")


def silence(seconds=1.0):
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setparams((1, 2, 24_000, 0, "NONE", ""))
        file.writeframes(b"\0\0" * int(24_000 * seconds))
    return out.getvalue()


@pytest.fixture
def old(tmp_path):
    folder = tmp_path / "trial"
    folder.mkdir()
    for name in OLD:
        (folder / f"{name}-question.wav").write_bytes(silence())
    return folder


def start(*arguments):
    # Without keys, whatever is in backend/.env: a test must never be able to spend money.
    return subprocess.Popen([sys.executable, "scripts/voice_comparison.py", *map(str, arguments)], cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=os.environ | {"GEMINI_API_KEY": "", "ELEVENLABS_API_KEY": ""})


def finish(process):
    out, errors = process.communicate(timeout=120)
    return subprocess.CompletedProcess(process.args, process.returncode, out, errors)


def compare(*arguments):
    return finish(start(*arguments))


def table(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def test_the_whole_comparison_fits_the_limits_and_sends_the_right_languages(old, tmp_path):
    keep = tmp_path / "new"
    done = compare("--rehearse", "--old", old, "--keep", keep)
    assert done.returncode == 0 and "STOPPED" not in done.stdout, done.stderr[-800:]
    calls, rows = table(keep / "calls.csv"), table(keep / "results.csv")
    assert 40 <= len(calls) <= 50 and sum(float(call["usd"]) for call in calls) < 0.15  # room for retries
    # A refusal stops everything. The setting that has never been tried goes first, when little has been spent.
    assert (calls[0]["model"], calls[0]["language"]) == ("scribe_v3", "ha en yo ig")
    speaking = {(call["model"], call["language"]) for call in calls if call["purpose"] == "speaking" and call["service"] == "elevenlabs"}
    # The stand-in refuses "yo", as the live service did: that stopped the first run.
    assert speaking == {("eleven_v3", "ha"), ("eleven_v3", ""), ("eleven_multilingual_v2", "")}
    # What Google may refuse goes last, when there is nothing left to lose.
    assert (rows[-1]["part"], rows[-1]["way"], calls[-1]["service"]) == ("format", "Gemini, Opus", "gemini")
    questions = [row for row in rows if row["part"] == "question"]
    assert len({(row["language"], row["about"], row["audio"], row["way"]) for row in questions}) == len(questions) == 18
    assert [row["heard as"] for row in rows if row["part"] == "switch"] == ["yo", "en"]
    answers = [row for row in rows if row["part"] == "answer"]
    assert {row["language"] for row in answers} == {"en", "pcm", "ha", "yo", "ig"} and not any(row["problem"] for row in rows)
    assert all("16 January 2027" in row["said"] for row in answers)
    listed = (keep / "what_to_listen_to.txt").read_text(encoding="utf-8")
    assert all(f"answer-{code}.wav" in listed and (keep / f"answer-{code}.wav").exists() for code in ("en", "pcm", "ha", "yo", "ig"))


def test_a_limit_stops_it_and_what_was_done_is_kept(old, tmp_path):
    done = compare("--rehearse", "--max-calls", 9, "--old", old, "--keep", tmp_path / "new")
    assert done.returncode == 1 and "STOPPED: the limit of 9 calls was reached" in done.stdout, done.stderr[-800:]
    assert len(table(tmp_path / "new/calls.csv")) == 9 and len(table(tmp_path / "new/results.csv")) >= 9


def test_the_rest_of_a_stopped_comparison_repeats_nothing(old, tmp_path):
    stopped, keep = tmp_path / "stopped", tmp_path / "rest"
    first = compare("--rehearse", "--max-calls", 14, "--old", old, "--keep", stopped)
    assert first.returncode == 1 and (stopped / "new-ha-not-question.wav").exists(), first.stderr[-800:]
    before = {path.name: path.read_bytes() for path in stopped.iterdir()}
    done = compare("--rehearse", "--old", old, "--keep", keep, "--rest-of", stopped, "--v4", "ha", "yo")
    assert done.returncode == 0 and "STOPPED" not in done.stdout, done.stderr[-800:]
    calls, rows = table(keep / "calls.csv"), table(keep / "results.csv")
    assert 33 <= len(calls) <= 43 and not any(row["problem"] for row in rows)
    assert {row["audio"] for row in rows if row["part"] == "question"} == {"new", "v4"}  # the old ones were done
    newest = [call for call in calls if call["model"] == "eleven_v4"]
    assert [call["language"] for call in newest] == ["ha", "ha", "yo", "yo"]
    assert all(float(call["usd"]) == pytest.approx(int(call["characters"]) * 0.0003, abs=1e-5) for call in newest)
    assert [row["heard as"] for row in rows if row["audio"] == "v4"] == ["ha", "ha", "yo", "yo"]
    # It may be refused, and a refusal stops everything: only the last check comes after it.
    assert calls[-3]["model"] == "eleven_v4" and rows[-1]["part"] == "format"
    assert calls[0]["purpose"] == "listening"  # and so were the new recordings
    assert [row["heard as"] for row in rows if row["part"] == "switch"] == ["yo", "en"]
    assert len([row for row in rows if row["part"] == "answer"]) == 5
    assert before == {path.name: path.read_bytes() for path in stopped.iterdir()}


def test_what_it_refuses(old, tmp_path):
    keep = tmp_path / "new"
    cases = [(start("--old", folder, *arguments), why) for folder, arguments, why in (
        (old, ["--run", "--max-usd", "0.51"], "at most 60 calls"), (old, ["--run", "--max-calls", "61"], "at most 60 calls"),
        (old, ["--rehearse", "--keep", ROOT / "never"], "outside the repository"), (old, ["--rehearse"], "needs --keep"),
        (old, ["--rehearse", "--keep", old], "new or empty folder"), (old, ["--run", "--keep", keep], "must both be set"),
        (tmp_path, ["--rehearse", "--keep", keep], "not found"),
        (old, ["--rehearse", "--keep", keep, "--rest-of", tmp_path], "no results.csv"))]
    for process, why in cases:
        done = finish(process)
        assert done.returncode == 2 and why in done.stderr, (why, done.stderr[-300:])
    assert not keep.exists() and not (ROOT / "never").exists()


def test_the_five_prepared_questions_fit_the_approved_run(old, tmp_path):
    keep = tmp_path / "new"
    done = compare("--prepared", "--rehearse", "--max-calls", 39, "--old", old, "--keep", keep)
    assert done.returncode == 0 and "STOPPED" not in done.stdout, done.stderr[-800:]
    calls, rows = table(keep / "calls.csv"), table(keep / "results.csv")
    assert len(calls) == 38 and sum(float(call["usd"]) for call in calls) < 0.15
    assert "eleven_v4" not in {call["model"] for call in calls} and not any(call["purpose"] == "text" for call in calls)
    heard = [row for row in rows if row["way"]]
    # The service is told the language (it knows Pidgin only as English), and each question is found again.
    assert [call["language"].split()[0] for call in calls if call["purpose"] == "listening"] == [
        {"pcm": "en"}.get(row["language"], row["language"]) for row in heard]
    assert [(row["about"], row["language"], row["the app"]) for row in heard] == [
        *((name, code, "answers") for name in ("president", "governor", "hours", "pvc", "fingerprint") for code in ("pcm", "ha", "yo", "ig")),
        ("none of the five", "ha", "usual answer"), ("none of the five", "yo", "usual answer")]


def test_pidgin_that_was_heard_as_english_is_an_english_question():
    # The paid run of 2026-12-29: "Wetin time voting dey start and end?" came back like this.
    heard = "When time voting day start and end?"
    language, clear = read_language(heard, "en")
    assert (language, clear) == ("en", True) and match_question(heard, language) is None


def test_the_trial_asked_the_first_prepared_question():
    asked = json.loads((ROOT.parent / "frontend/tests/simulation/scenarios.json").read_text(encoding="utf-8"))["questions"]["president"]
    assert all(asked[code][0] == PREPARED["president"].ask[code][0] for code in ("pcm", "ha", "yo", "ig"))
