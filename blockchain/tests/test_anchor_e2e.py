"""End-to-end test against a local anvil chain.

Skipped automatically unless `anvil` is on PATH, web3 is installed and the
contract is built (`cd contracts && forge build`).
"""

import json
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

web3 = pytest.importorskip("web3")
from web3 import Web3  # noqa: E402

from integrity import (  # noqa: E402
    Outcome, build_batch, build_proof_package, report_hash, verify_proof_package,
)
from integrity.anchor import AnchorClient, AnchorStatus, schema_hash  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "contracts" / "out" / "ReportIntegrityAnchor.sol" / "ReportIntegrityAnchor.json"

# Well-known public anvil dev keys. Test-only, never use anywhere real.
ADMIN_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
RELAYER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"
STRANGER_KEY = "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a"

pytestmark = pytest.mark.skipif(
    shutil.which("anvil") is None or not ARTIFACT.exists(),
    reason="anvil or built contract artifact not available",
)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def chain():
    port = free_port()
    proc = subprocess.Popen(["anvil", "--port", str(port), "--silent"])
    w3 = Web3(Web3.HTTPProvider(f"http://127.0.0.1:{port}"))
    for _ in range(50):
        try:
            if w3.is_connected():
                break
        except Exception:
            pass
        time.sleep(0.1)
    yield w3
    proc.terminate()
    proc.wait(timeout=5)


def deploy(w3):
    art = json.loads(ARTIFACT.read_text())
    admin = w3.eth.account.from_key(ADMIN_KEY)
    relayer = w3.eth.account.from_key(RELAYER_KEY)
    c = w3.eth.contract(abi=art["abi"], bytecode=art["bytecode"]["object"])
    tx = c.constructor(admin.address, relayer.address).build_transaction(
        {"from": admin.address, "nonce": w3.eth.get_transaction_count(admin.address)}
    )
    rc = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(admin.sign_transaction(tx).raw_transaction)
    )
    return rc["contractAddress"]


def manifest(n):
    return {
        "schema_version": "1.0",
        "report_id": f"00000000-0000-4000-8000-{n:012d}",
        "report_version": 1, "status": "PUBLISHED", "classification": "SUPPORTED",
        "claim": f"claim {n}", "summary": "summary", "evidence_references": [],
        "review": {"decision": "APPROVED", "reviewed_at": "2026-11-12T10:00:00Z"},
        "published_at": "2026-11-12T10:15:00Z",
    }


def test_full_lifecycle(chain):
    w3 = chain
    addr = deploy(w3)
    client = AnchorClient(w3, addr, RELAYER_KEY, confirmations_required=3)

    ms = [manifest(i) for i in range(1, 6)]
    batch = build_batch([report_hash(m) for m in ms])

    res = client.submit(batch.batch_id, batch.merkle_root, batch.leaf_count, schema_hash())
    assert res.status is AnchorStatus.SUBMITTED and res.transaction_hash

    # Idempotent: resubmitting does not send a second transaction.
    again = client.submit(batch.batch_id, batch.merkle_root, batch.leaf_count, schema_hash())
    assert again.reason_code == "ALREADY_ANCHORED" and again.transaction_hash is None

    # Mined by anvil automine: 1 confirmation, below the policy of 3.
    first = client.check(res.transaction_hash)
    assert first.status is AnchorStatus.SUBMITTED and first.confirmations == 1

    pkg = build_proof_package(
        manifest=ms[2], batch=batch, leaf_index=2, chain_id=client.chain_id,
        contract_address=addr, transaction_hash=res.transaction_hash,
        confirmation_status="SUBMITTED",
    )
    assert verify_proof_package(ms[2], pkg, client.lookup, allow_local_chain=True) is Outcome.ANCHOR_PENDING

    w3.provider.make_request("anvil_mine", [3])
    done = client.check(res.transaction_hash)
    assert done.status is AnchorStatus.CONFIRMED

    pkg = build_proof_package(
        manifest=ms[2], batch=batch, leaf_index=2, chain_id=client.chain_id,
        contract_address=addr, transaction_hash=res.transaction_hash,
        block_number=done.block_number, block_hash=done.block_hash,
        confirmation_status="CONFIRMED", confirmations=done.confirmations,
    )
    assert verify_proof_package(ms[2], pkg, client.lookup, allow_local_chain=True) is Outcome.VERIFIED

    # Change one character: verification must fail.
    tampered = dict(ms[2], summary="summary.")
    assert verify_proof_package(tampered, pkg, client.lookup, allow_local_chain=True) is Outcome.HASH_MISMATCH

    # Unknown batch is not found on chain.
    other = build_batch([report_hash(manifest(99))])
    pkg2 = build_proof_package(
        manifest=manifest(99), batch=other, leaf_index=0, chain_id=client.chain_id,
        contract_address=addr, transaction_hash=res.transaction_hash,
    )
    assert verify_proof_package(
        manifest(99), pkg2, client.lookup, allow_local_chain=True
    ) is Outcome.ANCHOR_NOT_FOUND


def test_unauthorised_signer_cannot_anchor(chain):
    w3 = chain
    addr = deploy(w3)
    rogue = AnchorClient(w3, addr, STRANGER_KEY)
    batch = build_batch([report_hash(manifest(1))])
    res = rogue.submit(batch.batch_id, batch.merkle_root, batch.leaf_count, schema_hash())
    # anvil rejects at gas estimation (revert) -> classified failure, nothing on chain
    assert res.status is AnchorStatus.FAILED
    assert not rogue.is_anchored(batch.batch_id)


def test_reorg_detected(chain):
    w3 = chain
    addr = deploy(w3)
    client = AnchorClient(w3, addr, RELAYER_KEY, confirmations_required=1)
    batch = build_batch([report_hash(manifest(1))])
    snap = w3.provider.make_request("evm_snapshot", [])["result"]
    res = client.submit(batch.batch_id, batch.merkle_root, batch.leaf_count, schema_hash())
    w3.eth.wait_for_transaction_receipt(res.transaction_hash, timeout=5)
    assert client.check(res.transaction_hash).status is AnchorStatus.CONFIRMED
    w3.provider.make_request("evm_revert", [snap])
    w3.provider.make_request("anvil_mine", [2])
    after = client.check(res.transaction_hash)
    # The transaction vanished from the canonical chain: not CONFIRMED any more.
    assert after.status in (AnchorStatus.SUBMITTED, AnchorStatus.REORGED)
    assert not client.is_anchored(batch.batch_id)
