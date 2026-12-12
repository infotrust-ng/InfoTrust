"""Reproducible Track 1 evaluation (offline, deterministic, no provider calls).

Run from backend/:  python tests/evals/track1/run_track1_eval.py [heldout|heldout_v2] > results.json

Datasets
- official/misinformation_claims_synthetic.jsonl: the organisers' starter set
  (Rise-Networks-AI-Labs/-AI4Elections-Hackathon @ 47ea94a, CC BY 4.0). Its labels
  are truth labels from 9 templates; "pcm" rows are English text. Used only as a
  triage workflow check, never as evidence of real-world accuracy.
- heldout/*.jsonl: written blind by an independent agent; agent labels, not
  human-verified. Never used to tune rules (rules frozen before first run).
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from app.services.claim_matching import MATCH_THRESHOLD, compare  # noqa: E402
from app.services.claim_triage import TRIAGE_VERSION, triage_claim  # noqa: E402

BANDS = ["low", "normal", "high", "urgent"]


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def prf(pairs: list[tuple[bool, bool]]) -> dict:
    tp = sum(1 for g, p in pairs if g and p)
    fp = sum(1 for g, p in pairs if not g and p)
    fn = sum(1 for g, p in pairs if g and not p)
    tn = sum(1 for g, p in pairs if not g and not p)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (0.0 if tp == 0 and (fp or fn) else None)
    r = lambda x: None if x is None else round(x, 3)  # noqa: E731
    return {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": r(precision), "recall": r(recall), "f1": r(f1),
            "accuracy": r((tp + tn) / len(pairs)) if pairs else None,
            "recall_ci95": wilson(tp, tp + fn)}


def reads_to_find(order: list[dict], target, fractions=(0.5, 0.8, 1.0)) -> dict:
    total = sum(1 for x in order if target(x))
    out, found = {}, 0
    marks = {f: math.ceil(f * total) for f in fractions}
    for i, item in enumerate(order, start=1):
        if target(item):
            found += 1
            for f, need in marks.items():
                if found == need and f"{int(f * 100)}%" not in out:
                    out[f"{int(f * 100)}%"] = i
    return {"targets": total, **out}


def official_eval() -> dict:
    rows = load(HERE / "official" / "misinformation_claims_synthetic.jsonl")
    for r in rows:
        t = triage_claim(r["text"], synthetic_media_attached=bool(r["synthetic_media_attached"]))
        r["_t"] = t
    by_lang = defaultdict(list)
    for r in rows:
        pair = (r["label"] != "unverifiable", r["_t"].checkworthy)
        by_lang[r["language"]].append(pair)
        by_lang["all"].append(pair)
    harmful = lambda r: r["label"] in {"false", "misleading"}  # noqa: E731
    fifo = sorted(rows, key=lambda r: r["claim_id"])
    spread = sorted(rows, key=lambda r: (-r["spread_score"], r["claim_id"]))
    triage = sorted(rows, key=lambda r: (-r["_t"].score, r["claim_id"]))
    false_only = lambda r: r["label"] == "false"  # noqa: E731
    return {
        "dataset": "official starter misinformation_claims_synthetic.jsonl (n=300, 207 unique texts, 9 templates)",
        "caveat": "Template data: rules can match templates; not evidence of real-world performance. 'pcm' rows are English.",
        "checkworthy_proxy": "gold = label != 'unverifiable'",
        "checkworthy_by_language": {k: prf(v) for k, v in sorted(by_lang.items())},
        "simulated_time_to_triage_reads": {
            "target": "claims labelled false or misleading (harmful if believed)",
            "fifo": reads_to_find(fifo, harmful), "spread_score_desc": reads_to_find(spread, harmful),
            "infotrust_priority": reads_to_find(triage, harmful),
        },
        "simulated_time_to_triage_false_only": {
            "fifo": reads_to_find(fifo, false_only), "spread_score_desc": reads_to_find(spread, false_only),
            "infotrust_priority": reads_to_find(triage, false_only),
        },
        "priority_band_by_truth_label": {
            lab: {b: sum(1 for r in rows if r["label"] == lab and r["_t"].band == b) for b in BANDS}
            for lab in ["false", "misleading", "true", "unverifiable"]},
        "abstention_note": "Verdict pipeline not run: fictional LGAs have no approved evidence, so every claim would abstain (UNVERIFIED/REVIEW_REQUIRED) by design.",
    }


SET = HERE / (sys.argv[1] if len(sys.argv) > 1 else "heldout")


def heldout_triage() -> dict:
    rows = load(SET / "triage_heldout.jsonl")
    out: dict = {"n": len(rows)}
    per_lang_cw, per_lang_rel = defaultdict(list), defaultdict(list)
    kind_hits, band_exact, band_within1 = defaultdict(list), defaultdict(list), defaultdict(list)
    confusion = defaultdict(lambda: defaultdict(int))
    failures = []
    for r in rows:
        t = triage_claim(r["text"], language=r["language"] if r["language"] != "mixed" else None)
        r["_t"] = t
        for lang in (r["language"], "all"):
            per_lang_cw[lang].append((bool(r["checkworthy"]), t.checkworthy))
            per_lang_rel[lang].append((bool(r["electoral_relevant"]), t.electoral_relevant))
            kind_hits[lang].append(r["kind"] == t.kind)
            gi, pi = BANDS.index(r["harm_priority"]), BANDS.index(t.band)
            band_exact[lang].append(gi == pi)
            band_within1[lang].append(abs(gi - pi) <= 1)
        confusion[r["harm_priority"]][t.band] += 1
        if bool(r["checkworthy"]) != t.checkworthy or abs(BANDS.index(r["harm_priority"]) - BANDS.index(t.band)) > 1:
            failures.append({"id": r["id"], "language": r["language"], "gold_kind": r["kind"], "pred_kind": t.kind,
                             "gold_checkworthy": r["checkworthy"], "pred_checkworthy": t.checkworthy,
                             "gold_priority": r["harm_priority"], "pred_band": t.band, "score": t.score})
    rate = lambda v: {"n": len(v), "rate": round(sum(v) / len(v), 3), "ci95": wilson(sum(v), len(v))}  # noqa: E731
    out["checkworthy_by_language"] = {k: prf(v) for k, v in sorted(per_lang_cw.items())}
    out["electoral_relevance_by_language"] = {k: prf(v) for k, v in sorted(per_lang_rel.items())}
    out["kind_accuracy_by_language"] = {k: rate(v) for k, v in sorted(kind_hits.items())}
    out["priority_band_exact_by_language"] = {k: rate(v) for k, v in sorted(band_exact.items())}
    out["priority_band_within_one_by_language"] = {k: rate(v) for k, v in sorted(band_within1.items())}
    out["priority_confusion_gold_to_pred"] = {g: dict(v) for g, v in confusion.items()}
    order_fifo = sorted(rows, key=lambda r: r["id"])
    order_tri = sorted(rows, key=lambda r: (-r["_t"].score, r["id"]))
    urgent = lambda r: r["harm_priority"] == "urgent"  # noqa: E731
    urgent_high = lambda r: r["harm_priority"] in {"urgent", "high"}  # noqa: E731
    out["simulated_time_to_triage_reads"] = {
        "urgent": {"fifo_id_order": reads_to_find(order_fifo, urgent), "infotrust_priority": reads_to_find(order_tri, urgent)},
        "urgent_or_high": {"fifo_id_order": reads_to_find(order_fifo, urgent_high), "infotrust_priority": reads_to_find(order_tri, urgent_high)},
        "caveat": "FIFO order here is the author's id order, a proxy for arrival order.",
    }
    out["failures"] = failures
    return out


def heldout_matching() -> dict:
    rows = load(SET / "matching_heldout.jsonl")
    anchors = {}
    for r in rows:
        anchors[r["anchor_id"]] = r["anchor"]
    pairs_by_var, pairs_by_lang = defaultdict(list), defaultdict(list)
    failures = []
    ranks = []
    false_top1 = []
    for r in rows:
        c = compare(r["anchor"], r["candidate"])  # anchor language: English
        pred = bool(c["equivalent"])
        gold = bool(r["equivalent"])
        pairs_by_var[r["variation"]].append((gold, pred))
        pairs_by_var["all"].append((gold, pred))
        pairs_by_lang[r["candidate_language"]].append((gold, pred))
        if gold != pred:
            failures.append({"id": r["id"], "variation": r["variation"], "language": r["candidate_language"],
                             "gold": gold, "pred": pred, "similarity": c["similarity"], "differences": c["differences"]})
        # Retrieval view: rank all anchors for this candidate; vetoed anchors are dropped.
        scored = []
        for aid, text in anchors.items():
            cc = compare(text, r["candidate"])
            if cc["equivalent"]:
                scored.append((cc["similarity"], aid))
        scored.sort(reverse=True)
        ranked = [aid for _, aid in scored]
        if gold:
            ranks.append(ranked.index(r["anchor_id"]) + 1 if r["anchor_id"] in ranked else None)
        else:
            false_top1.append(bool(ranked) and ranked[0] == r["anchor_id"])
    found = [x for x in ranks if x]
    n = len(ranks)
    retrieval = {
        "queries_with_true_match": n,
        "recall_at_1": round(sum(1 for x in found if x <= 1) / n, 3),
        "recall_at_3": round(sum(1 for x in found if x <= 3) / n, 3),
        "mrr": round(sum(1 / x for x in found) / n, 3),
        "precision_at_1_when_returned": None,
        "hard_negative_false_match_rate": round(sum(false_top1) / len(false_top1), 3) if false_top1 else None,
        "hard_negatives": len(false_top1),
    }
    neg = [p for g, p in pairs_by_var.get("negation_flip", [])]
    return {
        "n_pairs": len(rows), "threshold": MATCH_THRESHOLD,
        "equivalence_overall": prf(pairs_by_var["all"]),
        "equivalence_by_variation": {k: prf(v) for k, v in sorted(pairs_by_var.items()) if k != "all"},
        "equivalence_by_candidate_language": {k: prf(v) for k, v in sorted(pairs_by_lang.items())},
        "negation_sensitivity": {"negation_flip_pairs": len(neg), "wrongly_matched": sum(neg)},
        "retrieval_against_10_anchors": retrieval,
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps({"triage_version": TRIAGE_VERSION, "set": SET.name, "official": official_eval(),
                      "heldout_triage": heldout_triage(), "heldout_matching": heldout_matching()},
                     indent=1, ensure_ascii=False))
