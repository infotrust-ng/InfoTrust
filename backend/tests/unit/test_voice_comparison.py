"""The paid comparison, rehearsed. Nothing here leaves the computer and nothing is spent."""

import csv
import io
import os
import subprocess
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
OLD = ("ha-01-1", "ha-02-1", "yo-01-1", "yo-02-1", "en-01-1")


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
    assert 45 <= len(calls) <= 55 and sum(float(call["usd"]) for call in calls) < 0.15  # room for retries
    # A refusal stops everything. The setting that has never been tried goes first, when little has been spent.
    assert (calls[0]["model"], calls[0]["language"]) == ("scribe_v3", "ha en yo ig")
    speaking = {(call["model"], call["language"]) for call in calls if call["purpose"] == "speaking" and call["service"] == "elevenlabs"}
    assert speaking == {("eleven_v3", "ha"), ("eleven_v3", "yo"), ("eleven_multilingual_v2", "")}
    # What Google may refuse goes last, when there is nothing left to lose.
    assert (rows[-1]["part"], rows[-1]["way"], calls[-1]["service"]) == ("format", "Gemini, Opus", "gemini")
    questions = [row for row in rows if row["part"] == "question"]
    assert len({(row["language"], row["about"], row["audio"], row["way"]) for row in questions}) == len(questions) == 24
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


def test_what_it_refuses(old, tmp_path):
    keep = tmp_path / "new"
    cases = [(start("--old", folder, *arguments), why) for folder, arguments, why in (
        (old, ["--run", "--max-usd", "0.51"], "at most 60 calls"), (old, ["--run", "--max-calls", "61"], "at most 60 calls"),
        (old, ["--rehearse", "--keep", ROOT / "never"], "outside the repository"), (old, ["--rehearse"], "needs --keep"),
        (old, ["--rehearse", "--keep", old], "new or empty folder"), (old, ["--run", "--keep", keep], "must both be set"),
        (tmp_path, ["--rehearse", "--keep", keep], "not found"))]
    for process, why in cases:
        done = finish(process)
        assert done.returncode == 2 and why in done.stderr, (why, done.stderr[-300:])
    assert not keep.exists() and not (ROOT / "never").exists()
