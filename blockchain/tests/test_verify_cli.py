"""Tests for the independent verification CLI (python -m integrity.verify).

Verifies the Definition of Done:
    Changing one character of a published manifest makes verification fail,
    shown by an automated test and the CLI.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from integrity import (
    Outcome,
    build_batch,
    build_proof_package,
    report_hash,
)
from integrity.verify import (
    exit_code_for_outcome,
    format_text_output,
    main,
    verify_manifest_and_package,
)


@pytest.fixture
def valid_manifest() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "report_id": "00000000-0000-4000-8000-000000000001",
        "report_version": 1,
        "status": "PUBLISHED",
        "classification": "SUPPORTED",
        "claim": "Polling opens at 08:00 AM nationwide.",
        "summary": "Confirmed by official INEC electoral guidelines.",
        "evidence_references": [
            {
                "evidence_id": "00000000-0000-4000-9000-000000000001",
                "url": "https://inecnigeria.org/guidelines",
                "publisher": "INEC",
                "direction": "supports",
            }
        ],
        "review": {
            "decision": "approved",
            "reviewed_at": "2026-11-12T10:10:00Z",
        },
        "published_at": "2026-11-12T10:15:00Z",
    }


@pytest.fixture
def valid_proof_package(valid_manifest: dict[str, Any]) -> dict[str, Any]:
    rh = report_hash(valid_manifest)
    batch = build_batch([rh])
    return build_proof_package(
        manifest=valid_manifest,
        batch=batch,
        leaf_index=0,
        chain_id=421614,
        contract_address="0x1111111111111111111111111111111111111111",
        transaction_hash="0x2222222222222222222222222222222222222222222222222222222222222222",
        block_number=1000,
        block_hash="0x3333333333333333333333333333333333333333333333333333333333333333",
        confirmation_status="CONFIRMED",
        confirmed_at="2026-11-12T10:20:00Z",
        confirmations=3,
    )


@pytest.fixture
def metadata_free_package(valid_manifest: dict[str, Any]) -> dict[str, Any]:
    rh = report_hash(valid_manifest)
    batch = build_batch([rh])
    return build_proof_package(manifest=valid_manifest, batch=batch, leaf_index=0)


def test_offline_consistency_success(valid_manifest, metadata_free_package):
    res = verify_manifest_and_package(valid_manifest, metadata_free_package, offline=True)
    assert res.outcome == Outcome.OFFLINE_CONSISTENT
    assert res.to_dict()["verified"] is False
    assert res.to_dict()["offline_consistent"] is True
    assert res.report_id == valid_manifest["report_id"]
    assert res.report_version == 1
    assert exit_code_for_outcome(res.outcome) == 5


def test_offline_rejects_package_transaction_metadata(valid_manifest, valid_proof_package):
    res = verify_manifest_and_package(valid_manifest, valid_proof_package, offline=True)
    assert res.outcome == Outcome.INVALID_ANCHOR_METADATA
    assert res.to_dict()["verified"] is False


def test_definition_of_done_single_character_tampering(valid_manifest, valid_proof_package):
    """DoD: Changing one character of a published manifest makes verification fail."""
    tampered_manifest = dict(valid_manifest)
    # Change just one character in the claim ("Polling" -> "Polling!")
    tampered_manifest["claim"] = "Polling opens at 08:00 AM nationwide!"

    res = verify_manifest_and_package(tampered_manifest, valid_proof_package, offline=True)
    assert res.outcome == Outcome.HASH_MISMATCH
    assert res.computed_report_hash != res.expected_report_hash
    assert exit_code_for_outcome(res.outcome) == 1


def test_tampered_merkle_root_fails(valid_manifest, valid_proof_package):
    tampered_pkg = dict(valid_proof_package)
    tampered_pkg["merkle_root"] = "0x" + "00" * 32

    res = verify_manifest_and_package(valid_manifest, tampered_pkg, offline=True)
    assert res.outcome == Outcome.INVALID_MERKLE_PROOF
    assert exit_code_for_outcome(res.outcome) == 1


def test_invalid_manifest_floats_fail(valid_manifest, valid_proof_package):
    tampered_manifest = dict(valid_manifest)
    tampered_manifest["score"] = 0.95  # Floats forbidden by RFC 8785 integrity contract

    res = verify_manifest_and_package(tampered_manifest, valid_proof_package, offline=True)
    assert res.outcome == Outcome.INVALID_MANIFEST
    assert exit_code_for_outcome(res.outcome) == 1


def test_cli_execution_offline_success(tmp_path: Path, valid_manifest, metadata_free_package, capsys):
    manifest_path = tmp_path / "manifest.json"
    package_path = tmp_path / "package.json"

    manifest_path.write_text(json.dumps(valid_manifest), encoding="utf-8")
    package_path.write_text(json.dumps(metadata_free_package), encoding="utf-8")

    exit_code = main([str(manifest_path), str(package_path), "--offline"])
    assert exit_code == 5

    captured = capsys.readouterr()
    assert "[OFFLINE CONSISTENT]" in captured.out
    assert "NOT independently verified" in captured.out
    assert valid_manifest["report_id"] in captured.out


def test_cli_execution_tampered_manifest_fails_dod(tmp_path: Path, valid_manifest, valid_proof_package, capsys):
    """CLI automated test for DoD."""
    manifest_path = tmp_path / "manifest.json"
    package_path = tmp_path / "package.json"

    tampered_manifest = dict(valid_manifest)
    tampered_manifest["summary"] = "Confirmed by official INEC electoral guidelines." + " "  # Single space added
    manifest_path.write_text(json.dumps(tampered_manifest), encoding="utf-8")
    package_path.write_text(json.dumps(valid_proof_package), encoding="utf-8")

    exit_code = main([str(manifest_path), str(package_path), "--offline"])
    assert exit_code == 1

    captured = capsys.readouterr()
    assert "[FAILED]" in captured.out
    assert "HASH_MISMATCH" in captured.out


def test_cli_json_output(tmp_path: Path, valid_manifest, metadata_free_package, capsys):
    manifest_path = tmp_path / "manifest.json"
    package_path = tmp_path / "package.json"

    manifest_path.write_text(json.dumps(valid_manifest), encoding="utf-8")
    package_path.write_text(json.dumps(metadata_free_package), encoding="utf-8")

    exit_code = main([str(manifest_path), str(package_path), "--offline", "--json"])
    assert exit_code == 5

    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["outcome"] == "OFFLINE_CONSISTENT"
    assert data["verified"] is False
    assert data["independently_verified"] is False
    assert data["offline_consistent"] is True
    assert data["report_id"] == valid_manifest["report_id"]


def test_cli_missing_rpc_and_offline_errors(tmp_path: Path, valid_manifest, valid_proof_package, capsys):
    manifest_path = tmp_path / "manifest.json"
    package_path = tmp_path / "package.json"

    manifest_path.write_text(json.dumps(valid_manifest), encoding="utf-8")
    package_path.write_text(json.dumps(valid_proof_package), encoding="utf-8")

    exit_code = main([str(manifest_path), str(package_path)])
    assert exit_code == 4

    captured = capsys.readouterr()
    assert "Error: --rpc URL is required" in captured.err


def test_cli_missing_files_error(tmp_path: Path, capsys):
    missing_manifest = tmp_path / "nonexistent.json"
    package_path = tmp_path / "package.json"
    package_path.write_text("{}", encoding="utf-8")

    exit_code = main([str(missing_manifest), str(package_path), "--offline"])
    assert exit_code == 4

    captured = capsys.readouterr()
    assert "manifest file not found" in captured.err


def _trusted_anchor(pkg, *, confirmed: bool):
    return {
        "merkle_root": pkg["merkle_root"],
        "leaf_count": pkg["leaf_count"],
        "confirmed": confirmed,
        "chain_id": pkg["chain_id"],
        "contract_address": pkg["contract_address"],
        "transaction_hash": pkg["transaction_hash"],
        "block_number": pkg["block_number"],
        "block_hash": pkg["block_hash"],
        "confirmations": 3 if confirmed else 1,
        "receipt_status": 1,
        "reorged": False,
    }


def test_mock_onchain_lookup_confirmed(valid_manifest, valid_proof_package):
    from integrity import verify_proof_package

    outcome = verify_proof_package(
        valid_manifest,
        valid_proof_package,
        anchor_lookup=lambda *_: _trusted_anchor(valid_proof_package, confirmed=True),
    )
    assert outcome == Outcome.VERIFIED


def test_mock_onchain_lookup_pending(valid_manifest, valid_proof_package):
    from integrity import verify_proof_package

    outcome = verify_proof_package(
        valid_manifest,
        valid_proof_package,
        anchor_lookup=lambda *_: _trusted_anchor(valid_proof_package, confirmed=False),
    )
    assert outcome == Outcome.ANCHOR_PENDING


def test_committed_sample_report_metadata_rejected_offline():
    """The committed sample carries transaction claims that cannot be checked offline."""
    sample_dir = Path(__file__).resolve().parent.parent / "deployments" / "sample_report"
    manifest_path = sample_dir / "manifest.json"
    package_path = sample_dir / "proof_package.json"

    assert manifest_path.exists(), "Sample manifest must exist"
    assert package_path.exists(), "Sample proof package must exist"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pkg = json.loads(package_path.read_text(encoding="utf-8"))

    res = verify_manifest_and_package(manifest, pkg, offline=True)
    assert res.outcome == Outcome.INVALID_ANCHOR_METADATA
    assert res.to_dict()["verified"] is False
    assert res.report_id == "976ac4b3-2523-4e08-b59c-d5ba11d2ae33"
    assert res.report_version == 1
    assert pkg["chain_id"] == 421614
    assert pkg["contract_address"] == "0x244353C23f4922D174E6D95995021dc103ff7F5a"
    assert pkg["transaction_hash"] == "0xbd96c2de5f75d871a3c74f0beb4327d082908c872071717a2ffc0e772e4fded4"

