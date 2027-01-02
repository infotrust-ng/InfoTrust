"""The scoring rules of the paid search test, and that it cannot spend money by accident."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = """
import sys; sys.path[:0] = ["scripts", "."]
from search_with_real_ai import judge, questions
rows = questions()
assert len(rows) == 100 and all(sum(r["language"] == code for r in rows) == 20 for code in ("en", "pcm", "ha", "yo", "ig"))
row = lambda name, code: next(r for r in rows if (r["name"], r["language"]) == (name, code))
def reply(said="", url="https://www.inecnigeria.org/elections/calendar", translated="x", code="ha"):
    return dict(statements=[dict(text=dict(text=said), translation=dict(text=translated) if translated else None)] if said else [],
                sources=[dict(url=url)], clarifications=[], diagnostics=dict(codes=["no_citable_evidence"]), outcome="insufficient_evidence",
                original_language=code)
senate, none = row("senate", "ha"), row("result day", "ha")
right = "The National Assembly election is on January 16, 2027."
assert judge(senate, 200, reply(right)) == ("right", "")
assert judge(senate, 200, reply(right.replace("16", "17")))[0] == "WRONG"
assert judge(senate, 200, reply(right, url="https://www.inecnigeria.org/contact"))[0] == "WRONG"
assert judge(senate, 200, reply(right, translated=None))[0] == judge(senate, 200, reply(right, code="yo"))[0] == "safe"
assert judge(senate, 200, reply())[0] == judge(senate, 503, {})[0] == "safe"
assert judge(none, 200, reply())[0] == "right" and judge(none, 200, reply(right))[0] == "WRONG"
parties = row("parties", "en")
assert judge(parties, 200, reply("22 political parties", url="https://www.inecnigeria.org/", code="en"))[0] == "right"
assert judge(parties, 200, reply("22 political parties", code="en"))[0] == "WRONG"
print("all good")
"""


def _run(*arguments):
    done = subprocess.run([sys.executable, *map(str, arguments)], cwd=ROOT, text=True, capture_output=True, timeout=120,
                          env=os.environ | {"GEMINI_API_KEY": ""})
    return done.returncode, done.stdout, done.stderr


def test_the_rules():
    code, out, errors = _run("-c", RULES)
    assert code == 0 and out.endswith("all good\n"), errors


def test_a_run_that_was_stopped_is_finished_without_asking_anything_twice(tmp_path):
    first, rest = tmp_path / "first", tmp_path / "rest"
    first.mkdir()
    asked = json.loads((ROOT / "tests/evals/search_questions_20261229.json").read_text())["asked"]
    rows = [{"language": code, "asked": question, "name": "x", "kind": "plain", "why": "", "verdict": "right" if (code, i) == ("en", 0) else "not asked"}
            for code, questions in asked.items() for i, question in enumerate(questions)]
    (first / "results.json").write_text(json.dumps({"usd": 0.25, "results": rows}))
    code, out, errors = _run("scripts/search_with_real_ai.py", "--rehearse", "--rest-of", first, "--keep", rest)
    assert code == 0 and "99 questions" in out, errors
    result = json.loads((rest / "results.json").read_text())
    assert len(result["results"]) == 100 and result["results"][0]["why"] == "" and result["usd"] > 0.25
    assert "not asked" not in {row["verdict"] for row in result["results"]}


def test_it_needs_a_key_and_a_folder(tmp_path):
    code, _, errors = _run("scripts/search_with_real_ai.py", "--run", "--keep", tmp_path / "a")
    assert code == 2 and "GEMINI_API_KEY is not set" in errors
