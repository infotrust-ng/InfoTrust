import pytest

from app.services.integrity import (
    anchor_hash, build_manifest, canonical_hash, canonical_json_bytes, utc_ts,
)
from integrity import ManifestError
from datetime import datetime, timezone, timedelta


def payload(**over):
    p = {
        "report_id": "00000000-0000-4000-8000-000000000001", "version": 1,
        "claim": "Polling opens at 8am", "label": "SUPPORTED",
        "summary": "Confirmed by INEC.", "context": None, "uncertainty": None,
        "evidence": [{"id": "00000000-0000-4000-9000-000000000001",
                      "url": "https://inec.example/notice", "publisher": "INEC",
                      "excerpt": "Polls open at 8:00", "direction": "supports",
                      "published_at": None, "retrieved_at": "2026-11-12T10:00:00Z"}],
        "published_at": "2026-11-12T10:15:00Z", "last_checked_at": "2026-11-12T10:15:00Z",
        "reviewed_at": "2026-11-12T10:10:00Z", "review_status": "approved",
        "previous_version": None, "change_reason": None, "integrity": {"status": "pending"},
    }
    p.update(over)
    return p


def test_hash_is_stable_and_64_hex():
    h = canonical_hash(build_manifest(payload()))
    assert len(h) == 64 and h == h.lower()
    assert h == canonical_hash(build_manifest(payload()))
    assert anchor_hash(h) == "0x" + h


def test_integrity_block_never_affects_hash():
    a = canonical_hash(build_manifest(payload()))
    b = canonical_hash(build_manifest(payload(integrity={"status": "confirmed", "hash": "x"})))
    assert a == b


def test_nulls_are_omitted_not_hashed():
    m = build_manifest(payload())
    assert b"null" not in canonical_json_bytes(m)
    assert "context" not in m and "previous_version" not in m


def test_one_character_change_changes_hash():
    assert canonical_hash(build_manifest(payload())) != canonical_hash(
        build_manifest(payload(summary="Confirmed by INEC!")))


def test_evidence_order_does_not_matter():
    e2 = dict(payload()["evidence"][0], id="00000000-0000-4000-9000-000000000002")
    p1 = payload(evidence=payload()["evidence"] + [e2])
    p2 = payload(evidence=[e2] + payload()["evidence"])
    assert canonical_hash(build_manifest(p1)) == canonical_hash(build_manifest(p2))


def test_timestamps_must_be_whole_second_utc():
    with pytest.raises(ManifestError):
        canonical_hash(build_manifest(payload(published_at="2026-11-12T10:15:00.123456+00:00")))


def test_utc_ts_formats_whole_seconds_in_utc():
    t = datetime(2026, 11, 12, 11, 15, 0, 999, tzinfo=timezone(timedelta(hours=1)))
    assert utc_ts(t) == "2026-11-12T10:15:00Z"


def test_float_rejected():
    with pytest.raises(ManifestError):
        canonical_hash(build_manifest(payload(version=1.5)))
