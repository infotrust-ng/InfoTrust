"""Public ingestion, reviewer transactions, retry and conflict regression tests."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import AuditEvent, Document, DocumentSupersession, Source
from app.services.document_lifecycle import (VersionInput, approve_document, decide_edge,
                                            propose, record_conflict, register_version, review_digest)
from app.services.temporal_eligibility import current_document


@compiles(JSONB, "sqlite")
def compile_json(_type, _compiler, **kwargs):
    return "JSON"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as db:
        yield db
    engine.dispose()


def records(db):
    now = datetime.now(timezone.utc)-timedelta(days=1)
    source = Source(name="Registry",base_url="https://registry.example.invalid",publisher="Registry",
                    allowed_domains=["registry.example.invalid"],source_type="official",
                    crawl_method="http",is_enabled=True,approved_at=now)
    db.add(source)
    db.flush()
    body=b"Polling units open at 8:00 AM."
    v=VersionInput(source_id=source.id, series_key="notice", version_number=1,
        canonical_url=source.base_url+"/hours",content_hash=hashlib.sha256(body).hexdigest(),
        retrieved_at=now,jurisdiction="lagos",election_type="governorship",effective_from=now)
    return v,body


def test_ingestion_retries_do_not_grant_authority(session):
    db=session
    v,body=records(db)
    old=register_version(db,v,body,"Polling hours")
    assert register_version(db,v,body,"Polling hours").id==old.id
    assert not old.reviewed_at and not old.is_public
    with pytest.raises(ValidationError):
        VersionInput(**{**v.model_dump(),"review_status":"approved"})
    with pytest.raises(ValueError):
        register_version(db,v,b"wrong bytes","Polling hours")
    with pytest.raises(ValueError):
        register_version(db,v.model_copy(update={"jurisdiction":"different"}),body,"Polling hours")
    with pytest.raises(PermissionError):
        approve_document(db,old.id,Principal("citizen",Role.PUBLIC_USER),"test",expected_review_digest=review_digest(old))
    db.commit()
    assert not db.scalars(select(Document.id).where(current_document(datetime.now(timezone.utc)))).all()


def test_withdrawal_keeps_audit_and_two_distinct_clocks(session):
    db=session
    v,body=records(db)
    actor=Principal("reviewer",Role.REVIEWER)
    old=register_version(db,v,body,"Notice")
    new=register_version(db,v.model_copy(update={"version_number":2,"replacement_only":True}),body,"Corrected notice")
    approve_document(db,old.id,actor,"1",expected_review_digest=review_digest(old))
    edge=propose(db,old.id,new.id,v.effective_from,"explicit notice","Corrected hours")
    with pytest.raises(ValueError):
        decide_edge(db,edge.id,"approve",actor,"2")
    approve_document(db,new.id,actor,"3",expected_review_digest=review_digest(new))
    query=lambda t:set(db.scalars(select(Document.id).where(current_document(t))))
    t1=datetime.now(timezone.utc)
    assert query(t1)=={old.id}
    decide_edge(db,edge.id,"approve",actor,"4")
    db.commit()
    t2=datetime.now(timezone.utc)
    assert query(t2)=={new.id} and query(t1)=={old.id}
    decide_edge(db,edge.id,"withdraw",actor,"5")
    db.commit()
    assert query(datetime.now(timezone.utc))==set() and query(t2)=={new.id}
    assert db.scalar(select(func.count()).select_from(AuditEvent))==4
    with pytest.raises(ValueError):
        propose(db,new.id,old.id,v.effective_from,"wrong","Reverse")
    assert db.scalar(select(func.count()).select_from(DocumentSupersession))==1


def test_atomic_rollback_and_legacy_quarantine(session):
    db=session
    v,body=records(db)
    actor=Principal("reviewer",Role.ADMIN)
    a=register_version(db,v,body,"Notice")
    b=register_version(db,v.model_copy(update={"version_number":2}),body,"Notice 2")
    for doc in (a,b):
        approve_document(db,doc.id,actor,"documents",expected_review_digest=review_digest(doc))
    edge=propose(db,a.id,b.id,v.effective_from,"legacy","Imported")
    edge.legacy_hold=True
    db.commit()
    before=datetime.now(timezone.utc)
    q=lambda t:set(db.scalars(select(Document.id).where(current_document(t))))
    assert not q(before)
    decide_edge(db,edge.id,"dismiss",actor,"review")
    db.rollback()
    assert not q(datetime.now(timezone.utc))
    decide_edge(db,edge.id,"dismiss",actor,"retry")
    db.commit()
    assert q(datetime.now(timezone.utc))=={a.id,b.id} and not q(before)


def test_conflict_queue_retries_deduplicate_without_content(session):
    from app.services.evidence_gate import EvidenceDecision
    flags=[EvidenceDecision(str(uuid.uuid4()),False,("contradictory_evidence",),0,"primary_official",()) for _ in range(2)]
    record_conflict(session,flags)
    record_conflict(session,list(reversed(flags)))
    session.commit()
    event=session.scalars(select(AuditEvent)).one()
    assert set(event.event_payload_json)=={"reason","evidence_ids"}


def test_metric_contract_distinct_support_and_ranking():
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).parents[1]/"evals/rag"))
    from metric_contract import coverage,ranking
    assert coverage(["A"],[{"A"},{"A","B"}])==(1,2)
    assert coverage(["A","B"],[{"A","B"},{"A"}])==(2,2)
    score=ranking(["X","A","A","B"],{"A","B"},3)
    assert score["hits"]==2 and score["rr"]==0.5 and score["recall"]==1
    assert ranking([],[],8)["recall"] is None


def test_structured_formatter_omits_questions_and_evidence():
    import json
    import logging
    from app.core.logging import JSONFormatter
    record = logging.LogRecord("app.api.v1.qa",logging.INFO,"",0,"qa.evidence.selected",(),None)
    record.qa={"candidate_count":12,"selection_ms":1.2,"question":"secret question","excerpt":"private content"}
    payload = json.loads(JSONFormatter().format(record))
    assert payload["qa"] == {"candidate_count":12,"selection_ms":1.2}


def test_current_report_stops_using_withdrawn_proof(session):
    from types import SimpleNamespace
    from app.db.models import Claim, EvidenceItem
    from app.services.qa_retrieval import _obsolete_report_proofs
    db = session
    v, body = records(db)
    doc = register_version(db,v,body,"Notice")
    actor = Principal("reviewer",Role.REVIEWER)
    approve_document(db,doc.id,actor,"1",expected_review_digest=review_digest(doc))
    claim = Claim(document_id=doc.id, claim_text="Test", normalised_claim="test",claim_hash="x",
                  extraction_method="fixture")
    db.add(claim)
    db.flush()
    proof = EvidenceItem(claim_id=claim.id,document_id=doc.id,url=doc.canonical_url,publisher="Registry",
                         source_type="official",retrieved_at=v.retrieved_at,relevant_excerpt="fixture",
                         evidence_direction="context",content_hash=doc.content_hash)
    db.add(proof)
    db.flush()
    report=SimpleNamespace(id=uuid.uuid4(),public_payload_json={"evidence":[{"id":str(proof.id),"content_hash":doc.content_hash}]})
    rows=[(report,None,None)]
    before=datetime.now(timezone.utc)
    assert not _obsolete_report_proofs(db,rows,before)
    replacement=register_version(db,v.model_copy(update={"version_number":2,"replacement_only":True}),body,"Corrected notice")
    approve_document(db,replacement.id,actor,"2",expected_review_digest=review_digest(replacement))
    edge=propose(db,doc.id,replacement.id,v.effective_from,"source notice","Correction")
    decide_edge(db,edge.id,"approve",actor,"3")
    assert _obsolete_report_proofs(db,rows,datetime.now(timezone.utc))=={report.id}
    assert not _obsolete_report_proofs(db,rows,before)


def test_retrospective_validity_before_later_withdrawal(session):
    from app.services.temporal_eligibility import correction_flags
    db = session
    v,body = records(db)
    old=register_version(db,v,body,"Notice")
    new=register_version(db,v.model_copy(update={"version_number":2,"replacement_only":True}),body,"Correction")
    actor=Principal("reviewer",Role.REVIEWER)
    for doc in (old,new):
        approve_document(db,doc.id,actor,"versions",expected_review_digest=review_digest(doc))
    edge=propose(db,old.id,new.id,v.effective_from,"explicit notice","Correction")
    decide_edge(db,edge.id,"approve",actor,"approve")
    before=datetime.now(timezone.utc)
    decide_edge(db,edge.id,"withdraw",actor,"withdraw")
    after=datetime.now(timezone.utc)
    def withdrawn(known, valid):
        predicate=correction_flags(known,valid)[1]
        return db.scalar(select(predicate).select_from(Document).where(Document.id==new.id))
    assert not withdrawn(after,before) and withdrawn(after,after)
