"""Unit tests for AnchorClient error handling, --contract override, and lifecycle states."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

web3 = pytest.importorskip("web3")
from web3 import Web3  # noqa: E402
from web3.exceptions import ContractLogicError, TransactionNotFound, Web3Exception  # noqa: E402

from integrity import Outcome, build_batch, build_proof_package, report_hash, verify_proof_package  # noqa: E402
from integrity.anchor import AnchorClient, AnchorStatus, schema_hash  # noqa: E402
from integrity.verify import verify_manifest_and_package  # noqa: E402


CONTRACT = "0x244353C23f4922D174E6D95995021dc103ff7F5a"
OTHER_CONTRACT = "0x1111111111111111111111111111111111111111"
RELAYER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"
TX_HASH = "0x" + "aa" * 32
BLOCK_HASH = bytes.fromhex("bb" * 32)


def _sample_manifest_and_package():
    manifest = {
        "schema_version": "1.0",
        "report_id": "00000000-0000-4000-8000-000000000001",
        "report_version": 1,
        "status": "PUBLISHED",
        "classification": "SUPPORTED",
        "claim": "Polling opens at 08:00 AM.",
        "summary": "Confirmed by official timetable.",
        "evidence_references": [{"evidence_id": "00000000-0000-4000-9000-000000000001"}],
        "review": {"decision": "APPROVED", "reviewed_at": "2026-11-12T10:00:00Z"},
        "published_at": "2026-11-12T10:15:00Z",
    }
    rh = report_hash(manifest)
    batch = build_batch([rh])
    pkg = build_proof_package(
        manifest=manifest,
        batch=batch,
        leaf_index=0,
        chain_id=421614,
        contract_address=CONTRACT,
        transaction_hash=TX_HASH,
        block_number=100,
        block_hash="0x" + "bb" * 32,
        confirmation_status="CONFIRMED",
        confirmations=3,
    )
    return manifest, batch, pkg


def _mock_w3():
    w3 = MagicMock()
    w3.eth.chain_id = 421614
    w3.eth.account.from_key = Web3().eth.account.from_key
    w3.eth.contract.return_value = MagicMock(address=CONTRACT)
    return w3


def test_lookup_wraps_web3_exception_as_chain_unavailable():
    manifest, _, pkg = _sample_manifest_and_package()
    w3 = _mock_w3()
    w3.eth.contract.return_value.functions.isAnchored.return_value.call.side_effect = Web3Exception("rpc timeout")

    client = AnchorClient(w3, CONTRACT)
    assert verify_proof_package(manifest, pkg, client.lookup) is Outcome.CHAIN_UNAVAILABLE


def test_lookup_handles_malformed_contract_address():
    w3 = _mock_w3()
    client = AnchorClient(w3, CONTRACT)
    assert client.lookup(421614, "not-an-address", "0x" + "00" * 32) is None


def test_lookup_handles_contract_logic_error_as_not_found():
    w3 = _mock_w3()
    w3.eth.contract.return_value.functions.isAnchored.return_value.call.return_value = True
    w3.eth.contract.return_value.functions.getRoot.return_value.call.side_effect = ContractLogicError("reverted")
    client = AnchorClient(w3, CONTRACT)
    assert client.lookup(421614, CONTRACT, "0x" + "00" * 32) is None


def test_verify_manifest_and_package_requires_matching_contract_override(monkeypatch):
    manifest, batch, pkg = _sample_manifest_and_package()

    w3 = _mock_w3()
    w3.is_connected.return_value = True
    contract_mock = w3.eth.contract.return_value
    contract_mock.functions.isAnchored.return_value.call.return_value = True
    contract_mock.functions.getRoot.return_value.call.return_value = (
        bytes.fromhex(batch.merkle_root[2:]),
        1,
        bytes(32),
        "0x" + "11" * 20,
    )
    w3.eth.block_number = 105
    w3.eth.get_block.return_value = {"hash": BLOCK_HASH}
    w3.eth.get_transaction_receipt.return_value = {
        "status": 1,
        "blockNumber": 100,
        "blockHash": BLOCK_HASH,
    }
    contract_mock.events.RootAnchored.return_value.get_logs.return_value = [
        {
            "transactionHash": bytes.fromhex("aa" * 32),
            "blockNumber": 100,
            "blockHash": BLOCK_HASH,
        }
    ]

    import web3 as web3_mod

    fake_web3_cls = MagicMock(return_value=w3)
    fake_web3_cls.HTTPProvider = MagicMock()
    monkeypatch.setattr(web3_mod, "Web3", fake_web3_cls)

    res = verify_manifest_and_package(
        manifest,
        pkg,
        rpc_url="https://sepolia-rollup.arbitrum.io/rpc",
        contract_address=CONTRACT,
    )
    assert res.outcome == Outcome.VERIFIED
    assert res.contract_address == CONTRACT

    mismatched = dict(pkg, contract_address=OTHER_CONTRACT)
    rejected = verify_manifest_and_package(
        manifest,
        mismatched,
        rpc_url="https://sepolia-rollup.arbitrum.io/rpc",
        contract_address=CONTRACT,
    )
    assert rejected.outcome is Outcome.ANCHOR_NOT_FOUND


def test_submit_returns_retry_pending_on_web3_error():
    w3 = _mock_w3()
    w3.eth.contract.return_value.functions.isAnchored.return_value.call.side_effect = Web3Exception("502 bad gateway")
    client = AnchorClient(w3, CONTRACT, RELAYER_KEY)

    res = client.submit("0x" + "11" * 32, "0x" + "22" * 32, 1, schema_hash())
    assert res.status is AnchorStatus.RETRY_PENDING
    assert res.reason_code == "RPC_UNAVAILABLE"


def test_check_detects_replaced_and_dropped_transactions():
    w3 = _mock_w3()
    w3.eth.get_transaction_receipt.side_effect = TransactionNotFound("missing")
    client = AnchorClient(w3, CONTRACT, RELAYER_KEY)

    # If batch is already anchored via a replacement tx -> REPLACED
    w3.eth.contract.return_value.functions.isAnchored.return_value.call.return_value = True
    replaced = client.check(TX_HASH, batch_id="0x" + "11" * 32)
    assert replaced.status is AnchorStatus.REPLACED

    # If not anchored and still within max_pending_blocks -> SUBMITTED
    w3.eth.contract.return_value.functions.isAnchored.return_value.call.return_value = False
    w3.eth.block_number = 110
    pending = client.check(TX_HASH, batch_id="0x" + "11" * 32, submitted_at_block=100, max_pending_blocks=20)
    assert pending.status is AnchorStatus.SUBMITTED

    # If dropped beyond max_pending_blocks -> REORGED (triggers re-batching)
    w3.eth.block_number = 125
    dropped = client.check(TX_HASH, batch_id="0x" + "11" * 32, submitted_at_block=100, max_pending_blocks=20)
    assert dropped.status is AnchorStatus.REORGED


def test_relayer_balance_requires_key():
    w3 = _mock_w3()
    w3.eth.get_balance.return_value = 10**17
    read_only = AnchorClient(w3, CONTRACT)
    with pytest.raises(ValueError, match="private_key"):
        read_only.relayer_balance_wei()

    signer = AnchorClient(w3, CONTRACT, RELAYER_KEY)
    assert signer.relayer_balance_wei() == 10**17
