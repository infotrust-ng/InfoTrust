#!/usr/bin/env python3
"""Deploy ReportIntegrityAnchor to an approved Arbitrum network (One or Sepolia).

Signer material is accepted only from an injected environment variable or an
encrypted keystore path. No key material is read from argv or written to logs.

Usage:
    python scripts/deploy_testnet.py [--local] [--confirmations N]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from web3 import Web3

from integrity.chains import chain_label
from integrity.opsconfig import (
    ConfigError,
    checksum_address,
    load_env_file,
    normalise_tx_hash,
    require_allowed_chain,
    resolve_confirmations_required,
    resolve_signer,
    validate_rpc_url,
)

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "contracts" / "out" / "ReportIntegrityAnchor.sol" / "ReportIntegrityAnchor.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deploy ReportIntegrityAnchor to an approved Arbitrum network"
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


def resolve_role_addresses(
    admin: str | None,
    relayer: str | None,
    deployer_address: str,
    *,
    local: bool,
) -> tuple[str, str]:
    if local and not admin and not relayer:
        return deployer_address, deployer_address
    if not admin or not relayer:
        raise ConfigError("ADMIN_ADDRESS and ANCHOR_ADDRESS must both be configured")
    admin_address = checksum_address(admin, "ADMIN_ADDRESS")
    relayer_address = checksum_address(relayer, "ANCHOR_ADDRESS")
    deployer = checksum_address(deployer_address, "deployer address")
    if local:
        return admin_address, relayer_address
    if (
        admin_address.lower() == relayer_address.lower()
        or admin_address.lower() == deployer.lower()
        or relayer_address.lower() == deployer.lower()
    ):
        raise ConfigError("admin, relayer and deployer addresses must be distinct")
    return admin_address, relayer_address


def run_deployment(args: argparse.Namespace) -> None:
    rpc_url = validate_rpc_url(os.getenv("BLOCKCHAIN_RPC_URL"), allow_local=args.local)
    signer, signer_source = resolve_signer(
        private_key=os.getenv("DEPLOYER_PRIVATE_KEY"),
        keystore_path=os.getenv("DEPLOYER_KEYSTORE_PATH"),
        password=os.getenv("DEPLOYER_KEYSTORE_PASSWORD"),
    )
    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        raise ConfigError("cannot connect to the configured RPC endpoint")
    chain_id = require_allowed_chain(w3.eth.chain_id, local=args.local)
    confirmations_required = resolve_confirmations_required(
        chain_id, getattr(args, "confirmations", None)
    )
    deployer_address = signer.address
    admin_addr, relayer_addr = resolve_role_addresses(
        os.getenv("ADMIN_ADDRESS"),
        os.getenv("ANCHOR_ADDRESS"),
        deployer_address,
        local=args.local,
    )

    if not ARTIFACT.exists():
        raise ConfigError("contract artifact is missing; build the contracts first")

    balance_wei = w3.eth.get_balance(deployer_address)
    print("=" * 70)
    print("DEPLOYMENT CONFIGURATION")
    print("=" * 70)
    print(f"Network:          {chain_label(chain_id)} (Chain ID: {chain_id})")
    print("RPC endpoint:     <redacted>")
    print(f"Deployer Address: {deployer_address} ({signer_source})")
    print(f"Deployer Balance: {w3.from_wei(balance_wei, 'ether'):.6f} ETH")
    print(f"Initial Admin:    {admin_addr}")
    print(f"Initial Relayer:  {relayer_addr}")
    print(f"Confirmations:    {confirmations_required}")
    print("=" * 70)

    if balance_wei == 0:
        raise ConfigError("deployer account has no native balance on the configured chain")

    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    contract_factory = w3.eth.contract(
        abi=artifact["abi"], bytecode=artifact["bytecode"]["object"]
    )
    tx = contract_factory.constructor(admin_addr, relayer_addr).build_transaction(
        {
            "from": deployer_address,
            "nonce": w3.eth.get_transaction_count(deployer_address, "pending"),
            "chainId": chain_id,
        }
    )
    signed = signer.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    tx_hash_hex = normalise_tx_hash(tx_hash.hex(), "transaction hash")
    print("Transaction submitted")
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    if receipt["status"] != 1:
        raise ConfigError("deployment transaction reverted")

    deployed_address = receipt["contractAddress"]
    env_file = ROOT / ".env"
    if env_file.exists():
        content = env_file.read_text(encoding="utf-8")
        if "BLOCKCHAIN_CONTRACT_ADDRESS=" in content:
            content = re.sub(
                r'BLOCKCHAIN_CONTRACT_ADDRESS=.*',
                f'BLOCKCHAIN_CONTRACT_ADDRESS="{deployed_address}"',
                content,
            )
        else:
            content += f'\nBLOCKCHAIN_CONTRACT_ADDRESS="{deployed_address}"\n'
        env_file.write_text(content, encoding="utf-8")

    record_file = ROOT / "deployments" / f"deployment_{chain_id}.json"
    record_file.parent.mkdir(exist_ok=True)
    record = {
        "chain_id": chain_id,
        "network": chain_label(chain_id),
        "contract_address": deployed_address,
        "transaction_hash": tx_hash_hex,
        "block_number": receipt["blockNumber"],
        "deployer": deployer_address,
        "admin": admin_addr,
        "relayer": relayer_addr,
        "confirmations_required": confirmations_required,
        "deployed_at": datetime.now(timezone.utc).isoformat(),
    }
    record_file.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print("DEPLOYMENT SUCCESSFUL")
    print(f"Contract Address:  {deployed_address}")
    print(f"Transaction Hash:  {tx_hash_hex}")
    print(f"Block Number:      {receipt['blockNumber']}")
    print(f"Gas Used:          {receipt['gasUsed']:,}")
    print("Set BLOCKCHAIN_RPC_URL in the backend secret store (value redacted).")
    print(f"BLOCKCHAIN_CHAIN_ID={chain_id}")
    print(f"BLOCKCHAIN_CONTRACT_ADDRESS=\"{deployed_address}\"")
    print(f"BATCH_CONFIRMATIONS_REQUIRED={confirmations_required}")


def main() -> None:
    load_env_file(ROOT / ".env")
    load_env_file(ROOT.parent / ".env")
    args = build_parser().parse_args()
    try:
        run_deployment(args)
    except ConfigError as exc:
        sys.exit(f"Error: {exc}")
    except Exception:
        sys.exit("Error: deployment failed (details redacted)")


if __name__ == "__main__":
    main()
