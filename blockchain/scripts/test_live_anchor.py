#!/usr/bin/env python3
"""Submit a live sample election report anchor to Arbitrum Sepolia and verify it.

Demonstrates end-to-end flow on your deployed contract:
1. Manifest generation & JCS canonicalisation
2. Domain-separated hashing
3. Merkle tree batching
4. On-chain transaction submission via AnchorClient
5. Confirmation polling (with canonical block reorg check)
6. Proof package generation
7. Independent on-chain verification using verify_manifest_and_package()

Usage:
    python blockchain/scripts/test_live_anchor.py
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from web3 import Web3

from integrity import (
    Outcome,
    build_batch,
    build_proof_package,
    report_hash,
)
from integrity.anchor import AnchorClient, AnchorStatus, schema_hash
from integrity.verify import format_text_output, verify_manifest_and_package

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(filepath: Path) -> None:
    if not filepath.exists():
        return
    for line in filepath.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def main():
    load_env_file(ROOT / ".env")

    rpc_url = os.getenv("BLOCKCHAIN_RPC_URL", "https://sepolia-rollup.arbitrum.io/rpc")
    private_key = os.getenv("DEPLOYER_PRIVATE_KEY")
    contract_addr = os.getenv("BLOCKCHAIN_CONTRACT_ADDRESS", "0x244353C23f4922D174E6D95995021dc103ff7F5a")

    if not private_key:
        sys.exit("Error: DEPLOYER_PRIVATE_KEY missing from blockchain/.env")

    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        sys.exit(f"Error: Unable to connect to RPC at {rpc_url}")

    chain_id = w3.eth.chain_id
    contract_checksum = Web3.to_checksum_address(contract_addr)
    account = w3.eth.account.from_key(private_key)

    print("=" * 70)
    print("LIVE ARBITRUM SEPOLIA INTEGRITY ANCHOR DEMO")
    print("=" * 70)
    print(f"Network:          Arbitrum Sepolia (Chain ID: {chain_id})")
    print(f"Contract:         {contract_checksum}")
    print(f"Relayer Account:  {account.address}")
    print(f"Relayer Balance:  {w3.from_wei(w3.eth.get_balance(account.address), 'ether')} ETH")
    print("=" * 70)

    # 1. Create a live sample manifest
    now_utc = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    report_id = str(uuid.uuid4())
    manifest = {
        "schema_version": "1.0",
        "report_id": report_id,
        "report_version": 1,
        "status": "PUBLISHED",
        "classification": "SUPPORTED",
        "claim": "INEC deployed Bimodal Voter Accreditation System (BVAS) nationwide.",
        "summary": "Independent electoral observers confirmed official BVAS deployment protocols.",
        "evidence_references": [
            {
                "evidence_id": "00000000-0000-4000-9000-000000000001",
                "url": "https://inecnigeria.org/elections/bvas-protocol",
                "publisher": "INEC Nigeria",
                "direction": "supports",
            }
        ],
        "review": {
            "decision": "approved",
            "reviewed_at": now_utc,
        },
        "published_at": now_utc,
    }

    print("\n1. Computing RFC 8785 canonical hash...")
    rh = report_hash(manifest)
    print(f"   Report Hash: {rh}")

    # 2. Build Merkle Batch
    print("2. Constructing Merkle tree batch...")
    batch = build_batch([rh])
    print(f"   Merkle Root: {batch.merkle_root}")
    print(f"   Batch ID:    {batch.batch_id}")

    # 3. Anchor via AnchorClient
    client = AnchorClient(w3, contract_checksum, private_key=private_key, confirmations_required=2)
    print(f"\n3. Submitting batch root to ReportIntegrityAnchor ({contract_checksum})...")
    submit_res = client.submit(
        batch_id=batch.batch_id,
        merkle_root=batch.merkle_root,
        leaf_count=batch.leaf_count,
        schema=schema_hash("1.0"),
    )

    if submit_res.status not in (AnchorStatus.SUBMITTED, AnchorStatus.CONFIRMED):
        sys.exit(f"Submission failed: status={submit_res.status}, reason={submit_res.reason_code}")

    tx_hash = submit_res.transaction_hash
    print(f"   Submitted Tx: {tx_hash}")
    print(f"   Arbiscan Tx:  https://sepolia.arbiscan.io/tx/{tx_hash}")

    # 4. Wait for confirmation
    print("4. Waiting for 2 block confirmations on Arbitrum Sepolia...")
    conf_res = None
    import time
    for _ in range(60):
        conf_res = client.check(tx_hash)
        if conf_res.status == AnchorStatus.CONFIRMED:
            print(f"   Confirmed at Block #{conf_res.block_number} ({conf_res.confirmations} confirmations)")
            break
        elif conf_res.status == AnchorStatus.FAILED:
            sys.exit("Transaction reverted on chain!")
        time.sleep(2)

    if not conf_res or conf_res.status != AnchorStatus.CONFIRMED:
        sys.exit("Timed out waiting for block confirmations.")

    # 5. Build Proof Package
    print("\n5. Building independent proof package...")
    proof_package = build_proof_package(
        manifest=manifest,
        batch=batch,
        leaf_index=0,
        chain_id=chain_id,
        contract_address=contract_checksum,
        transaction_hash=tx_hash,
        block_number=conf_res.block_number,
        block_hash=conf_res.block_hash,
        confirmation_status="CONFIRMED",
        confirmed_at=now_utc,
    )

    # Save to disk for CLI demonstration
    sample_dir = ROOT / "deployments" / "sample_report"
    sample_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = sample_dir / "manifest.json"
    package_file = sample_dir / "proof_package.json"
    manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    package_file.write_text(json.dumps(proof_package, indent=2), encoding="utf-8")
    print(f"   Saved manifest:      {manifest_file}")
    print(f"   Saved proof package: {package_file}")

    # 6. Verify via verify_manifest_and_package
    print("\n6. Verifying independently against Arbitrum Sepolia RPC...")
    result = verify_manifest_and_package(
        manifest,
        proof_package,
        rpc_url=rpc_url,
        contract_address=contract_checksum,
    )

    print("-" * 70)
    print(format_text_output(result))
    print("-" * 70)

    if result.outcome == Outcome.VERIFIED:
        print("\nSUCCESS! You can test independent verification anytime with:")
        print(f"python -m integrity.verify {manifest_file} {package_file} --rpc {rpc_url}")
    else:
        sys.exit(f"Verification did not succeed: {result.outcome}")


if __name__ == "__main__":
    main()
