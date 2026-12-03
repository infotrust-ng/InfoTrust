#!/usr/bin/env python3
"""Submit one synthetic sample anchor to an approved Arbitrum network and verify it.

The relayer signer is read from ANCHOR_PRIVATE_KEY or ANCHOR_KEYSTORE_PATH.
No key material is accepted from argv or printed. Set ALLOW_LIVE_ANCHOR=1 to
acknowledge that this script broadcasts a real transaction (or pass --local for
isolated Anvil testing).

Usage:
    python scripts/test_live_anchor.py [--local] [--confirmations N]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from web3 import Web3

from integrity import Outcome, build_batch, build_proof_package, report_hash
from integrity.anchor import AnchorClient, AnchorStatus, schema_hash
from integrity.chains import chain_label
from integrity.opsconfig import (
    ConfigError,
    checksum_address,
    load_env_file,
    require_allowed_chain,
    resolve_confirmations_required,
    resolve_signer,
    validate_rpc_url,
)
from integrity.verify import format_text_output, verify_manifest_and_package

ROOT = Path(__file__).resolve().parent.parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Submit and verify one synthetic anchor on an approved Arbitrum network"
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Explicit isolated-local mode: loopback RPC, chain 31337 only",
    )
    parser.add_argument(
        "--confirmations",
        type=int,
        default=None,
        help="Required confirmation depth override (defaults: 12 on 42161, 3 on 421614/31337)",
    )
    return parser


def run_live_anchor(*, local: bool = False, confirmations: int | None = None) -> None:
    if not local and os.getenv("ALLOW_LIVE_ANCHOR") != "1":
        raise ConfigError("set ALLOW_LIVE_ANCHOR=1 to acknowledge live anchor submission")
    rpc_url = validate_rpc_url(os.getenv("BLOCKCHAIN_RPC_URL"), allow_local=local)
    signer, signer_source = resolve_signer(
        private_key=os.getenv("ANCHOR_PRIVATE_KEY"),
        keystore_path=os.getenv("ANCHOR_KEYSTORE_PATH"),
        password=os.getenv("ANCHOR_KEYSTORE_PASSWORD"),
    )
    expected_relayer = checksum_address(os.getenv("ANCHOR_ADDRESS"), "ANCHOR_ADDRESS")
    contract_addr = checksum_address(
        os.getenv("BLOCKCHAIN_CONTRACT_ADDRESS"), "BLOCKCHAIN_CONTRACT_ADDRESS"
    )

    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        raise ConfigError("cannot connect to the configured RPC endpoint")
    chain_id = require_allowed_chain(w3.eth.chain_id, local=local)
    confirmations_required = resolve_confirmations_required(chain_id, confirmations)

    client = AnchorClient(
        w3,
        contract_addr,
        private_key=signer.key.hex(),
        confirmations_required=confirmations_required,
    )
    if signer.address.lower() != expected_relayer.lower():
        raise ConfigError("signer address does not match the configured relayer")
    if not client.has_anchor_role(signer.address):
        raise ConfigError("signer does not hold ANCHOR_ROLE on the configured contract")

    print("=" * 70)
    print("APPROVED NETWORK INTEGRITY ANCHOR CHECK")
    print("=" * 70)
    print(f"Network:          {chain_label(chain_id)} (Chain ID: {chain_id})")
    print("RPC endpoint:     <redacted>")
    print(f"Contract:         {contract_addr}")
    print(f"Relayer Account:  {signer.address} ({signer_source})")
    print(f"Confirmations:    {confirmations_required}")
    print("=" * 70)

    now_utc = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "schema_version": "1.0",
        "report_id": str(uuid.uuid4()),
        "report_version": 1,
        "status": "PUBLISHED",
        "classification": "SUPPORTED",
        "claim": "Synthetic integrity fixture; not a factual election claim.",
        "summary": "Synthetic fixture generated solely to exercise the anchor flow.",
        "evidence_references": [],
        "review": {"decision": "APPROVED", "reviewed_at": now_utc},
        "published_at": now_utc,
    }

    rh = report_hash(manifest)
    batch = build_batch([rh])
    submit_res = client.submit(
        batch_id=batch.batch_id,
        merkle_root=batch.merkle_root,
        leaf_count=batch.leaf_count,
        schema=schema_hash("1.0"),
    )
    if submit_res.status not in (AnchorStatus.SUBMITTED, AnchorStatus.CONFIRMED):
        raise ConfigError(f"submission failed with status {submit_res.status.value}")

    tx_hash = submit_res.transaction_hash
    confirmation = None
    for _ in range(60):
        confirmation = client.check(tx_hash)
        if confirmation.status is AnchorStatus.CONFIRMED:
            break
        if confirmation.status is AnchorStatus.FAILED:
            raise ConfigError("anchor transaction reverted")
        time.sleep(2)
    if confirmation is None or confirmation.status is not AnchorStatus.CONFIRMED:
        raise ConfigError("timed out waiting for confirmations")

    proof_package = build_proof_package(
        manifest=manifest,
        batch=batch,
        leaf_index=0,
        chain_id=chain_id,
        contract_address=contract_addr,
        transaction_hash=tx_hash,
        block_number=confirmation.block_number,
        block_hash=confirmation.block_hash,
        confirmation_status="CONFIRMED",
        confirmations=confirmation.confirmations,
        confirmed_at=now_utc,
    )
    sample_dir = ROOT / "deployments" / "sample_report"
    sample_dir.mkdir(parents=True, exist_ok=True)
    (sample_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    (sample_dir / "proof_package.json").write_text(
        json.dumps(proof_package, indent=2), encoding="utf-8"
    )

    result = verify_manifest_and_package(
        manifest,
        proof_package,
        rpc_url=rpc_url,
        contract_address=contract_addr,
        confirmations=confirmations_required,
        allow_local_chain=local,
    )
    print("-" * 70)
    print(format_text_output(result))
    print("-" * 70)
    if result.outcome is not Outcome.VERIFIED:
        raise ConfigError(f"independent verification outcome was {result.outcome.value}")
    print("Independent on-chain verification succeeded for this synthetic fixture.")
    print('Offline recheck: python -m integrity.verify manifest.json proof_package.json --offline')
    print('Online recheck:  python -m integrity.verify manifest.json proof_package.json --rpc "$BLOCKCHAIN_RPC_URL"')


def main() -> None:
    load_env_file(ROOT / ".env")
    args = build_parser().parse_args()
    try:
        run_live_anchor(local=args.local, confirmations=args.confirmations)
    except ConfigError as exc:
        sys.exit(f"Error: {exc}")
    except Exception:
        sys.exit("Error: live anchor check failed (details redacted)")


if __name__ == "__main__":
    main()
