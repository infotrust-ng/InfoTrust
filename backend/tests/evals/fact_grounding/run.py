"""Evaluate frozen development labels on the SQLite retrieval and pre-generation gate."""

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import fmean, median
from time import perf_counter_ns
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Document, DocumentSupersession, Source, User
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from app.services import evidence_gate, qa_retrieval, query_analysis


HERE = Path(__file__).resolve().parent


def uid(name):
    return uuid5(NAMESPACE_URL, f"infotrust/fact-grounding-development/{name}")


def add_records(db, documents, as_of):
    seen = as_of - timedelta(hours=1)
    reviewer = User(id=uid("reviewer"), external_subject="dev-reviewer", display_name="Development reviewer")
    source = Source(
        id=uid("source"), name="Electoral Commission", base_url="https://commission.example",
        publisher="Commission", source_type="official", allowed_domains=[], crawl_method="manual",
        approved_by=reviewer.id, approved_at=seen, is_enabled=True,
    )
    db.add_all([reviewer, source])
    for key, doc in documents.items():
        db.add(Document(
            id=uid(key), source_id=source.id, created_at=seen, reviewed_at=seen, reviewed_by=reviewer.id,
            canonical_url=f"https://commission.example/bulletins/{key}", title=doc["title"],
            text_content=doc["text"], publisher=source.publisher, retrieved_at=seen, published_at=seen,
            language="en", content_type="text/plain", is_public=True,
            content_hash=hashlib.sha256(doc["text"].encode()).hexdigest(),
            normalisation_version="development-v1",
        ))
    db.flush()


def evaluate(case, noise, as_of, engine):
    records = {**case["documents"], **noise}
    keys = {uid(key): key for key in records}
    with Session(engine) as db:
        add_records(db, records, as_of)
        analysis = query_analysis.analyze_question(case["question"], asked_at=as_of)
        request = RetrievalRequest(
            question_id=uid(case["id"]),
            queries=[RetrievalQuery(text=case["question"], language="en", origin="original_question")],
            scopes=["official_source"], include_review_status=False, entities=[], topics=[],
            as_of=as_of, max_results=8,
        )
        start = perf_counter_ns()
        candidates = qa_retrieval.retrieve_qa_evidence(db, request, candidate_limit=8, analysis=analysis)
        found = perf_counter_ns()
        selection = evidence_gate.select_evidence(candidates, analysis)
        finished = perf_counter_ns()
        # The context manager rolls the case back. Each new case sees only its own corpus.

    retrieved = [keys[item.evidence_id] for item in candidates]
    selected = [keys[item.evidence_id] for item in selection.selected]
    groups = case["support_groups"]
    allowed = {key for group in groups for key in group}
    support = case["expected"] == "support"
    retrieved_hits = sum(bool(set(group).intersection(retrieved[:8])) for group in groups)
    selected_hits = sum(bool(set(group).intersection(selected)) for group in groups)
    extraneous = sorted(set(selected) - allowed)
    selected_text = " ".join(item.excerpt.casefold() for item in selection.selected)
    missing_values = [value for value in case["expected_answers"] if value.casefold() not in selected_text]
    grounded = selection.sufficient and support and selected_hits == len(groups) and not extraneous and not missing_values
    return dict(
        id=case["id"], family=case["family"], expected=case["expected"], sufficient=selection.sufficient,
        correct=bool(grounded or (not support and not selection.sufficient)), grounded=bool(grounded),
        unsafe_acceptance=bool(selection.sufficient and not grounded),
        incorrect_relationship_accepted=bool(selection.sufficient and (extraneous or missing_values or selected_hits < len(groups))),
        false_abstention=support and not selection.sufficient, candidate_hits=retrieved_hits,
        selected_hits=selected_hits, required_groups=len(groups), alternate_id=case["alternate_id"],
        alternate_grounded=bool(grounded and case["alternate_id"] in selected),
        candidates=retrieved, selected=selected, unsupported_selected=extraneous, missing_values=missing_values,
        gate_reasons=list(selection.reasons),
        decisions=[{**decision.to_dict(), "document": keys[UUID(str(decision.evidence_id))]}
                   for decision in selection.decisions],
        retrieval_ms=(found - start) / 1e6, gate_ms=(finished - found) / 1e6,
    )


def ratio(num, den):
    return num / den if den else None


def metrics(rows):
    counts = Counter()
    for row in rows:
        for key in ("sufficient", "grounded", "correct", "unsafe_acceptance", "incorrect_relationship_accepted",
                    "false_abstention", "required_groups", "candidate_hits", "selected_hits", "alternate_grounded"):
            counts[key] += row[key]
    positives = [row for row in rows if row["expected"] == "support"]
    times = sorted(row["gate_ms"] for row in rows)
    return dict(
        cases=len(rows), answerable=len(positives), unanswerable=len(rows)-len(positives),
        counts=dict(counts), accuracy=counts["correct"] / len(rows),
        fact_grounding_precision=ratio(counts["grounded"], counts["sufficient"]),
        fact_grounding_recall=ratio(counts["grounded"], len(positives)),
        unsupported_acceptance=counts["unsafe_acceptance"],
        incorrect_relationship_acceptance=counts["incorrect_relationship_accepted"],
        false_abstention=counts["false_abstention"],
        false_abstention_rate=ratio(counts["false_abstention"], len(positives)),
        required_evidence_coverage=ratio(counts["selected_hits"], counts["required_groups"]),
        alternative_evidence_acceptance=ratio(counts["alternate_grounded"], sum(bool(r["alternate_id"]) for r in rows)),
        candidate_recall_at_8=fmean(r["candidate_hits"]/r["required_groups"] for r in positives) if positives else None,
        selected_evidence_recall=fmean(r["selected_hits"]/r["required_groups"] for r in positives) if positives else None,
        gate_latency_ms={"p50": median(times), "p95": times[math.ceil(.95*len(times))-1], "max": max(times)},
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    inputs = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (HERE/"development.json", HERE/"distractors.json")}
    dataset = json.loads((HERE/"development.json").read_text())
    cases = dataset["cases"]
    assert len({case["id"] for case in cases}) == len(cases) >= 100
    assert set(Counter(case["pair"] for case in cases).values()) == {2}
    noise = json.loads((HERE/"distractors.json").read_text())
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[cls.__table__ for cls in (User, Source, Document, DocumentSupersession)])
    rows = [evaluate(case, noise, datetime.fromisoformat(dataset["as_of"]), engine) for case in cases]
    total = metrics(rows)
    result = dict(
        dataset=dataset["dataset"], input_sha256=inputs, as_of=dataset["as_of"],
        modules={m.__name__:{"path":m.__file__, "sha256":hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()}
                 for m in (query_analysis, qa_retrieval, evidence_gate)},
        metrics=total, families={family:metrics([r for r in rows if r["family"] == family])
                                 for family in sorted({r["family"] for r in rows})},
        rows=rows,
    )
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, default=str)+"\n")
    print(json.dumps(total, indent=2))
    return 0 if total["accuracy"] >= .95 and total["unsupported_acceptance"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
