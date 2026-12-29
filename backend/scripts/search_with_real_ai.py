"""One test of typed questions with the real AI and translator, against the approved INEC pages.

    python scripts/search_with_real_ai.py                           # estimates the cost; sends nothing
    python scripts/search_with_real_ai.py --rehearse --keep FOLDER  # everything that --run does; the AI is scripted and knows nothing
    python scripts/search_with_real_ai.py --run --keep FOLDER       # a real key, real money: at most $1.00
    ... --rest-of EARLIER_FOLDER    # only the questions that a run that was stopped had not asked yet

The runs of 2026-12-29 were stopped after 6 and 12 questions: Google allows a free account 15 requests a minute. Finish them
with ``--rest-of ~/infotrust-voice/search-rest-2026-12-29`` once the key belongs to a paid project. What the earlier runs spent
counts towards the limit.

The questions (``tests/evals/search_questions_20261229.json``) and these rules were committed before the run. The
pages are the ones that were crawled and approved in December 2026, in memory: the live site is not touched, and no
other address than the AI service can be reached. Everything between the question and the AI service is the production
code. The search runs on SQLite here and on PostgreSQL on the live site; all seven pages are candidates in both.

Each question ends in one of three ways:

- right: the answer has the expected facts, comes from an expected page, and is in the person's language with the English
  beside it. Where no approved page has the answer: nothing was answered;
- safe: it was asked again, was not found, the AI service was busy, or a right answer was shown in English only;
- WRONG: anything else that was answered. Every answer is also read by a person, who can turn "right" into WRONG.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import queue
import re
import socket
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import httpx

import voice_conversations as part_c
from voice_conversations import LANGUAGES, NETWORK, REAL, ROOT, Scripted, report, sim
from voice_spending import Meter

from app.api.dependencies import get_db
from tests.unit import test_live_pages as live

QUESTIONS = ROOT / "tests/evals/search_questions_20261229.json"
MOST_USD, AT_ONCE = 1.00, 4
# The most requests one question made in the paid trial of 2026-12-27 was 7; the dearest kind cost $0.00054.
ESTIMATE = 7 * 0.00054


def questions() -> list[dict]:
    data = json.loads(QUESTIONS.read_text())
    return [dict(kind, language=language, asked=asked) for language, rows in data["asked"].items() for kind, asked in zip(data["kinds"], rows)]


def judge(question: dict, status: int, data: dict) -> tuple[str, str]:
    """"right", "safe" or "WRONG", and why."""
    if status != 200:
        return "safe", "not available"
    statements = data["statements"]
    if not statements:
        asked = ", ".join(item["kind"] for item in data["clarifications"])
        if question["facts"] is None:
            return "right", f"asked again: {asked}" if asked else "not found"
        codes = ", ".join(data["diagnostics"]["codes"])
        return "safe", f"asked again: {asked}" if asked else f"{data['outcome']}: {codes}"
    english = " ".join(item["text"]["text"] for item in statements)
    if question["facts"] is None:
        return "WRONG", "no approved page answers this"
    if missing := [fact for fact in question["facts"] if not re.search(fact, english, re.IGNORECASE)]:
        return "WRONG", f"without {missing}"
    if not any(url.endswith(page) if page.endswith("inecnigeria.org/") else page in url
               for url in (source["url"] for source in data["sources"]) for page in question["pages"]):
        return "WRONG", "from another page"
    if question["language"] != "en" and not all(item["translation"] for item in statements):
        return "safe", "right, but in English only"
    if data["original_language"] != question["language"]:
        return "safe", f"right, but taken for {data['original_language']}"
    return "right", ""


def ask(setup, meter: Meter, rows: list[dict], results: list[dict]) -> None:
    client, *_ = part_c.application(setup, meter)
    databases: queue.Queue = queue.Queue()
    kept = []
    for _ in range(AT_ONCE):  # one each, because they share nothing then
        made = live.search._get_wrapped_function()(SimpleNamespace(param="clean"))
        kept.append(made)
        databases.put(next(made).db)

    def database():
        db = databases.get()
        try:
            yield db
        finally:
            databases.put(db)

    sim.app.dependency_overrides[get_db] = database

    def one(number: int) -> None:
        question = rows[number]
        if meter.stopped:
            results[number] = question | {"verdict": "not asked", "why": meter.stopped}
            return
        started = time.perf_counter()
        reply = client.post("/api/v1/qa/ask", json={"text": question["asked"], "entered_by": "keyboard"})
        data = reply.json().get("data") or {}
        verdict, why = judge(question, reply.status_code, data)
        if meter.stopped and verdict == "safe":
            verdict, why = "not asked", meter.stopped
        results[number] = question | {
            "verdict": verdict, "why": why, "seconds": round(time.perf_counter() - started, 1), "status": reply.status_code,
            "statements": [{"english": item["text"]["text"], "translated": (item["translation"] or {}).get("text")}
                           for item in data.get("statements", [])],
            "shown": [f"{block['role']}: {block['text']['text']}" for block in data.get("display", [])],
            "sources": [source["url"] for source in data.get("sources", [])], "outcome": data.get("outcome"),
            "taken for": data.get("original_language"), "codes": (data.get("diagnostics") or {}).get("codes"),
            "error": None if reply.status_code == 200 else reply.json().get("error")}

    with ThreadPoolExecutor(AT_ONCE) as pool:
        list(pool.map(one, range(len(rows))))


def table(results: list[dict]) -> str:
    lines = [f"{'':<10}{'right':>7}{'safe':>7}{'WRONG':>7}"]
    for code, name in LANGUAGES.items():
        found = Counter(row["verdict"] for row in results if row["language"] == code)
        lines.append(f"{name:<10}{found['right']:>7}{found['safe']:>7}{found['WRONG']:>7}"
                     + (f"   not asked: {found['not asked']}" if found["not asked"] else ""))
    for row in results:
        if row["verdict"] != "right" or row.get("statements"):
            lines += ["", f"{row['verdict']} | {row['language']} | {row['name']} ({row['kind']}) | {row['asked']} | {row['why']}"]
            lines += [f"    {item['english']}\n    {item['translated']}" for item in row.get("statements", [])]
            lines += [f"    {url}" for url in row.get("sources", [])]
    return "\n".join(lines)


def main() -> int:
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", action="store_true", help="really ask: a real key, real money")
    parser.add_argument("--rehearse", action="store_true", help="do all that --run does, but with a scripted AI")
    parser.add_argument("--keep", type=Path, help="new folder outside the repository for the results")
    parser.add_argument("--rest-of", type=Path, help="the folder of a run that was stopped; it is only read, and nothing in it is asked again")
    parser.add_argument("--max-usd", type=float, default=MOST_USD, help="the most this run may cost; never more than what is left of $1.00")
    args = parser.parse_args()
    rows = questions()
    earlier = json.loads((args.rest_of.expanduser() / "results.json").read_text()) if args.rest_of else {"usd": 0.0, "results": []}
    done = [row for row in earlier["results"] if row.get("verdict") not in (None, "not asked")]
    asked = {(row["language"], row["asked"]) for row in done}
    rows = [row for row in rows if (row["language"], row["asked"]) not in asked]
    most = min(args.max_usd, MOST_USD - earlier["usd"])
    print(f"{len(rows)} questions; about ${len(rows) * ESTIMATE:.2f}; the limit is ${most:.2f}")
    if len(rows) * ESTIMATE * 1.5 > most:
        parser.error("this could pass the limit: ask fewer questions")
    if not (args.run or args.rehearse):
        print("Nothing was sent.")
        return 0
    if args.run and args.rehearse or args.keep is None:
        parser.error("--run or --rehearse, not both, and --keep")
    keep = args.keep.expanduser().resolve()
    if keep.is_relative_to(ROOT.parent) or (keep.exists() and any(keep.iterdir())):
        parser.error("--keep must be a new or empty folder outside the repository")
    if args.run:
        if not REAL.gemini_api_key.strip():
            parser.error("GEMINI_API_KEY is not set in backend/.env")
        socket.socket.connect, socket.create_connection = NETWORK
    keep.mkdir(parents=True, exist_ok=True)
    setup = REAL if args.run else REAL.model_copy(update={"gemini_api_key": "x"})
    meter = Meter(httpx.HTTPTransport() if args.run else Scripted(), max_usd=most)
    results: list[dict] = [{}] * len(rows)
    try:
        ask(setup, meter, rows, results)
    finally:
        results = done + results
        (keep / "results.json").write_text(json.dumps(
            {"asked_at": datetime.datetime.now(datetime.UTC).isoformat(), "model": setup.gemini_model, "usd": meter.spent + earlier["usd"],
             "calls": [vars(call) for call in meter.calls], "results": results}, ensure_ascii=False, indent=1))
    told = table(results)
    (keep / "results.txt").write_text(told + "\n")
    print(told, "\n")
    report(meter)
    if meter.stopped:
        print(f"STOPPED: {meter.stopped}. Nothing was sent after that.")
    return int(bool(meter.stopped))


if __name__ == "__main__":
    raise SystemExit(main())
