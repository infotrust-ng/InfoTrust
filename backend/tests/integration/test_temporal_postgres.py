"""Opt-in PostgreSQL proof using a newly created schema inside a disposable local DB."""
import json
import os
import statistics
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import Principal, Role
from app.db.models import Document, DocumentSupersession, Source, User
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from app.services.document_lifecycle import approve_document, decide_edge, propose, review_digest
from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import FTS_VECTOR_SQL, _is_timeout, _set_statement_timeout, retrieve_qa_evidence_resilient
from app.services.query_analysis import analyze_question

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def disposable():
    dsn = os.getenv("PHASE3_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("no explicitly designated disposable PostgreSQL URL")
    url = make_url(dsn)
    if (url.drivername != "postgresql+psycopg" or url.host not in ("localhost","127.0.0.1")
        or url.query or url.database != "election_test"):
        pytest.fail("expected local disposable election_test with no URL overrides")
    schema = "phase3_" + uuid.uuid4().hex
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.exec_driver_sql("CREATE SCHEMA " + schema)
    options = "-csearch_path=" + schema + ",public"
    engine = create_engine(url,connect_args={"options":options},pool_size=4,max_overflow=0)
    def migrate(target, *, check=True):
        env = {**os.environ,"DATABASE_URL":dsn,"PGOPTIONS":options,"ENABLE_DEV_AUTH":"true",
               "JWT_DEV_SECRET":"disposable-only","APP_ENV":"test","PYTHONPATH":"."}
        return subprocess.run([sys.executable,"-m","alembic","upgrade",target],cwd=BACKEND,env=env,
                              capture_output=True,check=check)
    try:
        yield engine,migrate
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql("DROP SCHEMA " + schema + " CASCADE")
        admin.dispose()


def test_original_upgrade_and_schema_drift(disposable):
    engine,migrate = disposable
    migrate("0001_initial")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT to_regclass('document_supersessions')")) is None
    migrate("0002_document_supersession")
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE document_supersessions ALTER COLUMN provenance TYPE text")
    assert migrate("head",check=False).returncode != 0
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0002_document_supersession"
        conn.exec_driver_sql("ALTER TABLE document_supersessions ALTER COLUMN provenance TYPE varchar(64)")
        ids = [uuid.uuid4() for _ in range(2)]
        for value in ids:
            conn.execute(text("""INSERT INTO documents(id,content_hash,normalisation_version,is_public,created_at,retrieved_at)
                            VALUES (:id,'fixture','test',true,now(),now())"""),{"id":value})
        conn.execute(text("""INSERT INTO document_supersessions (id,older_document_id,newer_document_id,provenance)
                     VALUES (:id,:old,:new,'legacy')"""),{"id":uuid.uuid4(),"old":ids[0],"new":ids[1]})
    migrate("head")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT legacy_hold FROM document_supersessions"))
        assert conn.scalar(text("SELECT count(*) FROM documents")) == 2
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0005_retrieval_v2"


def test_graph_and_postgres_retrieval(disposable):
    engine,migrate = disposable
    migrate("head")
    reviewer = Principal("local-temporal-reviewer", Role.REVIEWER)
    now = datetime.now(timezone.utc)-timedelta(hours=1)
    with Session(engine) as db:
        src = Source(name="Local registry",base_url="https://registry.example.invalid",publisher="Local registry",
                     source_type="official",crawl_method="http",is_enabled=True,approved_at=now)
        db.add(src)
        db.flush()
        ids = []
        for n in range(1,4):
            doc = Document(source_id=src.id,series_key="hours",version_number=n,jurisdiction="lagos",
                    election_type="governorship",title="Lagos governorship polling hours",
                    text_content=f"Polling stations open at {7+n}:00 AM. Needleday.", content_hash=str(n)*64,
                    canonical_url=f"{src.base_url}/{n}",normalisation_version="test",
                    retrieved_at=now,published_at=now,effective_from=now,replacement_only=n>1)
            db.add(doc)
            db.flush()
            approve_document(db,doc.id,reviewer,"pg-test",expected_review_digest=review_digest(doc))
            ids.append(doc.id)
        edges = [propose(db,ids[0],new,now,"local registry notice","Explicit fixture").id for new in ids[1:]]
        db.commit()
        source_id = src.id
        actor = db.scalar(select(User.id).where(User.external_subject==reviewer.subject))
    def approve(edge):
        with Session(engine) as db:
            try:
                decide_edge(db,edge,"approve",Principal("reviewer-"+str(edge),Role.REVIEWER),"pg-concurrent")
                db.commit()
                return True
            except (ValueError, DBAPIError):
                db.rollback()
                return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approve,edges)) == [False,True]
    with Session(engine) as db:
        winner = db.scalar(select(DocumentSupersession.newer_document_id).where(DocumentSupersession.approved_at.is_not(None)))
        with pytest.raises(DBAPIError):
            db.add(DocumentSupersession(older_document_id=winner,newer_document_id=ids[0],effective_at=now,
                                        reason="reverse",provenance="test"))
            db.flush()
        db.rollback()
        assert db.scalar(select(DocumentSupersession.id).where(DocumentSupersession.approved_at.is_not(None)))
        _set_statement_timeout(db,25)
        with pytest.raises(DBAPIError) as error:
            db.execute(text("SELECT pg_sleep(0.15)"))
        assert _is_timeout(error.value)
        db.rollback()
        assert db.scalar(text("SELECT 1")) == 1
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO documents(id,source_id,title,text_content,canonical_url,content_hash,
            normalisation_version,is_public,created_at,retrieved_at,reviewed_at,reviewed_by)
            SELECT gen_random_uuid(),:src,'Archive item','Unrelated stationery inventory',
                   'https://registry.example.invalid/archive/'||n,md5(n::text),'test',true,now(),now(),now(),:actor
            FROM generate_series(1,5000) n"""),{"src":source_id,"actor":actor})
        conn.exec_driver_sql("ANALYZE documents")
        plan = conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT id FROM documents WHERE ("+
            FTS_VECTOR_SQL+") @@ to_tsquery('simple','needleday')").scalar()
        assert "ix_documents_qa_fts" in json.dumps(plan)
        version = conn.scalar(text("SHOW server_version"))
    question = "What are the current Lagos governorship polling hours on needleday?"
    asked = datetime.now(timezone.utc)
    analysis = analyze_question(question,asked_at=asked)
    req = RetrievalRequest(question_id=uuid.uuid4(),queries=[RetrievalQuery(text=question,language="en",
        origin="original_question")],scopes=["official_source"],include_review_status=False,topics=[],entities=[],as_of=asked)
    def read(_):
        with Session(engine) as db:
            start = perf_counter()
            candidates = retrieve_qa_evidence_resilient(db,req,analysis=analysis,candidate_limit=24)
            got = perf_counter()
            selection = select_evidence(candidates,analysis)
            end = perf_counter()
            assert selection.sufficient and [x.evidence_id for x in selection.selected] == [winner]
            ranked = [x.evidence_id for x in candidates]
            assert ranked[0] == winner
            return [(got-start)*1000,(end-got)*1000,ranked.index(winner)+1]
    with ThreadPoolExecutor(4) as pool:
        samples = list(pool.map(read,range(32)))
    assert engine.pool.checkedout()==0
    path = os.getenv("PHASE3_PG_RESULTS")
    if path:
        Path(path).write_text(json.dumps({"version":version,"concurrency":4,"samples_ms_and_rank":samples,
            "documents":5003,"explain":plan,"candidate_recall_at_8":[32,32],
            "retrieval_p50_ms":statistics.median(x[0] for x in samples),
            "gate_p50_ms":statistics.median(x[1] for x in samples),"checked_out_after":0},indent=2)+"\n")


def test_hybrid_vector_retrieval_uses_version_passage(disposable):
    """A passage embedding can retrieve a document outside the lexical hit set."""
    engine, migrate = disposable
    migrate("head")
    reviewer = Principal("local-hybrid-reviewer", Role.REVIEWER)
    now = datetime.now(timezone.utc) - timedelta(hours=1)
    with Session(engine) as db:
        src = Source(name="Hybrid registry", base_url="https://hybrid.example.invalid",
                     publisher="Hybrid registry", source_type="official", crawl_method="http",
                     is_enabled=True, approved_at=now)
        db.add(src)
        db.flush()
        doc = Document(
            source_id=src.id, series_key="hybrid", version_number=1,
            jurisdiction="Nigeria", election_type="presidential",
            title="Unrelated title",
            text_content="Alpha evidence is only reachable through the passage vector.",
            content_hash="c" * 64, canonical_url=f"{src.base_url}/1",
            normalisation_version="test", retrieved_at=now, published_at=now,
        )
        db.add(doc)
        db.flush()
        approve_document(db, doc.id, reviewer, "hybrid-test", expected_review_digest=review_digest(doc))
        db.commit()
        document_id = doc.id

    vector = "[" + ",".join(["1"] + ["0"] * 1023) + "]"
    settings = get_settings()
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO document_passages
              (id, document_id, ordinal, char_start, char_end, text, text_hash, language,
               embedding, embedding_model, embedding_version, embedded_at, created_at)
            VALUES (gen_random_uuid(), :doc, 0, 0, 55, :text, md5(:text), 'en',
                    CAST(:vector AS vector), 'gemini-embedding-2', :version, now(), now())
        """), {"doc": document_id, "text": "Alpha evidence is only reachable through the passage vector.",
               "vector": vector, "version": settings.embedding_version})

    asked = datetime.now(timezone.utc)
    question = "zzzz"
    analysis = analyze_question(question, asked_at=asked)
    request = RetrievalRequest(
        question_id=uuid.uuid4(),
        queries=[RetrievalQuery(text=question, language="en", origin="original_question")],
        scopes=["official_source"], include_review_status=False, topics=[], entities=[], as_of=asked,
    )
    with Session(engine) as db:
        candidates = retrieve_qa_evidence_resilient(
            db, request, analysis=analysis, candidate_limit=8,
            query_embedding=[1.0] + [0.0] * 1023,
        )
    assert document_id in {item.evidence_id for item in candidates}

    # Vectors made by another model or chunk format are never compared.
    with engine.begin() as conn:
        conn.execute(text("UPDATE document_passages SET embedding_version = 'older'"))
    with Session(engine) as db:
        assert not retrieve_qa_evidence_resilient(
            db, request, analysis=analysis, candidate_limit=8, hybrid=True,
            query_embedding=[1.0] + [0.0] * 1023,
        )


def test_historical_filters_and_transaction_rollback(disposable):
    """Use the same externally specified valid/known labels on the live dialect."""
    from importlib.util import module_from_spec, spec_from_file_location
    suite = BACKEND/"tests/evals/temporal"
    spec = spec_from_file_location("temporal_dev_integration",suite/"run.py")
    harness = module_from_spec(spec)
    spec.loader.exec_module(harness)
    cases=json.loads((suite/"development.json").read_text())["cases"]
    engine,migrate = disposable
    migrate("head")
    for case in cases:
        if case["state"] != "Lagos" or case["fixture"] == "hold":
            # The migration replay test exercises genuine pre-upgrade legacy rows.
            continue
        with Session(engine) as db:
            outcome,ids,_,eligible=harness.run_case(db,case)
            assert (outcome,ids)==(case["expected_outcome"],sorted(case["expected_ids"])),case["id"]
            assert eligible == case["expected_eligible_ids"]
            db.rollback()
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM documents"))==0


def test_approved_documents_are_indexed_and_searchable(disposable):
    """The write path: chunk, embed and store through the ORM, then search it."""
    from app.services.embedding_index import embed_missing_documents

    settings = get_settings().model_copy(update={"embedding_enabled": True, "gemini_api_key": "unused"})

    class Provider:
        model, version, dimensions = settings.embedding_model, settings.embedding_version, 1024

        def embed(self, texts):
            return [[1.0, 0.25] + [0.0] * 1022 for _ in texts]

    engine, migrate = disposable
    migrate("head")
    now = datetime.now(timezone.utc) - timedelta(hours=1)
    with Session(engine, expire_on_commit=False) as db:
        src = Source(name="Index registry", base_url="https://index.example.invalid", publisher="Index registry",
                     source_type="official", crawl_method="http", is_enabled=True, approved_at=now)
        db.add(src)
        db.flush()
        for number in range(2):
            doc = Document(source_id=src.id, series_key=f"index-{number}", version_number=1, jurisdiction="nigeria",
                           election_type="general", title=f"Guide {number}", text_content="Voting is easy. " * 150,
                           content_hash=str(number) * 64, canonical_url=f"{src.base_url}/{number}",
                           normalisation_version="test", retrieved_at=now, published_at=now)
            db.add(doc)
            db.flush()
            approve_document(db, doc.id, Principal("index-reviewer", Role.REVIEWER), "index-test",
                             expected_review_digest=review_digest(doc))
        db.commit()
    with Session(engine, expire_on_commit=False) as db:
        done = embed_missing_documents(db, settings, provider=Provider())
        assert done["documents_embedded"] == 2 and done["passages_embedded"] > 2
        assert embed_missing_documents(db, settings, provider=Provider())["passages_embedded"] == 0
    with Session(engine) as db:
        near = db.scalar(text("SELECT min(embedding <=> CAST(:v AS vector)) FROM document_passages"),
                         {"v": "[" + ",".join(["1", "0.25"] + ["0"] * 1022) + "]"})
        assert near < 0.001


@pytest.mark.parametrize("wording", ["How do I vote?", "What are the steps to vote at a polling unit?", "voting process"])
def test_voting_steps_are_found_and_shown_with_every_ai_service_down(disposable, monkeypatch, wording):
    """The whole question endpoint on a real database, with every model call failing."""
    from app.api.v1 import qa
    from app.modules.ai.providers.base import ProviderError
    from app.modules.ai.qa import QuestionAnsweringPipeline
    from app.modules.ai.tests.test_source_steps import PAGE, STEPS

    class Down:
        provider, model, mock = "gemini", "down", False

        def understand(self, request):
            raise ProviderError("PROVIDER_UNAVAILABLE")

        answer = understand

    def no_embedding(*args):
        raise AssertionError("the AI service must not be called again")

    monkeypatch.setattr(qa, "get_qa_pipeline", lambda settings: QuestionAnsweringPipeline(Down()))
    monkeypatch.setattr(qa, "embed_query", no_embedding)
    settings = get_settings().model_copy(update={"retrieval_mode": "hybrid", "embedding_enabled": True,
                                                 "gemini_api_key": "unused"})
    engine, migrate = disposable
    migrate("head")
    now = datetime.now(timezone.utc) - timedelta(hours=1)
    menu = "Home News Voters Polling Unit Election Results Voter Education Election Calendar. "
    pages = [("Voter Education & Guidelines | INEC Nigeria", PAGE),
             ("Contact Us - INEC", menu + "Call us or visit an office to ask about voting. " * 5),
             ("Election Calendar - INEC", menu + "The presidential election is on January 16, 2027. " * 5)]
    with Session(engine, expire_on_commit=False) as db:
        src = Source(name="INEC", base_url="https://inec.example.invalid", publisher="INEC", source_type="official",
                     crawl_method="http", is_enabled=True, approved_at=now)
        db.add(src)
        db.flush()
        for number, (title, body) in enumerate(pages):
            doc = Document(source_id=src.id, title=title, text_content=body, content_hash=str(number) * 64,
                           jurisdiction="nigeria", election_type="general", series_key=f"steps-{number}",
                           version_number=1, effective_from=now, published_at=now,
                           canonical_url=f"{src.base_url}/{number}", normalisation_version="test", retrieved_at=now)
            db.add(doc)
            db.flush()
            approve_document(db, doc.id, Principal("steps-reviewer", Role.REVIEWER), "steps-test",
                             expected_review_digest=review_digest(doc))
        db.commit()
        result = qa.answer_for_voice(db, settings, wording)["data"]
    assert result["outcome"] == "answered", result["diagnostics"]
    assert [item["text"]["text"] for item in result["statements"]] == list(STEPS)
    assert [item["url"] for item in result["sources"]] == ["https://inec.example.invalid/0"]


@pytest.mark.parametrize("named", ["", "agrees", "disagree"])
def test_senate_date_uses_the_national_assembly_entry_only_when_nothing_names_it(disposable, monkeypatch, named):
    """The whole endpoint: INEC's calendar has one National Assembly date."""
    import json

    from app.api.v1 import qa
    from app.modules.ai.providers.qa import ProviderReply
    from app.modules.ai.qa import QuestionAnsweringPipeline
    from app.modules.ai.qa_schemas import ModelAnswer, ModelQuestionUnderstanding

    asked = []

    class Model:
        provider, model, mock = "gemini", "test", False

        def understand(self, request):
            return ProviderReply(value=ModelQuestionUnderstanding(
                intent="election_schedule", topics=["election_schedule"], entities=[], ambiguities=[],
                search_queries_en=["senatorial election date"], instructions_in_question=False, uncertain=False),
                model_version="test", attempts=1, usage=None)

        def answer(self, request):
            asked.append(request.question)
            source = next(e for e in request.evidence if "16" in e.excerpt)
            text = ("The senatorial election will hold on 16 January 2027." if named
                    else "The National Assembly election is on January 16, 2027.")
            return ProviderReply(value=ModelAnswer(
                outcome="answered", statements=[{"text": text, "source_ids": [source.source_id]}], conflicts=[],
                instructions_in_evidence=False, uncertain=False), model_version="test", attempts=1, usage=None)

    monkeypatch.setattr(qa, "get_qa_pipeline", lambda settings: QuestionAnsweringPipeline(Model()))
    calendar = next(page for page in json.loads((
        BACKEND / "tests/evals/official/data/inec_pages_20261218.json").read_text())["pages"] if "calendar" in page["url"])
    texts = [(calendar["title"], calendar["text"])]
    if named:
        texts.append(("Senatorial timetable", "The senatorial election will hold on 16 January 2027. Voting is nationwide."))
    if named == "disagree":
        texts.append(("Senatorial notice", "The senatorial election will hold on 23 January 2027. Voting is nationwide."))
    engine, migrate = disposable
    migrate("head")
    now = datetime.now(timezone.utc) - timedelta(hours=1)
    with Session(engine, expire_on_commit=False) as db:
        src = Source(name="INEC", base_url="https://inec.example.invalid", publisher="INEC", source_type="official",
                     crawl_method="http", is_enabled=True, approved_at=now)
        db.add(src)
        db.flush()
        for number, (title, body) in enumerate(texts):
            doc = Document(source_id=src.id, title=title, text_content=body, content_hash=str(number) * 64,
                           jurisdiction="nigeria", election_type="general", series_key=f"dates-{number}",
                           version_number=1, effective_from=now, published_at=now,
                           canonical_url=f"{src.base_url}/{number}", normalisation_version="test", retrieved_at=now)
            db.add(doc)
            db.flush()
            approve_document(db, doc.id, Principal("dates-reviewer", Role.REVIEWER), "dates-test",
                             expected_review_digest=review_digest(doc))
        db.commit()
        settings = get_settings().model_copy(update={"retrieval_mode": "hybrid"})
        result = qa.answer_for_voice(db, settings, "When is the senatorial election?", language="en")["data"]
        shown = [item["text"]["text"] for item in result["statements"]]
        if named == "disagree":  # pages that disagree are never papered over with the calendar
            assert result["outcome"] != "answered" and not asked
            return
        assert result["outcome"] == "answered", result["diagnostics"]
        if named:
            assert asked == ["When is the senatorial election?"] and len(shown) == 1
        else:
            assert asked == ["When is the National Assembly election?"]
            assert shown[0].endswith("January 16, 2027.") and shown[1].startswith("INEC lists this as the National Assembly")
        other = qa.answer_for_voice(db, settings, "When is the senatorial election in Lagos?", language="en")["data"]
        assert named or other["outcome"] != "answered"
