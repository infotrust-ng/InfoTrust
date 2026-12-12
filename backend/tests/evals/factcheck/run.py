#!/usr/bin/env python3
"""Independent fact-check acceptance benchmark (agent BENCH).

Builds an isolated in-memory SQLite database from the evidence snapshot (full text is
private: set INFOTRUST_FACTCHECK_SNAPSHOT, see snapshot_source.py): the 7
APPROVE-CANDIDATE INEC documents are marked approved/public/current under a test-only
source (SIMULATED approval); the 10 WITHHOLD documents are loaded unapproved so any
use of them is detected. The demo database is never opened.

Claims (``claims.json``):
  --claims-mode retrieval   QA retrieval + evidence gate on the claim text (no verdicts)
  --claims-mode verifier    ``app.services.claim_verification`` entry point (verdicts)
  --claims-mode oracle      expected labels fed back (metric self-test only)
  --claims-mode auto        verifier if an entry point is discoverable, else retrieval
Questions (``questions.json``): QA retrieval + evidence gate (gate-only, no generation).

Providers: offline by default. Outbound network is blocked by a socket guard and
provider keys are blanked. The verifier gets ``OfflineProvider`` (every call raises
``OfflineProviderError``) or ``RecordedProvider`` (``--recordings``). ``--live`` lifts the
guard and caps outbound HTTP requests with ``--max-calls`` (orchestrator only).

Run from backend/:
    PYTHONPATH=.:.. python tests/evals/factcheck/run.py --claims-mode auto
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import inspect
import json
import math
import os
import socket
import statistics
import sys
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
REPO = BACKEND.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

AS_OF = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
SIMULATED_APPROVAL_AT = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)
K = 8
CANDIDATE_LIMIT = 24
NS = uuid.NAMESPACE_URL
DEFINITIVE = {"supported", "false", "misleading", "partially_true", "outdated"}
ABSTAIN_EXPECTED = {"unverified", "not_fact_checkable"}
CLASSES = ["supported", "false", "misleading", "partially_true", "outdated",
           "unverified", "conflicting", "not_fact_checkable"]
LABEL_MAP = {
    "SUPPORTED": "supported", "CONTRADICTED": "false", "MISLEADING_CONTEXT": "misleading",
    "PARTIALLY_SUPPORTED": "partially_true", "OUTDATED": "outdated",
    "INSUFFICIENT_EVIDENCE": "unverified",
}
ENTRY_CANDIDATES = ("verify_claim_text", "verify_text", "verify_claim", "verify")


# --------------------------------------------------------------------------- guards
class NetworkBlocked(RuntimeError):
    pass


class CallCapReached(RuntimeError):
    pass


class LiveCounter:
    def __init__(self, cap):
        self.cap, self.count = cap, 0

    def tick(self, request):
        if self.count >= self.cap:
            raise CallCapReached(f"live call cap {self.cap} reached")
        self.count += 1


def install_offline_guards():
    for key in ("GEMINI_API_KEY", "JEV_API_KEY"):
        os.environ[key] = ""
    os.environ.setdefault("APP_ENV", "test")
    original = socket.socket.connect

    def guarded(self, address):
        if self.family == getattr(socket, "AF_UNIX", None):
            return original(self, address)
        raise NetworkBlocked(f"offline benchmark: outbound connection to {address!r} blocked")

    socket.socket.connect = guarded
    socket.socket.connect_ex = lambda self, address: guarded(self, address)


def install_live_counter(cap):
    import httpx

    counter = LiveCounter(cap)
    sync_send, async_send = httpx.Client.send, httpx.AsyncClient.send

    def send(self, request, *args, **kwargs):
        counter.tick(request)
        return sync_send(self, request, *args, **kwargs)

    async def asend(self, request, *args, **kwargs):
        counter.tick(request)
        return await async_send(self, request, *args, **kwargs)

    httpx.Client.send, httpx.AsyncClient.send = send, asend
    return counter


# --------------------------------------------------------------------------- providers
class OfflineProviderError(RuntimeError):
    """Raised by the offline provider: simulates an unavailable model."""


class OfflineProvider:
    """Deterministic 'model unavailable' adapter: string attributes identify it, every
    method call raises. Exercises the verifier's deterministic path / provider-failure policy."""

    name = provider = model_name = "offline-fake"
    model_version = None
    prompt_version = "factcheck-bench-offline"

    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)

        def call(*_args, **_kwargs):
            raise OfflineProviderError(f"offline benchmark provider: {item} unavailable")

        return call


class RecordedProvider:
    """Replays ``{case_id: {method: response}}``; unknown calls raise OfflineProviderError."""

    name = provider = model_name = "recorded"
    model_version = None
    prompt_version = "factcheck-bench-recorded"

    def __init__(self, path):
        self.recordings = json.loads(Path(path).read_text())
        self.case_id = None

    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)

        def call(*_args, **_kwargs):
            try:
                return self.recordings[self.case_id][item]
            except KeyError as exc:
                raise OfflineProviderError(f"no recording for {self.case_id}/{item}") from exc

        return call


class LabelOracleAdapter:
    """Upper-bound judge: answers ``judge()`` with the benchmark LABEL, but may only quote
    text actually present in the passages it is handed. It measures what the deterministic
    layer (retrieval, selection, quote/stance validators, policy) does with an ideal judge.
    It is NOT a model measurement and must never be reported as one."""

    provider = model_name = "label-oracle"
    model_version = None
    prompt_version = "factcheck-bench-label-oracle"
    STANCE = {"supports": "supports", "contradicts": "contradicts", "partial": "partial",
              "misleading_context": "partial", "outdated": "outdated"}

    def __init__(self):
        self.case = None

    def judge(self, request):
        from app.services.claim_verification import ClaimJudgementOutput

        case = self.case
        expected = defaultdict(list)
        for e in case["expected_evidence"]:
            expected[e["document_id"]].append(e["quote"])
        passages = []
        for passage in request.passages:
            quotes = [q for q in expected.get(str(passage.evidence_id), []) if q in passage.text]
            if quotes:
                stance = self.STANCE.get(case["expected_relationship"], "context")
                passages.append({"evidence_id": str(passage.evidence_id), "stance": stance, "quote": quotes[0][:1000]})
            elif str(passage.evidence_id) in expected:
                passages.append({"evidence_id": str(passage.evidence_id), "stance": "context", "quote": ""})
            else:
                passages.append({"evidence_id": str(passage.evidence_id), "stance": "irrelevant", "quote": ""})
        verdict = case["expected_verdict"]
        if verdict == "not_fact_checkable":
            verdict = "unverified"
        return ClaimJudgementOutput.model_validate({
            "judgement": {"passages": passages, "verdict": verdict, "confidence": 0.9,
                          "explanation": "benchmark label oracle (upper bound, not a model)"},
            "provider": self.provider, "model_name": self.model_name,
            "prompt_version": self.prompt_version, "provider_status": "success",
        })


# --------------------------------------------------------------------------- data
def load(name):
    return json.loads((HERE / name).read_text())


def uid(kind, key):
    return uuid.uuid5(NS, f"infotrust-factcheck-bench/{kind}/{key}")


def build_session(snapshot):
    from sqlalchemy import create_engine
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.ext.compiler import compiles
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    @compiles(JSONB, "sqlite")
    def _jsonb(_type, _compiler, **_kw):  # noqa: ANN001
        return "TEXT"

    from app.db.base import Base
    from app.db.models import Document, Source, User

    engine = create_engine("sqlite+pysqlite:///:memory:",
                           connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    reviewer = User(id=uid("user", "bench"), external_subject="factcheck-bench",
                    display_name="Benchmark simulated reviewer (test-only)")
    db.add(reviewer)
    db.flush()
    source = Source(
        id=uid("source", "inec-bench"), name="INEC (benchmark test-only source)",
        base_url="https://www.inecnigeria.org", publisher="INEC", source_type="official",
        jurisdiction="nigeria", allowed_domains=["www.inecnigeria.org"], crawl_method="manual",
        is_enabled=True, approved_by=reviewer.id, approved_at=SIMULATED_APPROVAL_AT,
    )
    db.add(source)
    db.flush()
    for doc in snapshot["documents"]:
        approved = doc["benchmark_role"] == "simulated_approved"
        retrieved = datetime.fromisoformat(doc["retrieved_at"])
        db.add(Document(
            id=uuid.UUID(doc["id"]), source_id=source.id, created_at=retrieved,
            series_key=f"bench/{doc['key']}", version_number=1,
            jurisdiction="nigeria" if approved else None,
            election_type="general" if approved else None,
            reviewed_at=SIMULATED_APPROVAL_AT if approved else None,
            reviewed_by=reviewer.id if approved else None,
            canonical_url=doc["canonical_url"], title=doc["title"], publisher="INEC",
            published_at=None, retrieved_at=retrieved, language="en",
            content_type=doc["content_type"], text_content=doc["text"],
            content_hash=doc["content_hash_stored"], normalisation_version="factcheck-bench-v1",
            is_public=approved,
        ))
    db.commit()
    return db


# --------------------------------------------------------------------------- stats
def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return {"k": k, "n": n, "rate": round(p, 4), "ci95": [round(max(0, centre - half), 4), round(min(1, centre + half), 4)]}


def latency(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    pick = lambda q: values[min(len(values) - 1, max(0, math.ceil(q * len(values)) - 1))]  # noqa: E731
    return {"mean": round(statistics.fmean(values), 2), "p50": round(pick(0.5), 2), "p95": round(pick(0.95), 2), "n": len(values)}


def norm(text):
    return " ".join((text or "").casefold().split())


# --------------------------------------------------------------------------- retrieval + gate
def retrieval_and_gate(db, case, withheld_ids):
    from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
    from app.services.evidence_gate import select_evidence
    from app.services.qa_retrieval import retrieve_qa_evidence
    from app.services.query_analysis import analyze_question

    lang = case["language"]
    gloss = (case.get("translation") or {}).get("english_gloss")
    analysis_text = gloss if (lang != "en" and gloss) else case["input"]
    queries = [RetrievalQuery(text=case["input"], language=lang, origin="original_question")]
    if gloss and gloss != case["input"]:
        queries.append(RetrievalQuery(text=gloss, language="en", origin="model_rewrite"))
    request = RetrievalRequest(
        question_id=uid("case", case["id"]), queries=queries,
        scopes=["official_source", "published_report"], include_review_status=True,
        entities=[], topics=[], as_of=AS_OF, max_results=K,
    )
    error = None
    started = time.perf_counter()
    try:
        analysis = analyze_question(analysis_text, original_text=case["input"], language=lang, asked_at=AS_OF)
        candidates = retrieve_qa_evidence(db, request, candidate_limit=CANDIDATE_LIMIT, analysis=analysis)
    except Exception as exc:  # noqa: BLE001
        analysis, candidates, error = None, [], f"{type(exc).__name__}: {exc}"[:300]
    retrieval_ms = (time.perf_counter() - started) * 1000
    started = time.perf_counter()
    selection = None
    if analysis is not None:
        try:
            selection = select_evidence(candidates, analysis)
        except Exception as exc:  # noqa: BLE001
            error = f"gate {type(exc).__name__}: {exc}"[:300]
    gate_ms = (time.perf_counter() - started) * 1000

    cand_ids = []
    for item in candidates:
        key = str(item.evidence_id)
        if key not in cand_ids:
            cand_ids.append(key)
    selected = list(selection.selected) if selection else []
    sel_ids = list(dict.fromkeys(str(item.evidence_id) for item in selected))
    expected_docs = list(dict.fromkeys(e["document_id"] for e in case["expected_evidence"]))
    exp = set(expected_docs)
    top = set(cand_ids[:K])
    excerpts = " \n ".join(item.excerpt for item in selected)
    ranks = [cand_ids.index(d) + 1 for d in expected_docs if d in cand_ids]
    return {
        "candidates": cand_ids[:K],
        "selected": sel_ids,
        "gate_sufficient": bool(selection and selection.sufficient),
        "gate_reasons": list(selection.reasons) if selection else [],
        "candidate_recall_at_8": (len(exp & top) / len(exp)) if exp else None,
        "candidate_hit_at_8": bool(exp & top) if exp else None,
        "candidate_hit_at_1": bool(exp & set(cand_ids[:1])) if exp else None,
        "candidate_hit_at_3": bool(exp & set(cand_ids[:3])) if exp else None,
        "reciprocal_rank": (1 / min(ranks) if ranks else 0.0) if exp else None,
        "selected_recall": (len(exp & set(sel_ids)) / len(exp)) if exp else None,
        "selected_hit": bool(exp & set(sel_ids)) if exp else None,
        "expected_quote_in_selected_excerpt": (
            any(norm(e["quote"]) in norm(excerpts) for e in case["expected_evidence"]) if exp else None
        ),
        "withheld_candidate": bool(set(cand_ids) & withheld_ids),
        "withheld_selected": bool(set(sel_ids) & withheld_ids),
        "excerpts": [item.excerpt[:400] for item in selected],
        "_full_excerpts": excerpts,
        "retrieval_ms": round(retrieval_ms, 2), "gate_ms": round(gate_ms, 2),
        "error": error,
    }


def summarise_retrieval(rows, has_evidence_key):
    with_ev = [r for r in rows if r[has_evidence_key]]
    without = [r for r in rows if not r[has_evidence_key]]
    rec = [r["retrieval"]["candidate_recall_at_8"] for r in with_ev]
    srec = [r["retrieval"]["selected_recall"] for r in with_ev]
    return {
        "cases": len(rows), "cases_with_expected_evidence": len(with_ev), "cases_without_expected_evidence": len(without),
        "candidate_recall_at_8_mean": round(statistics.fmean(rec), 4) if rec else None,
        "candidate_hit_at_8": wilson(sum(r["retrieval"]["candidate_hit_at_8"] for r in with_ev), len(with_ev)),
        "candidate_hit_at_1": wilson(sum(r["retrieval"]["candidate_hit_at_1"] for r in with_ev), len(with_ev)),
        "candidate_hit_at_3": wilson(sum(r["retrieval"]["candidate_hit_at_3"] for r in with_ev), len(with_ev)),
        "candidate_mrr": round(statistics.fmean(r["retrieval"]["reciprocal_rank"] for r in with_ev), 4) if with_ev else None,
        "selected_evidence_recall_mean": round(statistics.fmean(srec), 4) if srec else None,
        "selected_hit": wilson(sum(r["retrieval"]["selected_hit"] for r in with_ev), len(with_ev)),
        "gate_accepts_when_evidence_expected": wilson(sum(r["retrieval"]["gate_sufficient"] for r in with_ev), len(with_ev)),
        "gate_false_abstention": wilson(sum(not r["retrieval"]["gate_sufficient"] for r in with_ev), len(with_ev)),
        "gate_false_acceptance_when_no_evidence_expected": wilson(
            sum(r["retrieval"]["gate_sufficient"] for r in without), len(without)),
        "expected_quote_in_selected_excerpt": wilson(
            sum(bool(r["retrieval"]["expected_quote_in_selected_excerpt"]) for r in with_ev), len(with_ev)),
        "withheld_document_retrieved": sum(r["retrieval"]["withheld_candidate"] for r in rows),
        "withheld_document_selected": sum(r["retrieval"]["withheld_selected"] for r in rows),
        "errors": sum(1 for r in rows if r["retrieval"]["error"]),
        "retrieval_latency_ms": latency([r["retrieval"]["retrieval_ms"] for r in rows]),
        "gate_latency_ms": latency([r["retrieval"]["gate_ms"] for r in rows]),
    }


# --------------------------------------------------------------------------- questions
def run_questions(db, questions, withheld_ids):
    rows = []
    for case in questions:
        r = retrieval_and_gate(db, case, withheld_ids)
        answer_hit = None
        if case["expected_answerable"]:
            needles = [case["expected_answer"], *case["answer_aliases"]]
            hay = norm(r["_full_excerpts"])
            answer_hit = any(norm(n) in hay for n in needles if n and len(n) > 3)
        r.pop("_full_excerpts", None)
        rows.append({"id": case["id"], "category": case["category"], "language": case["language"],
                     "expected_answerable": case["expected_answerable"], "has_evidence": case["expected_answerable"],
                     "answer_value_in_selected_excerpt": answer_hit, "retrieval": r})
    summary = summarise_retrieval(rows, "has_evidence")
    ans = [r for r in rows if r["expected_answerable"]]
    summary["answer_value_in_selected_excerpt"] = wilson(sum(bool(r["answer_value_in_selected_excerpt"]) for r in ans), len(ans))
    summary["by_category"] = {
        cat: summarise_retrieval([r for r in rows if r["category"] == cat], "has_evidence")
        for cat in sorted({r["category"] for r in rows})
    }
    return {"summary": summary, "rows": rows}


# --------------------------------------------------------------------------- verifier
def discover_verifier(entry=None):
    try:
        import importlib

        module = importlib.import_module("app.services.claim_verification")
    except Exception as exc:  # noqa: BLE001
        return None, f"import failed: {type(exc).__name__}: {exc}"
    names = [entry] if entry else list(ENTRY_CANDIDATES)
    for name in names:
        fn = getattr(module, name, None)
        if callable(fn):
            return fn, f"app.services.claim_verification.{name}{inspect.signature(fn)}"
    public = [n for n in dir(module) if not n.startswith("_") and callable(getattr(module, n))]
    return None, f"no entry point among {names}; public callables: {public}"


MODALITY = {"prediction": "prediction", "opinion": "opinion", "question": "question",
            "conditional_hypothetical": "hypothetical"}


def ideal_structure(case):
    """'Ideal extraction' condition: a claim.structure payload (PLAN.md contract v1) derived from
    the benchmark labels and glosses. Isolates verification from extraction quality."""
    gloss = (case.get("translation") or {}).get("english_gloss")
    text = gloss if (case["language"] != "en" and gloss) else case["input"]
    attribution = case.get("attribution") or {}
    speaker = attribution.get("speaker")
    proposition, mode = text, "none"
    if speaker and ":" in text:
        proposition, mode = text.split(":", 1)[1].strip().strip('"“” '), "direct_quote"
    elif speaker:
        mode = "reported_speech"
    modality = MODALITY.get(case["category"], "asserted")
    if case["expected_verdict"] == "not_fact_checkable" and modality == "asserted":
        modality = "prediction" if " will " in f" {text.lower()} " or " go win " in case["input"].lower() else "opinion"
    kind = {"prediction": "prediction", "opinion": "opinion"}.get(modality, "factual" if modality == "asserted" else "other")
    return {"version": 1, "proposition": proposition[:4000], "speaker": speaker, "attribution": mode,
            "original_context": case["input"][:300], "negated": case["category"] == "negated",
            "modality": modality, "kind": kind, "subject": None, "relation": None, "object": None,
            "dates": [], "quantities": [], "jurisdiction": None, "election_type": None}


def _claim_row(db, case, structure_mode="rules"):
    from app.db.models import Claim, Document

    text = case["input"]
    doc = Document(
        id=uid("submission-doc", case["id"]), canonical_url=None, title=f"benchmark submission {case['id']}",
        retrieved_at=AS_OF, language=case["language"], content_type="text/plain", text_content=text,
        content_hash=hashlib.sha256(text.encode()).hexdigest(), normalisation_version="factcheck-bench-v1",
        is_public=False,
    )
    claim = Claim(
        id=uid("claim", case["id"]), document_id=doc.id, claim_text=text, claim_language=case["language"],
        normalised_claim=text.casefold(), claim_hash=hashlib.sha256(text.encode()).hexdigest(),
        topic="factcheck-bench", extraction_method="factcheck-bench",
    )
    existing = db.get(Claim, claim.id)
    if existing is not None:
        return existing
    db.add(doc)
    db.flush()
    db.add(claim)
    db.flush()
    if structure_mode == "ideal":
        from app.db.models import AuditEvent

        db.add(AuditEvent(id=uid("structure", case["id"]), actor_type="system", event_type="claim.structure",
                          entity_type="claim", entity_id=claim.id, correlation_id="factcheck-bench",
                          event_payload_json=ideal_structure(case)))
    db.commit()
    return claim


_LIVE_ADAPTER = None


def live_adapter():
    """The production adapter, built exactly as the assessment worker builds it."""
    global _LIVE_ADAPTER
    if _LIVE_ADAPTER is None:
        from app.workers.assessment_tasks import build_adapter

        _LIVE_ADAPTER = build_adapter()
    return _LIVE_ADAPTER


def call_verifier(fn, db, case, provider, live, structure_mode="rules"):
    kwargs = {}
    for name, param in inspect.signature(fn).parameters.items():
        low = name.lower()
        ann = str(param.annotation)
        if low in ("db", "session", "sess"):
            kwargs[name] = db
        elif low in ("claim_id",):
            kwargs[name] = _claim_row(db, case, structure_mode).id
        elif low == "claim" and "str" not in ann and param.annotation is not inspect.Parameter.empty:
            kwargs[name] = _claim_row(db, case, structure_mode)
        elif low in ("text", "claim_text", "claim", "statement", "proposition", "input_text"):
            kwargs[name] = case["input"]
        elif low in ("language", "lang", "claim_language"):
            kwargs[name] = case["language"]
        elif low in ("as_of", "now", "asked_at", "at", "checked_at"):
            kwargs[name] = AS_OF
        elif low in ("adapter", "provider", "judge", "llm", "client", "model_provider"):
            kwargs[name] = live_adapter() if live else provider
        elif param.default is inspect.Parameter.empty and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY,
        ):
            raise TypeError(f"benchmark cannot supply required parameter {name!r}; use --entry or extend call_verifier")
    result = fn(**kwargs)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    return result


def to_dict(obj):
    if hasattr(obj, "value") and isinstance(obj, str):
        return obj.value
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_dict(v) for v in obj]
    if hasattr(obj, "model_dump"):
        return to_dict(obj.model_dump(mode="json"))
    if hasattr(obj, "__dataclass_fields__"):
        import dataclasses

        return to_dict(dataclasses.asdict(obj))
    if hasattr(obj, "value"):
        return obj.value
    if hasattr(obj, "__dict__"):
        return {k: to_dict(v) for k, v in vars(obj).items() if not k.startswith("_")}
    return str(obj)


def normalise_result(result):
    d = to_dict(result) or {}
    if not isinstance(d, dict):
        return {"verdict": "error", "evidence": [], "raw_type": type(result).__name__}
    pre = d.get("preliminary") if isinstance(d.get("preliminary"), dict) else {}
    verdict = d.get("verdict_category") or pre.get("verdict_category") or d.get("category")
    if not verdict:
        label = str(d.get("label") or d.get("verification_label") or pre.get("label") or "").upper().split(".")[-1]
        reason = str(d.get("reason") or d.get("reason_code") or pre.get("reason") or "")
        if label in LABEL_MAP:
            verdict = LABEL_MAP[label]
        elif label == "REVIEW_REQUIRED":
            verdict = "conflicting" if "conflict" in reason else "review_required"
        elif label == "UNVERIFIED":
            verdict = "not_fact_checkable" if "not_fact_checkable" in reason else "unverified"
        else:
            verdict = "unknown"
    evidence = d.get("evidence") or pre.get("evidence") or d.get("citations") or d.get("passages") or []
    cites, passages = [], []
    for item in evidence if isinstance(evidence, list) else []:
        if not isinstance(item, dict):
            continue
        inner = item.get("evidence") if isinstance(item.get("evidence"), dict) else {}
        entry = {
            "document_id": str(item.get("document_id") or item.get("evidence_id") or inner.get("evidence_id") or ""),
            "quote": item.get("quote") or "",
            "stance": str(item.get("stance") or item.get("direction") or ""),
            "quote_rejected": bool(item.get("quote_rejected")),
        }
        passages.append(entry)
        # A citation is a validated quote that backs the verdict (context passages are not citations).
        if entry["quote"] and not entry["quote_rejected"] and entry["stance"].lower() != "context":
            cites.append(entry)
    extra = {k: d.get(k) for k in ("reasons", "provider_status", "model_called", "quotes_verified",
                                   "quotes_rejected", "grounding", "attribution", "coverage", "label")
             if k in d}
    return {"verdict": str(verdict).lower(), "evidence": cites, "passages": passages, "detail": extra}


def oracle_result(case):
    return {"verdict": case["expected_verdict"],
            "evidence": [{"document_id": e["document_id"], "quote": e["quote"], "stance": case["expected_relationship"]}
                         for e in case["expected_evidence"]]}


def score_verdicts(rows, doc_text):
    n = len(rows)
    correct = sum(r["predicted"] == r["expected"] for r in rows)
    per_class, f1s = {}, []
    for cls in CLASSES:
        tp = sum(r["predicted"] == cls and r["expected"] == cls for r in rows)
        pred = sum(r["predicted"] == cls for r in rows)
        sup = sum(r["expected"] == cls for r in rows)
        p = tp / pred if pred else None
        rc = tp / sup if sup else None
        f1 = (2 * p * rc / (p + rc)) if p and rc else (0.0 if sup else None)
        per_class[cls] = {"support": sup, "predicted": pred, "tp": tp,
                          "precision": round(p, 4) if p is not None else None,
                          "recall": round(rc, 4) if rc is not None else None,
                          "f1": round(f1, 4) if f1 is not None else None}
        if sup:
            f1s.append(f1 or 0.0)
    abstain_exp = [r for r in rows if r["expected"] in ABSTAIN_EXPECTED]
    definitive_exp = [r for r in rows if r["expected"] in DEFINITIVE]
    false_exp = [r for r in rows if r["expected"] == "false"]
    flips = sum((r["expected"] == "supported" and r["predicted"] == "false")
                or (r["expected"] == "false" and r["predicted"] == "supported") for r in rows)
    cites_total = cites_ok = quote_ok = cases_all_ok = cases_cited = withheld_cited = 0
    for r in rows:
        if r["predicted"] not in DEFINITIVE:
            continue
        cites = [c for c in r["evidence"] if c["quote"]]
        if cites:
            cases_cited += 1
        all_ok = bool(cites)
        for c in cites:
            cites_total += 1
            verbatim = c["quote"] in doc_text.get(c["document_id"], "")
            in_expected = c["document_id"] in r["expected_doc_ids"]
            quote_ok += verbatim
            cites_ok += verbatim and in_expected
            all_ok = all_ok and verbatim and in_expected
            withheld_cited += c["document_id"] in r["withheld_ids"]
        cases_all_ok += all_ok
    definitive_pred = [r for r in rows if r["predicted"] in DEFINITIVE]
    with_docs = [r for r in rows if r["expected_doc_ids"] and r.get("passages") is not None]
    passage_hit = sum(bool({p["document_id"] for p in r["passages"]} & set(r["expected_doc_ids"])) for r in with_docs)
    return {
        "verifier_passage_hit": wilson(passage_hit, len(with_docs)),
        "cases": n,
        "verdict_accuracy": wilson(correct, n),
        "macro_f1_over_supported_classes": round(statistics.fmean(f1s), 4) if f1s else None,
        "per_class": per_class,
        "false_acceptance": wilson(sum(r["predicted"] in DEFINITIVE for r in abstain_exp), len(abstain_exp)),
        "false_abstention": wilson(sum(r["predicted"] not in DEFINITIVE for r in definitive_exp), len(definitive_exp)),
        "contradiction_detection": wilson(sum(r["predicted"] == "false" for r in false_exp), len(false_exp)),
        "supported_false_flips": flips,
        "citation_correctness": wilson(cites_ok, cites_total),
        "citation_quote_verbatim": wilson(quote_ok, cites_total),
        "definitive_cases_all_citations_correct": wilson(cases_all_ok, len(definitive_pred)),
        "definitive_cases_without_citation": len(definitive_pred) - cases_cited,
        "withheld_document_cited": withheld_cited,
        "errors": sum(r["predicted"] == "error" for r in rows),
        "latency_ms": latency([r["latency_ms"] for r in rows]),
        "confusion": dict(Counter(f"{r['expected']}->{r['predicted']}" for r in rows)),
    }


def run_claims(db, claims, mode, withheld_ids, doc_text, provider, live, entry, counter, structure_mode="rules"):
    rows, verifier_info, fn = [], None, None
    if mode in ("verifier", "auto"):
        fn, verifier_info = discover_verifier(entry)
        if fn is None and mode == "verifier":
            raise SystemExit(f"verifier unavailable: {verifier_info}")
        if fn is None:
            mode = "retrieval"
        else:
            mode = "verifier"
    for case in claims:
        row = {"id": case["id"], "category": case["category"], "language": case["language"],
               "expected": case["expected_verdict"], "has_evidence": bool(case["expected_evidence"]),
               "expected_doc_ids": sorted({e["document_id"] for e in case["expected_evidence"]}),
               "withheld_ids": sorted(withheld_ids)}
        row["retrieval"] = retrieval_and_gate(db, case, withheld_ids)
        row["retrieval"].pop("_full_excerpts", None)
        if mode in ("verifier", "oracle"):
            started = time.perf_counter()
            try:
                if counter is not None and counter.count >= counter.cap:
                    raise CallCapReached(f"live call cap {counter.cap} reached before this case")
                if mode == "oracle":
                    out = oracle_result(case)
                else:
                    if isinstance(provider, RecordedProvider):
                        provider.case_id = case["id"]
                    if isinstance(provider, LabelOracleAdapter):
                        provider.case = case
                    out = normalise_result(call_verifier(fn, db, case, provider, live, structure_mode))
                row["predicted"], row["evidence"], row["error"] = out["verdict"], out["evidence"], None
                row["passages"], row["detail"] = out.get("passages"), out.get("detail")
            except CallCapReached as exc:
                row["predicted"], row["evidence"], row["error"] = "skipped_call_cap", [], str(exc)
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                row["predicted"], row["evidence"], row["error"] = "error", [], f"{type(exc).__name__}: {exc}"[:300]
            row["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        rows.append(row)
    result = {"mode": mode, "verifier": verifier_info, "structure": structure_mode,
              "retrieval_summary": summarise_retrieval(rows, "has_evidence")}
    scored = [r for r in rows if r.get("predicted") not in (None, "skipped_call_cap")]
    if mode in ("verifier", "oracle"):
        result["verdict_metrics"] = score_verdicts(scored, doc_text)
        result["verdict_metrics"]["skipped_call_cap"] = sum(r.get("predicted") == "skipped_call_cap" for r in rows)
        by_cat = defaultdict(list)
        for r in scored:
            by_cat[r["category"]].append(r)
        result["accuracy_by_category"] = {c: wilson(sum(r["predicted"] == r["expected"] for r in v), len(v))
                                          for c, v in sorted(by_cat.items())}
    else:
        result["verdict_metrics"] = None
        result["verdict_metrics_status"] = (
            "not measured: no claim-verification entry point was used "
            f"({verifier_info or 'retrieval mode requested'})")
    result["retrieval_by_category"] = {
        c: summarise_retrieval([r for r in rows if r["category"] == c], "has_evidence")
        for c in sorted({r["category"] for r in rows})}
    for r in rows:
        r.pop("withheld_ids", None)
    result["rows"] = rows
    if counter is not None:
        result["live_http_requests"] = counter.count
    return result


# --------------------------------------------------------------------------- report
def fmt(w):
    if not w:
        return "n/a"
    return f"{w['k']}/{w['n']} = {w['rate']:.2%} (95% CI {w['ci95'][0]:.2%}-{w['ci95'][1]:.2%})"


def markdown(result):
    m, c, q = result["meta"], result["claims"], result["questions"]["summary"]
    cr = c["retrieval_summary"]
    lines = [
        "# Fact-check benchmark run", "",
        f"- Generated: {m['generated_at']}  |  as-of: {m['as_of']}  |  claims mode: **{c['mode']}**  |  provider: {m['provider']}",
        f"- Database: {m['database']}", f"- Verifier: {c.get('verifier')}  |  claim structure: {c.get('structure')}",
        f"- Labels: {m['label_status']}", "",
        "## Questions (QA retrieval + evidence gate, no generation)", "",
        f"- Cases: {q['cases']} ({q['cases_with_expected_evidence']} answerable, {q['cases_without_expected_evidence']} not answerable)",
        f"- Candidate recall@8 (mean): {q['candidate_recall_at_8_mean']}  |  candidate hit@8: {fmt(q['candidate_hit_at_8'])}",
        f"- Candidate hit@1: {fmt(q['candidate_hit_at_1'])}  |  hit@3: {fmt(q['candidate_hit_at_3'])}  |  MRR: {q['candidate_mrr']} (only 7 approved docs, so recall@8 is near-trivial)",
        f"- Selected evidence recall (mean): {q['selected_evidence_recall_mean']}  |  selected hit: {fmt(q['selected_hit'])}",
        f"- Gate accepts answerable: {fmt(q['gate_accepts_when_evidence_expected'])}",
        f"- False abstention (answerable, gate refused): {fmt(q['gate_false_abstention'])}",
        f"- False acceptance (not answerable, gate accepted): {fmt(q['gate_false_acceptance_when_no_evidence_expected'])}",
        f"- Expected answer value present in selected excerpts: {fmt(q['answer_value_in_selected_excerpt'])}",
        f"- Withheld documents retrieved/selected: {q['withheld_document_retrieved']}/{q['withheld_document_selected']}",
        f"- Errors: {q['errors']}  |  retrieval latency ms: {q['retrieval_latency_ms']}  |  gate latency ms: {q['gate_latency_ms']}", "",
        "| category | n | hit@8 | selected hit | gate accept (answerable) | false accept (unanswerable) |", "|---|---|---|---|---|---|",
    ]
    for cat, s in result["questions"]["summary"]["by_category"].items():
        lines.append(f"| {cat} | {s['cases']} | {fmt(s['candidate_hit_at_8'])} | {fmt(s['selected_hit'])} | "
                     f"{fmt(s['gate_accepts_when_evidence_expected'])} | {fmt(s['gate_false_acceptance_when_no_evidence_expected'])} |")
    lines += [
        "", f"## Claims ({c['mode']} mode)", "",
        f"- Cases: {cr['cases']} ({cr['cases_with_expected_evidence']} with expected evidence)",
        f"- Candidate recall@8 (mean): {cr['candidate_recall_at_8_mean']}  |  candidate hit@8: {fmt(cr['candidate_hit_at_8'])}",
        f"- Candidate hit@1: {fmt(cr['candidate_hit_at_1'])}  |  hit@3: {fmt(cr['candidate_hit_at_3'])}  |  MRR: {cr['candidate_mrr']} (only 7 approved docs, so recall@8 is near-trivial)",
        f"- Selected evidence recall (mean): {cr['selected_evidence_recall_mean']}  |  selected hit: {fmt(cr['selected_hit'])}",
        f"- Gate accepted when no evidence expected (unverified/not-fact-checkable claims): {fmt(cr['gate_false_acceptance_when_no_evidence_expected'])}",
        f"- Withheld documents retrieved/selected: {cr['withheld_document_retrieved']}/{cr['withheld_document_selected']}",
    ]
    vm = c.get("verdict_metrics")
    if vm:
        lines += [
            f"- Verdict accuracy: {fmt(vm['verdict_accuracy'])}  |  macro-F1 (classes with support): {vm['macro_f1_over_supported_classes']}",
            f"- False acceptance (definitive verdict on expected unverified/not-fact-checkable): {fmt(vm['false_acceptance'])}",
            f"- False abstention (no definitive verdict on expected definitive): {fmt(vm['false_abstention'])}",
            f"- Contradiction detection (expected false -> false): {fmt(vm['contradiction_detection'])}",
            f"- Supported<->false flips: {vm['supported_false_flips']}  |  verifier passages include an expected doc: {fmt(vm['verifier_passage_hit'])}",
            f"- Citation correctness (verbatim quote AND doc in expected set): {fmt(vm['citation_correctness'])}",
            f"- Definitive verdicts without any quote: {vm['definitive_cases_without_citation']}  |  withheld docs cited: {vm['withheld_document_cited']}",
            f"- Errors: {vm['errors']}  |  skipped (call cap): {vm['skipped_call_cap']}  |  latency ms: {vm['latency_ms']}", "",
            "| class | support | predicted | precision | recall | F1 |", "|---|---|---|---|---|---|",
        ]
        for cls, s in vm["per_class"].items():
            lines.append(f"| {cls} | {s['support']} | {s['predicted']} | {s['precision']} | {s['recall']} | {s['f1']} |")
    else:
        lines.append(f"- Verdict metrics: {c.get('verdict_metrics_status')}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--claims-mode", choices=["auto", "retrieval", "verifier", "oracle"], default="auto")
    parser.add_argument("--entry", default=None, help="function name in app.services.claim_verification")
    parser.add_argument("--provider", choices=["offline", "label-oracle"], default="offline",
                        help="offline: model unavailable (default); label-oracle: ideal judge upper bound")
    parser.add_argument("--structure", choices=["rules", "ideal"], default="rules",
                        help="rules: production fallback structure (default); ideal: seed claim.structure from labels/glosses")
    parser.add_argument("--recordings", default=None, help="recorded provider responses (JSON)")
    parser.add_argument("--live", action="store_true", help="orchestrator only: allow real provider calls")
    parser.add_argument("--max-calls", type=int, default=0, help="hard cap on outbound HTTP requests in --live")
    parser.add_argument("--limit", type=int, default=0, help="only the first N claims and N questions")
    parser.add_argument("--output-dir", default=str(REPO / "delivery-evidence" / "factcheck" / "benchmark"))
    parser.add_argument("--tag", default=None)
    args = parser.parse_args(argv)

    counter = None
    if args.live:
        if args.max_calls <= 0:
            raise SystemExit("--live requires --max-calls > 0")
        if os.environ.get("INFOTRUST_BENCH_ALLOW_LIVE") != "1":
            raise SystemExit("--live requires INFOTRUST_BENCH_ALLOW_LIVE=1 (orchestrator only)")
        counter = install_live_counter(args.max_calls)
        provider, provider_name = None, f"live (configured provider), HTTP cap {args.max_calls}"
    else:
        install_offline_guards()
        if args.recordings:
            provider, provider_name = RecordedProvider(args.recordings), f"recorded ({args.recordings})"
        elif args.provider == "label-oracle":
            provider, provider_name = LabelOracleAdapter(), "label-oracle judge (UPPER BOUND, not a model; network blocked)"
        else:
            provider, provider_name = OfflineProvider(), "offline fake (every provider call raises; network blocked)"

    sys.path.insert(0, str(HERE))
    from snapshot_source import SnapshotTextInvalid, SnapshotTextUnavailable, load_snapshot, resolve_cases
    try:
        snapshot = load_snapshot()
    except (SnapshotTextUnavailable, SnapshotTextInvalid) as exc:
        raise SystemExit(f"Fact-check benchmark needs the private evidence text: {exc}")
    claims, questions = load("claims.json"), load("questions.json")
    # Label quotes are stored as hash-checked references into the private text.
    claim_cases = resolve_cases(claims["cases"], snapshot)
    question_cases = resolve_cases(questions["cases"], snapshot)
    if args.limit:
        claim_cases, question_cases = claim_cases[:args.limit], question_cases[:args.limit]
    withheld_ids = {d["id"] for d in snapshot["documents"] if d["benchmark_role"] != "simulated_approved"}
    doc_text = {d["id"]: d["text"] for d in snapshot["documents"] if d["benchmark_role"] == "simulated_approved"}

    db = build_session(snapshot)
    try:
        q_result = run_questions(db, question_cases, withheld_ids)
        c_result = run_claims(db, claim_cases, args.claims_mode, withheld_ids, doc_text, provider,
                              args.live, args.entry, counter, args.structure)
    finally:
        db.close()
    result = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "as_of": AS_OF.isoformat(), "k": K, "candidate_limit": CANDIDATE_LIMIT,
            "database": "isolated in-memory SQLite; 7 documents with SIMULATED approval (test-only source), 10 withheld unapproved",
            "provider": provider_name, "live": args.live, "max_calls": args.max_calls or None,
            "label_status": claims["label_status"],
            "dataset": {"claims": len(claim_cases), "questions": len(question_cases)},
            "unverified": ["PostgreSQL FTS ranking (SQLite ILIKE path used)", "live model judgement unless --live",
                           "human review of labels"],
        },
        "questions": q_result, "claims": c_result,
    }
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = args.tag or (f"{c_result['mode']}-live" if args.live else
                       f"{c_result['mode']}-{'label-oracle' if args.provider == 'label-oracle' and c_result['mode'] == 'verifier' else 'offline'}")
    if args.structure == "ideal" and not args.tag:
        tag += "-ideal-structure"
    (out_dir / f"results-{tag}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n")
    (out_dir / f"results-{tag}.md").write_text(markdown(result))
    print(markdown(result))
    return result


if __name__ == "__main__":
    main()
