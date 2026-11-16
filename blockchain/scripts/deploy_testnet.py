#!/usr/bin/env python3
"""Deploy ReportIntegrityAnchor to an EVM testnet (Arbitrum Sepolia).

Reads compiled artifact from contracts/out/ReportIntegrityAnchor.sol/ReportIntegrityAnchor.json
and deploys via Web3.py. Never deploys to Ethereum Mainnet (chain ID 1).

Usage:
    python scripts/deploy_testnet.py [--rpc $RPC_URL] [--private-key $KEY] [--admin $ADMIN] [--relayer $RELAYER]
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

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "contracts" / "out" / "ReportIntegrityAnchor.sol" / "ReportIntegrityAnchor.json"
DEFAULT_ARBITRUM_SEPOLIA_RPC = "https://sepolia-rollup.arbitrum.io/rpc"
ARBITRUM_SEPOLIA_CHAIN_ID = 421614


def load_env_file(filepath: Path) -> None:
    """Lightweight .env parser avoiding external dependencies."""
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
    # Load .env from blockchain/.env or project root .env if present
    load_env_file(ROOT / ".env")
    load_env_file(ROOT.parent / ".env")

    parser = argparse.ArgumentParser(description="Deploy ReportIntegrityAnchor to Arbitrum Sepolia")
    parser.add_argument(
        "--rpc",
        default=os.getenv("BLOCKCHAIN_RPC_URL", DEFAULT_ARBITRUM_SEPOLIA_RPC),
        help=f"EVM RPC URL (default: {DEFAULT_ARBITRUM_SEPOLIA_RPC})",
    )
    parser.add_argument(
        "--private-key",
        default=os.getenv("DEPLOYER_PRIVATE_KEY"),
        help="Deployer private key (0x...) - keep in .env",
    )
    parser.add_argument(
        "--admin",
        default=os.getenv("ADMIN_ADDRESS"),
        help="Admin address for DEFAULT_ADMIN_ROLE (defaults to deployer address if omitted)",
    )
    parser.add_argument(
        "--relayer",
        default=os.getenv("ANCHOR_ADDRESS"),
        help="Relayer address for ANCHOR_ROLE (defaults to deployer address if omitted)",
    )
    args = parser.parse_args()

    if not args.rpc:
        sys.exit("Error: RPC URL is required. Pass --rpc or set BLOCKCHAIN_RPC_URL.")
    if not args.private_key:
        sys.exit(
            "Error: Deployer private key is required.\n"
            "Create `blockchain/.env` and set `DEPLOYER_PRIVATE_KEY=\"0x...\"` or pass --private-key."
        )

    if not ARTIFACT.exists():
        sys.exit(f"Error: contract artifact not found at {ARTIFACT}. Run `forge build` in contracts/ first.")

    w3 = Web3(Web3.HTTPProvider(args.rpc))
    if not w3.is_connected():
        sys.exit(f"Error: cannot connect to RPC at {args.rpc}. Check network connection or RPC endpoint.")

    chain_id = w3.eth.chain_id
    if chain_id == 1:
        sys.exit("Error: mainnet deployment (chain ID 1) is strictly forbidden without team approval.")

    if chain_id == ARBITRUM_SEPOLIA_CHAIN_ID:
        network_name = "Arbitrum Sepolia Testnet"
    else:
        network_name = f"Custom Chain (ID: {chain_id})"

    deployer = w3.eth.account.from_key(args.private_key)
    admin_addr = Web3.to_checksum_address(args.admin) if args.admin else deployer.address
    relayer_addr = Web3.to_checksum_address(args.relayer) if args.relayer else deployer.address

    balance_wei = w3.eth.get_balance(deployer.address)
    balance_eth = w3.from_wei(balance_wei, "ether")

    print("=" * 70)
    print("DEPLOYMENT CONFIGURATION")
    print("=" * 70)
    print(f"Network:          {network_name} (Chain ID: {chain_id})")
    print(f"RPC URL:          {args.rpc}")
    print(f"Deployer Address: {deployer.address}")
    print(f"Deployer Balance: {balance_eth:.6f} ETH")
    print(f"Initial Admin:    {admin_addr}")
    print(f"Initial Relayer:  {relayer_addr}")
    print("=" * 70)

    if balance_wei == 0:
        sys.exit(
            f"Error: deployer account ({deployer.address}) has 0 ETH on {network_name}.\n"
            "Fund it using an Arbitrum Sepolia faucet (e.g., https://faucets.chain.link/arbitrum-sepolia) and retry."
        )

    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    abi = artifact["abi"]
    bytecode = artifact["bytecode"]["object"]

    contract_factory = w3.eth.contract(abi=abi, bytecode=bytecode)
    nonce = w3.eth.get_transaction_count(deployer.address, "pending")

    tx_params = {
        "from": deployer.address,
        "nonce": nonce,
        "chainId": chain_id,
    }

    print("\nEstimating gas and constructing transaction...")
    tx = contract_factory.constructor(admin_addr, relayer_addr).build_transaction(tx_params)

    print("Signing and broadcasting transaction...")
    signed = deployer.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    tx_hash_hex = tx_hash.hex()
    print(f"Transaction submitted: {tx_hash_hex}")
    print("Waiting for on-chain confirmation...")

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    if receipt["status"] != 1:
        sys.exit(f"Deployment transaction reverted! Receipt: {receipt}")

    deployed_address = receipt["contractAddress"]

    # Automatically persist to blockchain/.env so crashes or restarts don't lose the address
    env_file = ROOT / ".env"
    if env_file.exists():
        content = env_file.read_text(encoding="utf-8")
        if "BLOCKCHAIN_CONTRACT_ADDRESS=" in content:
            new_content = re.sub(
                r'BLOCKCHAIN_CONTRACT_ADDRESS=.*',
                f'BLOCKCHAIN_CONTRACT_ADDRESS="{deployed_address}"',
                content,
            )
        else:
            new_content = content + f'\nBLOCKCHAIN_CONTRACT_ADDRESS="{deployed_address}"\n'
        env_file.write_text(new_content, encoding="utf-8")
        print(f"Persisted contract address to {env_file}")

    # Save structured deployment record
    deployments_dir = ROOT / "deployments"
    deployments_dir.mkdir(exist_ok=True)
    record_file = deployments_dir / f"deployment_{chain_id}.json"
    record = {
        "chain_id": chain_id,
        "network": network_name,
        "contract_address": deployed_address,
        "transaction_hash": tx_hash_hex,
        "block_number": receipt["blockNumber"],
        "deployer": deployer.address,
        "admin": admin_addr,
        "relayer": relayer_addr,
        "deployed_at": datetime.now(timezone.utc).isoformat(),
    }
    record_file.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"Saved deployment record to {record_file}")
    print("\n" + "=" * 70)
    print("DEPLOYMENT SUCCESSFUL!")
    print("=" * 70)
    print(f"Contract Address:  {deployed_address}")
    print(f"Transaction Hash:  {tx_hash_hex}")
    print(f"Block Number:      {receipt['blockNumber']}")
    print(f"Gas Used:          {receipt['gasUsed']:,}")

    if chain_id == ARBITRUM_SEPOLIA_CHAIN_ID:
        print(f"Arbiscan Link:     https://sepolia.arbiscan.io/address/{deployed_address}")
        print(f"Tx Explorer:       https://sepolia.arbiscan.io/tx/{tx_hash_hex}")

    print("=" * 70)
    print("\nBackend environment variables to update:")
    print(f"BLOCKCHAIN_RPC_URL=\"{args.rpc}\"")
    print(f"BLOCKCHAIN_CHAIN_ID={chain_id}")
    print(f"BLOCKCHAIN_CONTRACT_ADDRESS=\"{deployed_address}\"")
    print("=" * 70)


if __name__ == "__main__":
    main()
