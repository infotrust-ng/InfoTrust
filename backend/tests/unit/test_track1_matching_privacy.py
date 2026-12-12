"""Claim matching reads only published public reports (privacy boundary)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import Assessment, Claim, Document, Report, ReportVersion, Source, User
from app.services.claim_matching import match_published_reports

TABLES = [User.__table__, Source.__table__, Document.__table__, Claim.__table__, Assessment.__table__, Report.__table__, ReportVersion.__table__]
NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:", poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=TABLES)
    with sessionmaker(bind=engine)() as session:
        yield session
    engine.dispose()


def _document(db):
    source = Source(name="s-" + uuid.uuid4().hex, base_url="https://example.org", publisher="P",
                    source_type="official", allowed_domains=["example.org"], crawl_method="html",
                    is_enabled=True, approved_at=NOW)
    db.add(source)
    db.flush()
    document = Document(source_id=source.id, canonical_url="https://example.org/" + uuid.uuid4().hex,
                        retrieved_at=NOW, content_hash="a" * 64, normalisation_version="v1")
    db.add(document)
    db.flush()
    return document


def _claim(db, text):
    claim = Claim(document_id=_document(db).id, claim_text=text, normalised_claim=text.lower(), claim_hash=uuid.uuid4().hex * 2,
                  extraction_method="test")
    db.add(claim)
    db.flush()
    assessment = Assessment(claim_id=claim.id, version=1, label="CONTRADICTED", summary="s",
                            model_provider="t", model_name="t", prompt_version="v1", status="approved")
    db.add(assessment)
    db.flush()
    return claim, assessment


def _report(db, text, *, visibility, status, versions=None, published_days_ago=3):
    versions = versions or (("CONTRADICTED", text),)
    claim, assessment = _claim(db, text)
    user = User(external_subject="rev-" + uuid.uuid4().hex, role="reviewer")
    db.add(user)
    db.flush()
    report = Report(claim_id=claim.id, visibility=visibility, publication_status=status,
                    published_at=NOW - timedelta(days=published_days_ago))
    db.add(report)
    db.flush()
    for number, (label, public_text) in enumerate(versions, start=1):
        db.add(ReportVersion(report_id=report.id, version_number=number, assessment_id=assessment.id,
                             public_payload_json={"claim": public_text, "label": label,
                                                  "published_at": "2026-12-09T00:00:00Z"},
                             canonical_hash="0" * 64, published_by=user.id,
                             published_at=NOW - timedelta(days=published_days_ago) + timedelta(minutes=number)))
    db.flush()
    return report


TEXT = "The governorship election in Kano State has been postponed to 20 March."


def test_only_published_public_reports_are_matched(db):
    published = _report(db, TEXT, visibility="public", status="published")
    _report(db, TEXT + " ", visibility="private", status="draft")       # unpublished draft
    _report(db, TEXT + "  ", visibility="private", status="published")  # not public
    # A private submission's claim that was never reported:
    _claim(db, "The governorship election in Kano State has been postponed to 20 March!")
    result = match_published_reports(db, "Kano State governorship election has been postponed to 20 March",
                                     now=NOW)
    assert [m["report_id"] for m in result["matches"]] == [str(published.id)]
    match = result["matches"][0]
    assert match["reuse"] == "reviewer_must_confirm"
    assert match["stale"] is False and match["age_days"] == 2  # published 3 days minus 1 minute ago


def test_negated_query_never_matches_and_own_report_is_excluded(db):
    report = _report(db, TEXT, visibility="public", status="published")
    negated = match_published_reports(db, "The governorship election in Kano State has not been postponed to 20 March.",
                                      now=NOW)
    assert negated["matches"] == []
    own = match_published_reports(db, TEXT, exclude_report_ids={str(report.id)}, now=NOW)
    assert own["matches"] == []


def test_latest_correction_is_used_and_old_reports_are_flagged_stale(db):
    _report(db, TEXT, visibility="public", status="published", published_days_ago=90,
            versions=(("SUPPORTED", TEXT), ("CONTRADICTED", TEXT)))
    match = match_published_reports(db, TEXT, now=NOW)["matches"][0]
    assert match["version"] == 2 and match["label"] == "CONTRADICTED"
    assert match["stale"] is True


def test_submitter_analysis_never_includes_matches():
    # Matching precision on the blind set is 0.70, so matches are reviewer-only.
    import inspect

    from app.services import submission_gateway
    assert "previous_fact_checks" not in inspect.getsource(submission_gateway)
    assert "claim_matching" not in inspect.getsource(submission_gateway)
