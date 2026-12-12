"""VERIFY: attribution distinguishes exact quotation, bounded paraphrase and no evidence."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import Document, DocumentSupersession, Source, User
from app.schemas.assessment import VerdictCategory
from app.schemas.common import VerificationLabel
from app.services.claim_verification import (
    Decision,
    attribution_check,
    limit_by_attribution,
    paraphrase_in_text,
    plausible_speaker,
    statement_in_text,
)

PAGE = ("Voter guide. Strict rule: NO CARD, NO BALLOT! Every voter is checked on the device. "
        "The Chairman said the Commission will never accept results with over-voting. "
        "Collation ends when every ward has reported.")


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[User.__table__, Source.__table__, Document.__table__,
                                             DocumentSupersession.__table__])
    session = sessionmaker(bind=engine)()
    now = datetime.now(timezone.utc) - timedelta(days=1)
    reviewer = User(external_subject="reviewer-verify", role="reviewer")
    session.add(reviewer)
    session.flush()
    source = Source(name="Independent National Electoral Commission", base_url="https://inecnigeria.org",
                    publisher="INEC", source_type="official", crawl_method="http", is_enabled=True, approved_at=now)
    session.add(source)
    session.flush()
    session.add(Document(source_id=source.id, canonical_url="https://inecnigeria.org/guide", title="Voter guide",
                         publisher="INEC", retrieved_at=now, language="en", text_content=PAGE, content_hash="c" * 64,
                         normalisation_version="v1", reviewed_by=reviewer.id, reviewed_at=now, is_public=True))
    session.commit()
    yield session
    session.close()
    engine.dispose()


def check(db, text, speaker="INEC", **structure):
    return attribution_check(db, SimpleNamespace(claim_text=text), {"speaker": speaker, **structure})


def test_reported_speech_paraphrase_is_supported_but_not_called_a_quotation(db):
    assert check(db, "INEC says there is no ballot without a card.") == "paraphrase_supported"


def test_paraphrase_that_flips_negation_is_not_found(db):
    # Minimal pair: same words, one negation removed.
    assert check(db, "INEC says there is a ballot without a card.") == "not_found"


def test_same_wording_is_statement_found(db):
    assert check(db, "INEC says every voter is checked on the device.") == "statement_found_in_source"


def test_direct_quotation_requires_the_exact_words(db):
    assert check(db, 'INEC: "Every voter is checked on the device."') == "statement_found_in_source"
    # Same meaning, different words: a direct quotation is not confirmed by a paraphrase.
    assert check(db, 'INEC: "No voter gets a ballot without a card."') == "not_found"


def test_role_speaker_needs_the_role_in_the_organisation_document(db):
    assert check(db, "The INEC Chairman said the Commission will never accept results with over-voting.",
                 speaker="INEC Chairman") == "statement_found_in_source"
    assert check(db, "The INEC Secretary said the Commission will never accept results with over-voting.",
                 speaker="INEC Secretary") == "not_found"


def test_other_organisation_is_not_found(db):
    assert check(db, "APC says every voter is checked on the device.", speaker="APC") == "not_found"


def test_denial_frame_counts_as_negation():
    text = "The officer stated that he never operated a private polling unit."
    assert paraphrase_in_text("The officer denied ever operating a private polling unit.", text, ignore=("officer",))
    assert not paraphrase_in_text("The officer admitted operating a private polling unit.", text, ignore=("officer",))


def test_same_wording_check_respects_negation():
    text = "The Commission has fixed Saturday 4 March 2028 for the senatorial election."
    assert statement_in_text("Saturday 4 March 2028 fixed for senatorial election by the Commission", text)
    assert not statement_in_text("The Commission has not fixed Saturday 4 March 2028 for the senatorial election",
                                 text)


def test_paraphrase_needs_matching_numbers():
    text = "Each polling unit serves at most 750 voters."
    assert paraphrase_in_text("INEC says a polling unit serves at most 750 voters.", text)
    assert not paraphrase_in_text("INEC says a polling unit serves at most 900 voters.", text)


def test_clause_is_not_a_plausible_speaker(db):
    assert plausible_speaker("The INEC chairman") and plausible_speaker("INEC")
    assert not plausible_speaker("INEC is building storage in all")
    assert check(db, "INEC is building storage in all states.", speaker="INEC is building storage in all") is None


def _decision(label):
    return Decision(label, VerdictCategory.SUPPORTED, [], "s", None, 0.9)


@pytest.mark.parametrize("attribution", ["not_found", "not_checked"])
def test_missing_attribution_evidence_limits_a_true_verdict(attribution):
    limited = limit_by_attribution(_decision(VerificationLabel.SUPPORTED), attribution)
    assert limited.label == VerificationLabel.REVIEW_REQUIRED and "attribution_unverified" in limited.reasons
    assert limited.category == VerdictCategory.SUPPORTED  # kept for reviewers


@pytest.mark.parametrize("attribution", [None, "statement_found_in_source", "paraphrase_supported"])
def test_attribution_evidence_or_no_speaker_leaves_the_verdict(attribution):
    assert limit_by_attribution(_decision(VerificationLabel.SUPPORTED), attribution).label == VerificationLabel.SUPPORTED


def test_false_verdict_is_not_limited_by_missing_attribution():
    decision = limit_by_attribution(_decision(VerificationLabel.CONTRADICTED), "not_found")
    assert decision.label == VerificationLabel.CONTRADICTED
