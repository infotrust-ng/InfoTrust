"""Replay independently specified synthetic development cases against SQLite."""
import argparse
import hashlib
import json
import sys
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import Document, DocumentSupersession, Source, User
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from app.services.document_lifecycle import propose
from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import retrieve_qa_evidence
from app.services.query_analysis import analyze_question

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rag"))
from metric_contract import coverage
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _sqlite_jsonb(_type, _compiler, **_kwargs):
    return "JSON"


def instant(month, day):
    return datetime.fromisoformat(f"{month}-{day:02}T08:00:00+00:00")


def fixture(db, case):
    pattern, month = case["fixture"], case["month"]
    state, election = case["state"], case["election_type"]
    reviewer = User(external_subject="fixture-reviewer", role="reviewer")
    source = Source(name="Development Registry", base_url="https://registry.example.invalid",
                    publisher="Development Registry", source_type="official", crawl_method="http",
                    approved_at=instant(month, 1), is_enabled=True)
    db.add_all([reviewer, source])
    db.flush()
    docs = {}

    def document(key, number, *, start=1, end=None, acquired=1, approval=1, series="hours",
                 region=state, kind=election, value="08:00", replacement=False):
        title = f"{region} {kind} polling hours"
        body = f"{title}. Polling stations open at {value} AM. Election day schedule."
        doc = Document(source_id=source.id, series_key=series, version_number=number,
                       title=title, text_content=body, canonical_url=f"{source.base_url}/{series}/{number}",
                       publisher=source.publisher, created_at=instant(month, acquired),
                       retrieved_at=instant(month, acquired), published_at=instant(month, 1),
                       reviewed_by=reviewer.id if approval else None, reviewed_at=instant(month, approval) if approval else None,
                       effective_from=instant(month,start) if start else None,
                       effective_until=instant(month,end) if end else None, replacement_only=replacement,
                       content_hash=hashlib.sha256(body.encode()).hexdigest(), normalisation_version="fixture",
                       is_public=True, jurisdiction=region, election_type=kind, fact_key="polls.open", fact_value=value)
        db.add(doc)
        db.flush()
        docs[key] = doc
        return doc

    def edge(old, new, approved, start, *, hold=False, withdrawn=None):
        db.add(DocumentSupersession(older_document_id=docs[old].id, newer_document_id=docs[new].id,
               effective_at=instant(month,start), approved_at=instant(month,approved) if approved else None,
               approved_by=reviewer.id if approved else None, withdrawn_at=instant(month,withdrawn) if withdrawn else None,
               legacy_hold=hold, created_at=instant(month,2), reason="Fixture correction", provenance="fixture notice"))

    document("v1",1, approval=None if pattern=="unreviewed" else 1,
             start=None if pattern=="unknown" else 1, end=12 if pattern=="expired" else None)
    if pattern in ("chain","two","withdrawn","pending","hold","self","reverse","duplicate","foreign_series"):
        document("v2",2, start=10, acquired=13, approval=14, value="09:00", replacement=True,
                 series="unrelated" if pattern=="foreign_series" else "hours")
        if pattern not in ("self","reverse","foreign_series"):
            edge("v1","v2",None if pattern in ("pending","hold") else 14,10,hold=pattern=="hold")
    if pattern in ("chain","withdrawn"):
        document("v3",3,start=20, acquired=15, approval=16, value="10:00", replacement=True)
        edge("v2","v3",16,20,withdrawn=24 if pattern=="withdrawn" else None)
    if pattern in ("conflict","different_period","different_state","different_type"):
        document("other",1,series="independent",value="11:00",start=22 if pattern=="different_period" else 2,
                 region="Bauchi" if pattern=="different_state" else state,
                 kind="local_government" if pattern=="different_type" else election)
    db.flush()
    return docs


def run_case(db, case):
    docs = fixture(db,case)
    if case["question"] is None:
        old,new = docs["v1"],docs["v2"]
        if case["fixture"] == "self":
            new = old
        elif case["fixture"] == "reverse":
            old,new = new,old
        try:
            propose(db,old.id,new.id,instant(case["month"],10),"fixture","Fixture notice")
        except ValueError as error:
            return "reject",[],[str(error)],None
        return "accepted",[],[],None
    now = instant(case["month"],case["ask_day"])
    analysis = analyze_question(case["question"], asked_at=now)
    req = RetrievalRequest(question_id=uuid.uuid4(), queries=[RetrievalQuery(text=case["question"],
            language="en", origin="original_question")], scopes=["official_source"], include_review_status=False,
            entities=[], topics=[], as_of=now)
    candidates = retrieve_qa_evidence(db,req,candidate_limit=24,analysis=analysis)
    selection = select_evidence(candidates,analysis)
    ids = {v.id:k for k,v in docs.items()}
    outcome = "sufficient" if selection.sufficient else "clarify" if analysis.clock.mode=="ambiguous" else "abstain"
    by_uuid = {str(key): value for key, value in ids.items()}
    eligible = sorted(by_uuid[d.evidence_id] for d in selection.decisions if d.eligible)
    return outcome,sorted(ids[item.evidence_id] for item in selection.selected),list(selection.reasons),eligible


def evaluate():
    dataset = HERE / "development.json"
    cases = json.loads(dataset.read_text())["cases"]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[t.__table__ for t in (User,Source,Document,DocumentSupersession)])
    rows = []
    for case in cases:
        with Session(engine) as db:
            outcome, ids, reasons, eligible = run_case(db,case)
        expected = case["expected_ids"]
        satisfied,total = coverage(ids,[[key] for key in expected])
        rows.append(dict(id=case["id"],category=case["category"],outcome=outcome,selected=ids,
                         eligible=eligible, eligibility_correct=eligible == case["expected_eligible_ids"],
                         required_satisfied=satisfied, required_total=total,reasons=reasons,
                         correct=outcome==case["expected_outcome"] and sorted(expected)==ids and eligible==case["expected_eligible_ids"]))
    query_rows = [r for r in rows if not r["category"].startswith("invalid_")]
    return dict(dataset_sha256=hashlib.sha256(dataset.read_bytes()).hexdigest(),cases=len(rows),
                exact_cases=sum(r["correct"] for r in rows),
                query_eligibility=[sum(r["eligibility_correct"] for r in query_rows),len(query_rows)],
                integrity_rejections=[sum(r["correct"] for r in rows if r not in query_rows),len(rows)-len(query_rows)],
                failures=dict(Counter(r["category"] for r in rows if not r["correct"])),rows=rows)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",required=True,type=Path)
    result=evaluate()
    parser.parse_args().output.write_text(json.dumps(result,indent=2)+"\n")
    print({k:v for k,v in result.items() if k!="rows"})
    sys.exit(int(result["exact_cases"] != result["cases"]))
