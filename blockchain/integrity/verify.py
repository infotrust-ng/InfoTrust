"""Independent verification CLI for published election report manifests and proofs.

Usage:
    python -m integrity.verify manifest.json package.json [--rpc URL] [--offline]

Exit codes:
    0: VERIFIED
    1: Cryptographic mismatch / invalid data (HASH_MISMATCH, INVALID_MANIFEST, INVALID_MERKLE_PROOF, UNSUPPORTED_VERSION)
    2: On-chain state issue (ANCHOR_NOT_FOUND, ANCHOR_PENDING)
    3: Network / RPC error (CHAIN_UNAVAILABLE)
    4: Usage error / file read failure
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

from .canonical import ManifestError
from .hashing import report_hash
from .proof import Outcome, verify_proof_package


@dataclass(frozen=True)
class VerificationResult:
    outcome: Outcome
    report_id: Optional[str] = None
    report_version: Optional[int] = None
    computed_report_hash: Optional[str] = None
    expected_report_hash: Optional[str] = None
    merkle_root: Optional[str] = None
    batch_id: Optional[str] = None
    chain_id: Optional[int] = None
    contract_address: Optional[str] = None
    transaction_hash: Optional[str] = None
    offline: bool = False
    details: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        d["verified"] = self.outcome == Outcome.VERIFIED
        return d


def verify_manifest_and_package(
    manifest: dict[str, Any],
    package: dict[str, Any],
    *,
    rpc_url: Optional[str] = None,
    contract_address: Optional[str] = None,
    confirmations: int = 3,
    offline: bool = False,
) -> VerificationResult:
    """Core verification function combining cryptographic proofs and on-chain lookup."""
    computed_hash = None
    try:
        computed_hash = report_hash(manifest)
    except (ManifestError, ValueError, TypeError):
        pass

    report_id = manifest.get("report_id") or package.get("report_id")
    report_version = manifest.get("report_version") or package.get("report_version")
    expected_hash = package.get("report_hash")
    merkle_root = package.get("merkle_root")
    batch_id = package.get("batch_id")
    chain_id = package.get("chain_id")
    contract = contract_address or package.get("contract_address")
    tx_hash = package.get("transaction_hash")

    anchor_lookup = None
    if rpc_url:
        try:
            from web3 import Web3
            from .anchor import AnchorClient

            w3 = Web3(Web3.HTTPProvider(rpc_url))
            if not w3.is_connected():
                return VerificationResult(
                    outcome=Outcome.CHAIN_UNAVAILABLE,
                    report_id=report_id,
                    report_version=report_version,
                    computed_report_hash=computed_hash,
                    expected_report_hash=expected_hash,
                    merkle_root=merkle_root,
                    batch_id=batch_id,
                    chain_id=chain_id,
                    contract_address=contract,
                    transaction_hash=tx_hash,
                    offline=False,
                    details=f"Cannot connect to RPC at {rpc_url}",
                )

            if not contract:
                return VerificationResult(
                    outcome=Outcome.INVALID_MERKLE_PROOF,
                    report_id=report_id,
                    report_version=report_version,
                    computed_report_hash=computed_hash,
                    expected_report_hash=expected_hash,
                    merkle_root=merkle_root,
                    batch_id=batch_id,
                    chain_id=chain_id,
                    contract_address=contract,
                    transaction_hash=tx_hash,
                    offline=False,
                    details="Contract address is missing from proof package and --contract flag",
                )

            client = AnchorClient(
                w3,
                contract_address=contract,
                confirmations_required=confirmations,
                from_block=package.get("block_number"),
            )
            anchor_lookup = client.lookup
        except ImportError:
            return VerificationResult(
                outcome=Outcome.CHAIN_UNAVAILABLE,
                report_id=report_id,
                report_version=report_version,
                computed_report_hash=computed_hash,
                expected_report_hash=expected_hash,
                merkle_root=merkle_root,
                batch_id=batch_id,
                chain_id=chain_id,
                contract_address=contract,
                transaction_hash=tx_hash,
                offline=False,
                details="web3 package is required for on-chain lookup (pip install '.[chain]')",
            )
        except Exception as e:
            return VerificationResult(
                outcome=Outcome.CHAIN_UNAVAILABLE,
                report_id=report_id,
                report_version=report_version,
                computed_report_hash=computed_hash,
                expected_report_hash=expected_hash,
                merkle_root=merkle_root,
                batch_id=batch_id,
                chain_id=chain_id,
                contract_address=contract,
                transaction_hash=tx_hash,
                offline=False,
                details=f"RPC lookup failed: {e}",
            )

    outcome = verify_proof_package(
        manifest,
        package,
        anchor_lookup=anchor_lookup,
        offline=offline if not rpc_url else False,
    )

    details = None
    if outcome == Outcome.HASH_MISMATCH:
        details = (
            f"Computed report hash ({computed_hash}) does not match package report hash ({expected_hash})"
        )
    elif outcome == Outcome.INVALID_MANIFEST:
        details = "Manifest failed RFC 8785 canonicalisation or schema constraints"
    elif outcome == Outcome.INVALID_MERKLE_PROOF:
        details = "Merkle inclusion proof does not verify against expected root or leaf parameters"
    elif outcome == Outcome.ANCHOR_NOT_FOUND:
        details = f"Batch ID {batch_id} not found in anchor contract at {contract}"
    elif outcome == Outcome.ANCHOR_PENDING:
        details = "Anchor transaction is still pending sufficient block confirmations"
    elif outcome == Outcome.UNSUPPORTED_VERSION:
        details = "Package schema, canonicalisation, or hashing version is unsupported"

    return VerificationResult(
        outcome=outcome,
        report_id=report_id,
        report_version=report_version,
        computed_report_hash=computed_hash,
        expected_report_hash=expected_hash,
        merkle_root=merkle_root,
        batch_id=batch_id,
        chain_id=chain_id,
        contract_address=contract,
        transaction_hash=tx_hash,
        offline=offline and not rpc_url,
        details=details,
    )


def exit_code_for_outcome(outcome: Outcome) -> int:
    if outcome == Outcome.VERIFIED:
        return 0
    if outcome in (
        Outcome.HASH_MISMATCH,
        Outcome.INVALID_MANIFEST,
        Outcome.INVALID_MERKLE_PROOF,
        Outcome.UNSUPPORTED_VERSION,
    ):
        return 1
    if outcome in (Outcome.ANCHOR_NOT_FOUND, Outcome.ANCHOR_PENDING):
        return 2
    if outcome == Outcome.CHAIN_UNAVAILABLE:
        return 3
    return 4


def format_text_output(result: VerificationResult, verbose: bool = False, use_color: bool = False) -> str:
    lines = []
    if result.outcome == Outcome.VERIFIED:
        mode_str = "Offline cryptographic consistency" if result.offline else "Confirmed On-Chain"
        header = "[VERIFIED]"
        if use_color:
            header = f"[\033[92mVERIFIED\033[0m]"
        lines.append(f"{header} Report integrity successfully verified ({mode_str}).")
        if result.offline:
            notice = "  Notice: Verified offline without live RPC. This proves cryptographic consistency but does NOT prove independent on-chain anchoring."
            if use_color:
                notice = f"  \033[93m{notice}\033[0m"
            lines.append(notice)
    else:
        header = "[FAILED]"
        if use_color:
            header = f"[\033[91mFAILED\033[0m]"
        lines.append(f"{header} Verification outcome: {result.outcome.value}")
        if result.details:
            lines.append(f"  Reason: {result.details}")

    lines.append(f"  Report ID:           {result.report_id} (v{result.report_version})")
    lines.append(f"  Computed Hash:       {result.computed_report_hash or 'N/A'}")
    lines.append(f"  Package Hash:        {result.expected_report_hash or 'N/A'}")
    lines.append(f"  Merkle Root:         {result.merkle_root or 'N/A'}")
    lines.append(f"  Batch ID:            {result.batch_id or 'N/A'}")

    if result.chain_id is not None or result.contract_address:
        lines.append(f"  Chain ID / Contract: {result.chain_id} / {result.contract_address}")
    if result.transaction_hash:
        lines.append(f"  Transaction Hash:    {result.transaction_hash}")

    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m integrity.verify",
        description="Verify an election report manifest against an anchored Merkle proof package.",
    )
    parser.add_argument("manifest", type=Path, help="Path to the report manifest JSON file")
    parser.add_argument("package", type=Path, help="Path to the proof package JSON file")
    parser.add_argument("--rpc", "--rpc-url", dest="rpc_url", type=str, default=None, help="Ethereum / EVM RPC HTTP URL")
    parser.add_argument("--contract", dest="contract_address", type=str, default=None, help="Override contract address")
    parser.add_argument("--confirmations", type=int, default=3, help="Required confirmation depth (default: 3)")
    parser.add_argument("--offline", action="store_true", help="Perform offline cryptographic verification only (no RPC)")
    parser.add_argument("--json", action="store_true", help="Output verification result in JSON format")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args(argv)

    if not args.rpc_url and not args.offline:
        sys.stderr.write(
            "Error: --rpc URL is required for independent verification.\n"
            "To perform an offline cryptographic check without chain verification, specify --offline.\n"
        )
        return 4

    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.stderr.write(f"Error: manifest file not found: {args.manifest}\n")
        return 4
    except Exception as e:
        sys.stderr.write(f"Error: invalid manifest JSON ({args.manifest}): {e}\n")
        return 4

    try:
        package = json.loads(args.package.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.stderr.write(f"Error: proof package file not found: {args.package}\n")
        return 4
    except Exception as e:
        sys.stderr.write(f"Error: invalid proof package JSON ({args.package}): {e}\n")
        return 4

    result = verify_manifest_and_package(
        manifest,
        package,
        rpc_url=args.rpc_url,
        contract_address=args.contract_address,
        confirmations=args.confirmations,
        offline=args.offline,
    )

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(format_text_output(result, verbose=args.verbose, use_color=sys.stdout.isatty()))

    return exit_code_for_outcome(result.outcome)


if __name__ == "__main__":
    sys.exit(main())
