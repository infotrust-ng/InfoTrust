import datetime
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import DocumentSupersession, Assessment, Claim, Document, Report, ReportVersion, Source, User
from app.modules.ai.qa_schemas import QuestionInput, RetrievalQuery, RetrievalRequest
from app.services.qa_retrieval import retrieve_qa_evidence


@pytest.fixture
def db_session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            Source.__table__,
            Document.__table__, DocumentSupersession.__table__,
            Claim.__table__,
            Assessment.__table__,
            Report.__table__,
            ReportVersion.__table__,
            User.__table__,
        ],
    )
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as session:
        yield session
    engine.dispose()


def test_retrieve_qa_evidence_official_and_published(db_session):
    now = datetime.datetime.now(datetime.timezone.utc)

    # 1. Official source & approved document
    source = Source(
        name="Independent National Electoral Commission",
        base_url="https://inecnigeria.org",
        publisher="INEC",
        source_type="official",
        crawl_method="http",
        is_enabled=True,
        approved_at=now,
    )
    db_session.add(source)
    db_session.flush()

    reviewer = User(external_subject="document-reviewer-" + uuid.uuid4().hex, role="reviewer")
    db_session.add(reviewer)
    db_session.flush()
    doc = Document(
        source_id=source.id,
        canonical_url="https://inecnigeria.org/schedule-2027",
        title="Official Timetable",
        publisher="INEC",
        published_at=now,
        retrieved_at=now,
        language="en",
        text_content="Polling units open nationwide at 8:00 AM on election day.",
        content_hash="mock-hash-1",
        normalisation_version="v1",
        created_at=now, reviewed_by=reviewer.id, reviewed_at=now, is_public=True,
    )
    db_session.add(doc)

    # 2. User, Claim, Assessment & Published Report
    user = User(external_subject="reviewer-1", display_name="Lead Reviewer")
    db_session.add(user)
    db_session.flush()

    claim = Claim(
        document_id=doc.id,
        claim_text="Polling units open and voting starts at 8am across Nigeria",
        normalised_claim="polling units open and voting starts at 8am across nigeria",
        claim_hash="hash-voting-8am",
        topic="polling_schedule",
        extraction_method="test",
    )
    db_session.add(claim)
    db_session.flush()

    assessment = Assessment(
        claim_id=claim.id,
        version=1,
        label="SUPPORTED",
        summary="Verified against official INEC circular.",
        status="assessed",
        model_provider="ai",
        model_name="gemini-2.0-flash",
        prompt_version="v1",
    )
    db_session.add(assessment)
    db_session.flush()

    report = Report(
        claim_id=claim.id,
        current_assessment_id=assessment.id,
        visibility="public",
        publication_status="published",
        published_at=now,
    )
    db_session.add(report)
    db_session.flush()

    version = ReportVersion(
        report_id=report.id,
        version_number=1,
        assessment_id=assessment.id,
        public_payload_json={
            "report_id": str(report.id),
            "label": "SUPPORTED",
            "summary": "Official INEC timetable confirms voting begins at 8:00 AM.",
        },
        canonical_hash="canonical-hash-123",
        published_by=user.id,
        published_at=now,
    )
    db_session.add(version)

    # 3. Unreviewed claim
    unreviewed_claim = Claim(
        document_id=doc.id,
        claim_text="Ballot boxes hijacked in unknown location",
        normalised_claim="ballot boxes hijacked in unknown location",
        claim_hash="hash-unreviewed-1",
        topic="security",
        extraction_method="test",
    )
    db_session.add(unreviewed_claim)
    db_session.flush()

    unreviewed_assessment = Assessment(
        claim_id=unreviewed_claim.id,
        version=1,
        label="REVIEW_REQUIRED",
        summary="Unverified social media report",
        status="assessed",
        model_provider="ai",
        model_name="gemini-2.0-flash",
        prompt_version="v1",
    )
    db_session.add(unreviewed_assessment)
    db_session.commit()

    # Query matching polling units
    req = RetrievalRequest(
        question_id=uuid.uuid4(),
        queries=[
            RetrievalQuery(
                text="When do polling units open?",
                language="en",
                origin="original_question",
            )
        ],
        scopes=["official_source", "published_report"],
        include_review_status=True,
        as_of=now,
    )

    items = retrieve_qa_evidence(db_session, req)
    assert len(items) >= 2

    # Check official source item
    official = next(item for item in items if item.kind == "official_source")
    assert official.review_status == "approved_source"
    assert "Polling units open" in official.excerpt
    assert official.report_label is None
    assert official.citable is True

    # Check published report item
    published = next(item for item in items if item.kind == "published_report")
    assert published.review_status == "published"
    assert published.report_label == "SUPPORTED"
    assert "voting begins at 8:00 AM" in published.excerpt
    assert published.citable is True
