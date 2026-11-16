#!/usr/bin/env python3
"""Deploy ReportIntegrityAnchor to an EVM testnet.

Reads compiled artifact from contracts/out/ReportIntegrityAnchor.sol/ReportIntegrityAnchor.json
and deploys via Web3.py. Never deploys to Ethereum Mainnet (chain ID 1).

Usage:
    python scripts/deploy_testnet.py --rpc $RPC_URL --private-key $KEY --admin $ADMIN --relayer $RELAYER
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from web3 import Web3

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "contracts" / "out" / "ReportIntegrityAnchor.sol" / "ReportIntegrityAnchor.json"


def main():
    parser = argparse.ArgumentParser(description="Deploy ReportIntegrityAnchor to an EVM testnet")
    parser.add_argument("--rpc", default=os.getenv("BLOCKCHAIN_RPC_URL"), help="EVM RPC URL")
    parser.add_argument("--private-key", default=os.getenv("DEPLOYER_PRIVATE_KEY"), help="Deployer private key (0x...)")
    parser.add_argument("--admin", default=os.getenv("ADMIN_ADDRESS"), help="Admin address for DEFAULT_ADMIN_ROLE")
    parser.add_argument("--relayer", default=os.getenv("ANCHOR_ADDRESS"), help="Relayer address for ANCHOR_ROLE")
    args = parser.parse_args()

    if not args.rpc:
        sys.exit("Error: --rpc or BLOCKCHAIN_RPC_URL environment variable is required.")
    if not args.private_key:
        sys.exit("Error: --private-key or DEPLOYER_PRIVATE_KEY environment variable is required.")
    if not args.admin:
        sys.exit("Error: --admin or ADMIN_ADDRESS environment variable is required.")
    if not args.relayer:
        sys.exit("Error: --relayer or ANCHOR_ADDRESS environment variable is required.")

    if not ARTIFACT.exists():
        sys.exit(f"Error: contract artifact not found at {ARTIFACT}. Run `forge build` in contracts/ first.")

    w3 = Web3(Web3.HTTPProvider(args.rpc))
    if not w3.is_connected():
        sys.exit(f"Error: cannot connect to RPC at {args.rpc}")

    chain_id = w3.eth.chain_id
    if chain_id == 1:
        sys.exit("Error: mainnet deployment (chain ID 1) is strictly forbidden without team approval.")

    deployer = w3.eth.account.from_key(args.private_key)
    admin_addr = Web3.to_checksum_address(args.admin)
    relayer_addr = Web3.to_checksum_address(args.relayer)

    print(f"Connected to chain ID {chain_id}")
    print(f"Deployer address: {deployer.address}")
    print(f"Deployer balance: {w3.from_wei(w3.eth.get_balance(deployer.address), 'ether')} ETH")
    print(f"Initial Admin:    {admin_addr}")
    print(f"Initial Relayer:  {relayer_addr}")

    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    abi = artifact["abi"]
    bytecode = artifact["bytecode"]["object"]

    contract_factory = w3.eth.contract(abi=abi, bytecode=bytecode)
    nonce = w3.eth.get_transaction_count(deployer.address, "pending")

    tx = contract_factory.constructor(admin_addr, relayer_addr).build_transaction({
        "from": deployer.address,
        "nonce": nonce,
        "chainId": chain_id,
    })

    print("Broadcasting deployment transaction...")
    signed = deployer.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    print(f"Transaction submitted: {tx_hash.hex()}")
    print("Waiting for confirmation...")

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    if receipt["status"] != 1:
        sys.exit(f"Deployment transaction failed! Receipt: {receipt}")

    deployed_address = receipt["contractAddress"]
    print("=" * 60)
    print("DEPLOYMENT SUCCESSFUL")
    print("=" * 60)
    print(f"Contract Address:  {deployed_address}")
    print(f"Transaction Hash:  {receipt['transactionHash'].hex()}")
    print(f"Block Number:      {receipt['blockNumber']}")
    print(f"Gas Used:          {receipt['gasUsed']:,}")
    print("=" * 60)
    print("\nNext step: update your backend configuration:")
    print(f"BLOCKCHAIN_CONTRACT_ADDRESS={deployed_address}")
    print(f"BLOCKCHAIN_CHAIN_ID={chain_id}")


if __name__ == "__main__":
    main()
