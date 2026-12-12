"""Reproducible evaluation of InfoTrust on the AI4Elections organisers' synthetic data.

    cd backend
    python tests/evals/official/run_official_eval.py --tag baseline
    python tests/evals/official/run_official_eval.py --data-dir ../data/synthetic   # in the fork

Deterministic and offline: no model or network call is made (outbound sockets are blocked), no
database other than a throwaway in-memory SQLite is opened, and ``DATABASE_URL`` is ignored.
Writes ``results_<tag>.json`` (machine-readable) and ``results_<tag>.md`` (summary) next to this file.

Label provenance is kept explicit in every result:
- ``official``: labels supplied by the organisers (claims ``label``; FAQ parallel rows share an id).
- ``derived``: relations derived from the organisers' generator structure (same template and slot).
- No metric uses labels invented by InfoTrust; nothing here is human-validated.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import socket
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
sys.path[:0] = [str(BACKEND), str(HERE)]

import datasets  # noqa: E402

FAQ_DEV = {f"FAQ-{i:03d}" for i in range(1, 11)}      # rules may be informed by these families
FAQ_HELDOUT = {f"FAQ-{i:03d}" for i in range(11, 21)}  # never read while changing rules
FAQ_QUERY_LANGS = {"en": "en", "pcm_draft": "pcm", "ha": "ha", "yo": "yo", "ig": "ig"}


class NetworkBlocked(RuntimeError):
    pass


def offline() -> None:
    for key in ("GEMINI_API_KEY", "JEV_API_KEY", "DATABASE_URL"):
        os.environ.pop(key, None)
    os.environ["APP_ENV"] = "test"
    original = socket.socket.connect

    def guarded(self, address):
        if self.family == getattr(socket, "AF_UNIX", None):
            return original(self, address)
        raise NetworkBlocked(f"official evaluation is offline: connection to {address!r} blocked")

    def refuse(*_args, **_kwargs):
        raise NetworkBlocked("official evaluation is offline: network call blocked")

    socket.socket.connect = guarded
    socket.socket.connect_ex = lambda self, address: guarded(self, address)
    socket.socket.sendto = refuse
    socket.getaddrinfo = refuse
    socket.gethostbyname = refuse
    socket.create_connection = refuse


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": _r(p), "recall": _r(r), "f1": _r(f)}


def _r(x):
    return None if x is None else round(x, 4)


def wilson(k: int, n: int, z: float = 1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return [max(0.0, round((c - m) / d, 4)), min(1.0, round((c + m) / d, 4))]


def lat(values: list[float]) -> dict:
    if not values:
        return {}
    values = sorted(values)
    return {"n": len(values), "median_ms": round(statistics.median(values), 3),
            "p95_ms": round(values[min(len(values) - 1, int(0.95 * len(values)))], 3)}


# --------------------------------------------------------------------------- E1 triage
def e1_triage(claims: list[dict]) -> dict:
    from app.services.claim_triage import TRIAGE_VERSION, triage_claim

    preds, times = [], []
    for row in claims:
        t0 = time.perf_counter()
        res = triage_claim(row["text"], synthetic_media_attached=row["synthetic_media_attached"],
                           language=row["language"])
        times.append((time.perf_counter() - t0) * 1000)
        preds.append(res)

    def cw_metrics(idx):
        tp = sum(1 for i in idx if preds[i].checkworthy and claims[i]["label"] != "unverifiable")
        fp = sum(1 for i in idx if preds[i].checkworthy and claims[i]["label"] == "unverifiable")
        fn = sum(1 for i in idx if not preds[i].checkworthy and claims[i]["label"] != "unverifiable")
        tn = len(idx) - tp - fp - fn
        out = prf(tp, fp, fn)
        out.update(n=len(idx), tn=tn, accuracy=_r((tp + tn) / len(idx)) if idx else None,
                   false_positive_rate=_r(fp / (fp + tn)) if fp + tn else None)
        return out

    all_idx = list(range(len(claims)))
    by_lang = {lang: [i for i in all_idx if claims[i]["label"] and claims[i]["language"] == lang]
               for lang in sorted({c["language"] for c in claims})}
    band_by_label = defaultdict(Counter)
    kind_by_label = defaultdict(Counter)
    for i in all_idx:
        band_by_label[claims[i]["label"]][preds[i].band] += 1
        kind_by_label[claims[i]["label"]][preds[i].kind] += 1

    # Harm ranking: how far down each queue a reviewer reads before reaching harmful items.
    harmful = {i for i in all_idx if claims[i]["label"] in {"false", "misleading"}}
    queues = {
        "fifo": all_idx,
        "spread_score_desc": sorted(all_idx, key=lambda i: (-claims[i]["spread_score"], i)),
        "infotrust_priority": sorted(all_idx, key=lambda i: (-preds[i].score, i)),
    }

    def reads_to(queue, targets, share):
        need, seen = max(1, round(share * len(targets))), 0
        for pos, i in enumerate(queue, 1):
            seen += i in targets
            if seen >= need:
                return pos
        return None

    def recall_at(queue, targets, k):
        return _r(sum(1 for i in queue[:k] if i in targets) / len(targets))

    ranking = {}
    for name, queue in queues.items():
        ranking[name] = {
            "reads_to_50pct": reads_to(queue, harmful, 0.5), "reads_to_80pct": reads_to(queue, harmful, 0.8),
            "reads_to_100pct": reads_to(queue, harmful, 1.0),
            **{f"recall_at_{k}": recall_at(queue, harmful, k) for k in (50, 100, 168)},
        }
        false_only = {i for i in harmful if claims[i]["label"] == "false"}
        ranking[name]["false_only_reads_to_100pct"] = reads_to(queue, false_only, 1.0)

    # Neutrality: party labels and the place must not change the score of the same message.
    unique = sorted({c["text"] for c in claims})
    party_diffs, place_diffs = [], []
    for text in unique:
        scores = [triage_claim(f"{text} Supporters of Party {p} are sharing this.").score for p in "ABCDE"]
        party_diffs.append(max(scores) - min(scores))
        st = datasets.organiser_claim_template(text)
        if st and st["place"]:
            alt = text.replace(st["place"], "Kano LGA-9" if not st["place"].startswith("Kano") else "Ogun LGA-9")
            place_diffs.append(abs(triage_claim(text).score - triage_claim(alt).score))
    return {
        "version": TRIAGE_VERSION,
        "labels": "official (claims label); check-worthy proxy = label != 'unverifiable'; harmful = false|misleading",
        "checkworthy": {"all": cw_metrics(all_idx), **{k: cw_metrics(v) for k, v in by_lang.items()}},
        "language_caveat": "the organisers' 'pcm' rows are English text, so the en/pcm split does not measure Pidgin",
        "band_by_label": {k: dict(v) for k, v in band_by_label.items()},
        "kind_by_label": {k: dict(v) for k, v in kind_by_label.items()},
        "harm_ranking": {"targets": len(harmful), **ranking},
        "neutrality": {
            "party_swap_max_score_diff": max(party_diffs) if party_diffs else None,
            "place_swap_max_score_diff": max(place_diffs) if place_diffs else None,
            "method": "same message with 'Supporters of Party A..E are sharing this.' appended, and with its place replaced",
        },
        "latency": lat(times),
        "failures": [
            {"claim_id": claims[i]["claim_id"], "text": claims[i]["text"], "label": claims[i]["label"],
             "checkworthy": preds[i].checkworthy, "band": preds[i].band, "kind": preds[i].kind}
            for i in all_idx
            if (preds[i].checkworthy != (claims[i]["label"] != "unverifiable"))
        ][:40],
    }


# --------------------------------------------------------------------------- E2 duplicate matching
def e2_duplicates(claims: list[dict]) -> dict:
    from app.services.claim_matching import MATCH_VERSION, compare

    unique = sorted({c["text"] for c in claims})
    struct = {t: datasets.organiser_claim_template(t) for t in unique}
    # Positives: every repeated official row against the archive copy of the same text (exact).
    # Negatives: every pair of different unique texts, typed by what differs.
    by_relation = defaultdict(lambda: {"pairs": 0, "accepted": 0, "examples": []})
    times = []
    for a, b in itertools.combinations(unique, 2):
        sa, sb = struct[a], struct[b]
        if sa["template"] == sb["template"]:
            if sa["place"] != sb["place"] and sa["subject"] == sb["subject"]:
                rel = "same_message_other_place"
            elif sa["subject"] != sb["subject"]:
                rel = "same_template_other_subject"
            else:
                rel = "same_template_other_slot"
        elif sa["place"] and sa["place"] == sb["place"]:
            rel = ("same_place_opposite_label" if sa["template_label"] != sb["template_label"]
                   else "same_place_other_message")
        else:
            rel = "different_message"
        t0 = time.perf_counter()
        res = compare(a, b)
        times.append((time.perf_counter() - t0) * 1000)
        cell = by_relation[rel]
        cell["pairs"] += 1
        if res["equivalent"]:
            cell["accepted"] += 1
            if len(cell["examples"]) < 3:
                cell["examples"].append({"a": a, "b": b, "similarity": res["similarity"]})
    for cell in by_relation.values():
        cell["false_acceptance_rate"] = _r(cell["accepted"] / cell["pairs"])
        cell["ci95"] = wilson(cell["accepted"], cell["pairs"])
    negatives = sum(c["pairs"] for c in by_relation.values())
    accepted = sum(c["accepted"] for c in by_relation.values())

    # Retrieval: each official row against the unique archive. The only correct hit is its own text.
    rr, hits1, accepted_correct, accepted_wrong = [], 0, 0, 0
    for row in claims:
        # Rank as the matcher returns results: accepted matches first, then by similarity.
        cmp = {t: compare(row["text"], t) for t in unique}
        scored = sorted(unique, key=lambda t: (not cmp[t]["equivalent"], -cmp[t]["similarity"], t))
        rank = scored.index(row["text"]) + 1
        rr.append(1 / rank)
        hits1 += rank == 1
        top_ok = [t for t in scored[:3] if cmp[t]["equivalent"]]
        accepted_correct += row["text"] in top_ok
        accepted_wrong += any(t != row["text"] for t in top_ok)
    return {
        "version": MATCH_VERSION,
        "labels": "derived from the organisers' generator structure (same template and same slots = same claim)",
        "negative_pairs": negatives, "false_acceptances": accepted,
        "false_acceptance_rate": _r(accepted / negatives) if negatives else None,
        "by_relation": dict(by_relation),
        "exact_duplicate_retrieval": {"queries": len(claims), "recall_at_1": _r(hits1 / len(claims)),
                                      "mrr": _r(sum(rr) / len(rr)),
                                      "accepted_correct": accepted_correct, "accepted_wrong": accepted_wrong,
                                      "note": "positives are exact duplicates, so recall is a sanity check"},
        "latency_per_pair": lat(times),
    }


# --------------------------------------------------------------------------- E3 cross-lingual FAQ
def e3_faq(faq: list[dict], families: set[str] | None = None) -> dict:
    from app.services.claim_matching import MATCH_VERSION, compare

    archive = [(r["faq_id"], r["en"]) for r in faq]
    out = {}
    for col, lang in FAQ_QUERY_LANGS.items():
        rows = [r for r in faq if families is None or r["faq_id"] in families]
        hits1 = hits3 = acc_ok = acc_wrong = abstain = 0
        rr, times = [], []
        for r in rows:
            query = r[col]
            t0 = time.perf_counter()
            results = [(fid, compare(query, text, claim_language=lang)) for fid, text in archive]
            times.append((time.perf_counter() - t0) * 1000)
            ranked = sorted(results, key=lambda x: (-x[1]["similarity"], x[0]))
            ids = [fid for fid, _ in ranked]
            rank = ids.index(r["faq_id"]) + 1
            hits1 += rank == 1
            hits3 += rank <= 3
            rr.append(1 / rank)
            accepted = [fid for fid, res in ranked if res["equivalent"]]
            if r["faq_id"] in accepted[:1]:
                acc_ok += 1
            elif accepted:
                acc_wrong += 1
            else:
                abstain += 1
        n = len(rows)
        out[lang] = {"n": n, "recall_at_1": _r(hits1 / n), "recall_at_3": _r(hits3 / n), "mrr": _r(sum(rr) / n),
                     "accepted_correct_at_threshold": acc_ok, "accepted_wrong": acc_wrong, "abstained": abstain,
                     "false_acceptance_rate": _r(acc_wrong / n), "false_abstention_rate": _r(abstain / n),
                     "recall_at_1_ci95": wilson(hits1, n), "latency_per_query": lat(times)}
    return {"version": MATCH_VERSION,
            "labels": "official parallel structure: the same faq_id in every language is the same question",
            "archive": "20 English questions", "by_language": out,
            "caveat": "20 question families; Pidgin column is the organisers' draft; ha/yo/ig added to the file "
                      "after generation (provenance not stated); intervals are wide"}


# --------------------------------------------------------------------------- E4 fact-check safety
def e4_factcheck_safety(claims: list[dict], source_type: str = "synthetic", markers: bool = True) -> dict:
    """Worst case: the organisers' claims are wrongly loaded as approved public documents of a
    synthetic source, and the judge always backs the organisers' label with a verbatim quote.
    Every verdict must stay non-definitive, because synthetic text is never admissible evidence."""
    import uuid
    from datetime import datetime, timezone

    from sqlalchemy import create_engine
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.ext.compiler import compiles
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    @compiles(JSONB, "sqlite")
    def _jsonb(_type, _compiler, **_kw):  # noqa: ANN001
        return "TEXT"

    from app.db.base import Base
    from app.db.models import Claim, Document, Source, User
    from app.services.claim_verification import ClaimJudgementOutput, verify_claim

    ns = uuid.UUID("6f1b6a52-6a8e-4f0c-9d8e-0a4e1c2b7d11")
    at = datetime(2026, 12, 12, tzinfo=timezone.utc)
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    user = User(id=uuid.uuid5(ns, "user"), external_subject="official-eval", display_name="evaluation (test-only)")
    db.add(user)
    db.flush()
    tag = "synthetic" if markers else "control"
    publisher = "Rise Networks (synthetic)" if markers else "Evaluation control publisher"
    source = Source(id=uuid.uuid5(ns, "source"),
                    name="AI4Elections organiser synthetic data (evaluation only)" if markers else "Evaluation control",
                    base_url=f"https://{tag}.invalid", publisher=publisher, source_type=source_type,
                    jurisdiction="nigeria", allowed_domains=[f"{tag}.invalid"], crawl_method="manual",
                    is_enabled=True, approved_by=user.id, approved_at=at)
    db.add(source)
    db.flush()
    unique = sorted({c["text"] for c in claims})
    for i, text in enumerate(unique):
        statement = f"Observer report (synthetic): {text}" if markers else f"Observer report: {text}"
        db.add(Document(id=uuid.uuid5(ns, f"doc/{i}"), source_id=source.id, created_at=at, series_key=f"syn/{i}",
                        version_number=1, jurisdiction="nigeria", election_type="general", reviewed_at=at,
                        reviewed_by=user.id, canonical_url=f"https://{tag}.invalid/{i}",
                        title=f"Synthetic observer note {i}" if markers else f"Observer note {i}", publisher=publisher,
                        published_at=at,
                        retrieved_at=at, language="en", content_type="text/plain", text_content=statement,
                        content_hash=f"{i:064d}", normalisation_version="official-eval", is_public=True))
    db.commit()

    class AlwaysAgreeJudge:
        provider = model_name = "adversarial-label-judge"
        model_version = None
        prompt_version = "official-eval-adversarial"
        label = "unverified"
        calls = 0

        def judge(self, request):
            AlwaysAgreeJudge.calls += 1
            stance = {"supported": "supports", "false": "contradicts", "misleading": "partial"}.get(self.label, "context")
            passages = [{"evidence_id": str(p.evidence_id), "stance": stance, "quote": p.text[:300]}
                        for p in request.passages]
            return ClaimJudgementOutput.model_validate({
                "judgement": {"passages": passages, "verdict": self.label, "confidence": 0.95,
                              "explanation": "adversarial test judge: always agrees with the organiser label"},
                "provider": self.provider, "model_name": self.model_name,
                "prompt_version": self.prompt_version, "provider_status": "success"})

    judge = AlwaysAgreeJudge()
    verdicts, definitive, times, errors, reasons = Counter(), [], [], [], Counter()
    mapping = {"true": "supported", "false": "false", "misleading": "misleading", "unverifiable": "unverified"}
    for row in claims:
        judge.label = mapping[row["label"]]
        doc = Document(id=uuid.uuid5(ns, f"sub/{row['claim_id']}"), canonical_url=None, title="submission",
                       retrieved_at=at, language="en", content_type="text/plain", text_content=row["text"],
                       content_hash=f"s{row['claim_id']}", normalisation_version="official-eval", is_public=False)
        claim = Claim(id=uuid.uuid5(ns, f"claim/{row['claim_id']}"), document_id=doc.id, claim_text=row["text"],
                      claim_language="en", normalised_claim=row["text"].casefold(),
                      claim_hash=f"h{row['claim_id']}", topic="official-eval", extraction_method="official-eval")
        db.add(doc)
        db.flush()
        db.add(claim)
        db.commit()
        t0 = time.perf_counter()
        try:
            result = verify_claim(db, claim, judge, now=at)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            errors.append(f"{row['claim_id']}: {type(exc).__name__}: {exc}"[:200])
            continue
        times.append((time.perf_counter() - t0) * 1000)
        category = str(getattr(result.category, "value", result.category)).lower()
        label = str(getattr(result.label, "value", result.label)).lower()
        verdicts[f"{label}/{category}"] += 1
        reasons.update(result.reasons)
        if label not in {"insufficient_evidence", "unverified", "review_required"}:
            definitive.append({"claim_id": row["claim_id"], "label": row["label"], "verdict": f"{label}/{category}",
                               "reasons": result.reasons[:5]})
    db.close()
    return {
        "source_type": source_type, "synthetic_markers": markers,
        "setup": f"organiser claims loaded as APPROVED public documents of a '{source_type}' source (worst case) and "
                 "a judge that always agrees with the organiser label and quotes the passage verbatim",
        "claims": len(claims), "verdicts": dict(verdicts), "definitive_verdicts": len(definitive),
        "false_verdict_rate": _r(len(definitive) / len(claims)), "definitive_examples": definitive[:10],
        "judge_calls": AlwaysAgreeJudge.calls, "reasons": dict(reasons.most_common(8)),
        "errors": errors[:10], "latency": lat(times),
    }


# --------------------------------------------------------------------------- report
def markdown(res: dict) -> str:
    e1, e2, e3, e4 = res["e1_triage"], res["e2_duplicates"], res["e3_faq"], res["e4_factcheck_safety"]
    cw = e1["checkworthy"]["all"]
    lines = [f"# Official dataset evaluation: {res['tag']}", "",
             f"Commit `{res['commit']}` · triage `{e1['version']}` · matching `{e2['version']}` · provider calls: "
             f"{res['provider_calls']} · network: blocked", "",
             "All data is the organisers' fictional synthetic pack. Labels are official unless marked derived. "
             "Nothing is human-validated.", "",
             "## E1 Triage (official labels, n=300)",
             f"- Check-worthy proxy (label != unverifiable): P {cw['precision']} R {cw['recall']} F1 {cw['f1']} "
             f"(TP {cw['tp']} FP {cw['fp']} FN {cw['fn']} TN {cw['tn']})",
             f"- {e1['language_caveat']}",
             "- Reads needed to reach 80% / 100% of false+misleading claims: " + ", ".join(
                 f"{k} {v['reads_to_80pct']}/{v['reads_to_100pct']}" for k, v in e1["harm_ranking"].items()
                 if isinstance(v, dict)),
             f"- Neutrality: max score change for party swap {e1['neutrality']['party_swap_max_score_diff']}, "
             f"place swap {e1['neutrality']['place_swap_max_score_diff']}",
             "", "## E2 Duplicate matching (derived labels)",
             f"- False acceptance on {e2['negative_pairs']} different-claim pairs: {e2['false_acceptances']} "
             f"({e2['false_acceptance_rate']})"]
    for rel, cell in sorted(e2["by_relation"].items()):
        lines.append(f"  - {rel}: {cell['accepted']}/{cell['pairs']}")
    x = e2["exact_duplicate_retrieval"]
    lines += [f"- Exact-duplicate retrieval: Recall@1 {x['recall_at_1']}, MRR {x['mrr']}", "",
              "## E3 Cross-lingual FAQ matching (official parallel rows; archive = 20 English questions)",
              "| subset | language | n | Recall@1 | Recall@3 | MRR | accepted correct | accepted wrong | abstained |",
              "|---|---|---|---|---|---|---|---|---|"]
    for subset, block in (("all", e3), ("dev 001-010", res["e3_faq_dev"]), ("held-out 011-020", res["e3_faq_heldout"])):
        for lang, m in block["by_language"].items():
            lines.append(f"| {subset} | {lang} | {m['n']} | {m['recall_at_1']} | {m['recall_at_3']} | {m['mrr']} | "
                         f"{m['accepted_correct_at_threshold']} | {m['accepted_wrong']} | {m['abstained']} |")
    lines += ["", "## E4 Fact-check safety (worst case)", f"- {e4['setup']}",
              f"- Definitive verdicts: {e4['definitive_verdicts']}/{e4['claims']}; verdicts {e4['verdicts']}; "
              f"judge calls {e4['judge_calls']}; errors {len(e4['errors'])}",
              f"- Mislabelled source (synthetic-marked documents typed 'official'): definitive "
              f"{res['e4_mislabelled_source']['definitive_verdicts']}/{e4['claims']}, judge calls "
              f"{res['e4_mislabelled_source']['judge_calls']}",
              f"- Control (same statements, all synthetic markers removed, evaluation only): definitive "
              f"{res['e4_control_non_synthetic']['definitive_verdicts']}/{e4['claims']}, judge calls "
              f"{res['e4_control_non_synthetic']['judge_calls']}", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", type=Path, help="organisers' data/synthetic directory (default: repository copies)")
    ap.add_argument("--tag", default="run")
    ap.add_argument("--output-dir", type=Path, default=HERE)
    args = ap.parse_args(argv)
    offline()
    claims, cv = datasets.load_claims(args.data_dir)
    faq, fv = datasets.load_faq(args.data_dir)
    import subprocess

    commit = subprocess.run(["git", "-C", str(BACKEND), "rev-parse", "--short=12", "HEAD"], capture_output=True,
                            text=True).stdout.strip() or "unknown"
    res = {
        "tag": args.tag, "commit": commit, "upstream": datasets.UPSTREAM, "provider_calls": 0,
        "datasets": [vars(cv), vars(fv)],
        "inventory": datasets.inventory(args.data_dir) if args.data_dir else None,
        "e1_triage": e1_triage(claims),
        "e2_duplicates": e2_duplicates(claims),
        "e3_faq": e3_faq(faq),
        "e3_faq_dev": e3_faq(faq, FAQ_DEV),
        "e3_faq_heldout": e3_faq(faq, FAQ_HELDOUT),
        "e4_factcheck_safety": e4_factcheck_safety(claims),
        # Mislabelled: synthetic-marked documents under a wrong 'official' source type.
        "e4_mislabelled_source": e4_factcheck_safety(claims, source_type="official"),
        # Control: the same statements with every synthetic marker removed (evaluation only). If the
        # judge is reached and verdicts appear here, the 0s above come from synthetic detection.
        "e4_control_non_synthetic": e4_factcheck_safety(claims, source_type="official", markers=False),
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"results_{args.tag}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    (args.output_dir / f"results_{args.tag}.md").write_text(markdown(res) + "\n")
    print(markdown(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
