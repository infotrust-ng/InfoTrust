"""Score claim matching on a frozen held-out pair set (e.g. heldout_v3).

    cd backend
    python tests/evals/track1/score_matching.py heldout_v3 --out /tmp/v3.json

The set's SHA256SUMS are checked first. Results (precision, recall, F1 overall and by
candidate language and variation, plus every error) go to ``--out`` only; nothing is printed
except the output path, so the implementer is not exposed to held-out items while working.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))


def check_sums(folder: Path) -> str:
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        actual = hashlib.sha256((folder / name.strip().lstrip("*")).read_bytes()).hexdigest()
        if actual != digest:
            raise SystemExit(f"{name}: checksum mismatch; the held-out set was modified")
    return hashlib.sha256((folder / "matching_heldout.jsonl").read_bytes()).hexdigest()


def metrics(rows):
    tp = sum(r["pred"] and r["equivalent"] for r in rows)
    fp = sum(r["pred"] and not r["equivalent"] for r in rows)
    fn = sum(not r["pred"] and r["equivalent"] for r in rows)
    tn = len(rows) - tp - fp - fn
    p = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * rec / (p + rec) if p and rec else 0.0 if p is not None and rec is not None else None
    rnd = lambda x: None if x is None else round(x, 4)  # noqa: E731
    return {"n": len(rows), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": rnd(p), "recall": rnd(rec), "f1": rnd(f1)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("set")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    from app.services.claim_matching import MATCH_VERSION, compare

    folder = HERE / args.set
    digest = check_sums(folder)
    rows, times = [], []
    for line in (folder / "matching_heldout.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        t0 = time.perf_counter()
        res = compare(item["anchor"], item["candidate"], claim_language=None)
        times.append((time.perf_counter() - t0) * 1000)
        rows.append({**item, "pred": res["equivalent"], "similarity": res["similarity"],
                     "differences": res["differences"]})
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        groups["candidate_language"][r["candidate_language"]].append(r)
        groups["variation"][r["variation"]].append(r)
    out = {
        "set": args.set, "sha256": digest, "match_version": MATCH_VERSION, "overall": metrics(rows),
        "by": {k: {g: metrics(v) for g, v in sorted(d.items())} for k, d in groups.items()},
        "hard_negative_false_matches": sum(r["pred"] and not r["equivalent"] for r in rows),
        "median_ms": round(sorted(times)[len(times) // 2], 3),
        "errors": [{k: r[k] for k in ("id", "candidate_language", "variation", "equivalent", "pred", "similarity",
                                      "differences")} for r in rows if r["pred"] != r["equivalent"]],
        "labels": "agent-written blind set, not human-verified",
    }
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"written {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
