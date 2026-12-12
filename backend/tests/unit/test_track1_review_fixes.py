"""Regression tests for the independent review of the Track 1 change (2026-12-12)."""

from datetime import datetime, timedelta, timezone

import pytest

from app.db.models import Assessment, ClaimCluster
from app.services.claim_matching import compare, profile
from app.services.claim_triage import triage_claim
from app.services.report_publication import REVIEW_QUEUE_WINDOW, review_queue
from tests.unit.test_track1_matching_privacy import NOW, TABLES, _claim, _report, db  # noqa: F401

TABLES.append(ClaimCluster.__table__)


@pytest.mark.parametrize("a, b", [
    ("Agents paid N1.5m in Kano", "Agents paid N1m in Kano"),
    ("Turnout was 2.5 million in Kano", "Turnout was 2 million in Kano"),
    ("Turnout was 2.5% in Kano", "Turnout was 2% in Kano"),
])
def test_decimal_quantities_are_not_truncated(a, b):
    assert compare(a, b)["equivalent"] is False


@pytest.mark.parametrize("a, b", [
    ("APC won the governorship election in Edo", "PDP won the governorship election in Edo"),
    ("Tinubu won the presidential election", "Obi won the presidential election"),
    ("APC WON THE GOVERNORSHIP ELECTION IN EDO", "PDP WON THE GOVERNORSHIP ELECTION IN EDO"),
    ("apc won the governorship election in edo", "pdp won the governorship election in edo"),
    ("Election was postponed in Lagos. Tinubu said so", "Election was postponed in Lagos. Atiku said so"),
])
def test_party_or_speaker_swap_never_matches_wherever_it_appears(a, b):
    assert compare(a, b)["equivalent"] is False
    assert compare(b, a)["equivalent"] is False


@pytest.mark.parametrize("negated, plain, language", [
    ("Àjọ INEC kò sún ìdìbò gómìnà ní Èkó", "Àjọ INEC sún ìdìbò gómìnà ní Èkó", "yo"),
    ("INEC egbughị ntuli aka na Enugu", "INEC egbu ntuli aka na Enugu", "ig"),
    ("INEC ba ta dage zabe ba a Kano", "INEC ta dage zabe a Kano", "ha"),
])
def test_yoruba_igbo_hausa_negation_vetoes_in_both_directions(negated, plain, language):
    assert compare(negated, plain, claim_language=language)["equivalent"] is False
    assert compare(plain, negated, claim_language=language)["equivalent"] is False
    assert compare(negated, negated, claim_language=language)["equivalent"] is True


@pytest.mark.parametrize("a, b", [
    ("INEC said no.", "INEC said yes."),
    ("BVAS was used in Kano", "BVAS was bypassed in Kano"),
    ("Results were approved in Kano", "Results were rejected in Kano"),
])
def test_opposite_predicates_and_bare_no_do_not_match(a, b):
    assert compare(a, b)["equivalent"] is False


@pytest.mark.parametrize("a, b", [
    ("INEC has postponed the Kano governorship election",
     "The Kano governorship election has been postponed by INEC"),
    ("BREAKING: INEC postpones Kano governorship election", "INEC postpones the Kano governorship election"),
])
def test_genuine_paraphrases_still_match(a, b):
    assert compare(a, b)["equivalent"] is True


def test_huge_numbers_and_long_text_do_not_crash():
    profile("1" * 5000)
    profile("1," * 5000)
    profile("word " * 50000)
    triage_claim("1" * 300000)


def test_corpus_with_malformed_number_does_not_break_matching(db):  # noqa: F811
    from app.services.claim_matching import match_published_reports
    _report(db, "Turnout was " + "9" * 6000 + " in Kano", visibility="public", status="published")
    _report(db, "The governorship election in Kano has been postponed", visibility="public", status="published")
    result = match_published_reports(db, "The Kano governorship election has been postponed", now=NOW)
    assert len(result["matches"]) == 1


def test_town_names_count_as_specific_like_state_names():
    kano = triage_claim("They say the election in Kano was postponed")
    ikeja = triage_claim("They say the election in Ikeja was postponed")
    assert (kano.score, kano.checkworthy) == (ikeja.score, ikeja.checkworthy)


def _pending(db, text, created):  # noqa: F811
    claim, assessment = _claim(db, text)
    assessment.status = "awaiting_review"
    assessment.created_at = created
    db.flush()
    return assessment


def test_new_urgent_claim_is_visible_during_a_backlog(db):  # noqa: F811
    start = NOW - timedelta(hours=2)
    for i in range(REVIEW_QUEUE_WINDOW + 5):
        _pending(db, f"Opinion number {i}: I think the weather is nice", start + timedelta(seconds=i))
    urgent = _pending(db, "INEC has postponed the Kano governorship election, stay at home and share",
                      NOW - timedelta(minutes=1))
    queue = review_queue(db, limit=5, now=NOW)
    assert queue[0]["assessment_id"] == str(urgent.id)


def test_old_low_priority_item_rises_with_waiting_time(db):  # noqa: F811
    old = _pending(db, "Voting procedure note for Kano polling unit 4", NOW - timedelta(days=10))
    fresh = _pending(db, "Polling unit 7 in Kano opened with BVAS today", NOW - timedelta(minutes=5))
    queue = review_queue(db, limit=2, now=NOW)
    old_row = next(r for r in queue if r["assessment_id"] == str(old.id))
    assert old_row["priority"]["waiting_bonus"] == 30
    assert queue[0]["assessment_id"] == str(old.id), [r["priority"]["score"] for r in queue]
    assert old_row["priority"]["score"] <= next(
        r for r in queue if r["assessment_id"] == str(fresh.id))["priority"]["score"] + 30
