"""Independent verification CLI for published election report manifests and proofs.

Usage:
    python -m integrity.verify manifest.json package.json --rpc "$BLOCKCHAIN_RPC_URL"
    python -m integrity.verify manifest.json package.json --offline

Exit codes:
    0: VERIFIED (independent on-chain confirmation)
    1: Invalid data (HASH_MISMATCH, INVALID_MANIFEST, INVALID_MERKLE_PROOF,
       INVALID_ANCHOR_METADATA, UNSUPPORTED_VERSION)
    2: On-chain state issue (ANCHOR_NOT_FOUND, ANCHOR_PENDING)
    3: Network / RPC error (CHAIN_UNAVAILABLE)
    4: Usage error / file read failure
    5: OFFLINE_CONSISTENT (internal consistency only; not verified)
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

from .chains import LOCAL_ANVIL_CHAIN_ID, is_approved_chain_id
from .identifiers import validate_address
from .opsconfig import ConfigError, validate_rpc_url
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
        d["independently_verified"] = self.outcome == Outcome.VERIFIED
        d["offline_consistent"] = self.outcome == Outcome.OFFLINE_CONSISTENT
        return d


def verify_manifest_and_package(
    manifest: dict[str, Any],
    package: dict[str, Any],
    *,
    rpc_url: Optional[str] = None,
    contract_address: Optional[str] = None,
    confirmations: int = 3,
    offline: bool = False,
    allow_local_chain: bool = False,
) -> VerificationResult:
    """Combine local cryptographic checks with trusted on-chain evidence."""
    from .canonical import ManifestError
    from .hashing import report_hash

    computed_hash: str | None = None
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

    base = {
        "report_id": report_id,
        "report_version": report_version,
        "computed_report_hash": computed_hash,
        "expected_report_hash": expected_hash,
        "merkle_root": merkle_root,
        "batch_id": batch_id,
        "chain_id": chain_id,
        "contract_address": contract,
        "transaction_hash": tx_hash,
    }

    def result(outcome: Outcome, details: str | None = None, *, offline_result: bool = False) -> VerificationResult:
        return VerificationResult(
            outcome=outcome, offline=offline_result, details=details, **base
        )

    if type(confirmations) is not int or confirmations < 1:
        return result(
            Outcome.INVALID_ANCHOR_METADATA,
            "Confirmation requirement must be a positive integer",
        )

    if chain_id is not None and not is_approved_chain_id(
        chain_id, allow_local=allow_local_chain
    ):
        return result(
            Outcome.INVALID_ANCHOR_METADATA,
            "Chain identity is not on the approved allowlist",
        )

    if contract is not None:
        try:
            validate_address(contract)
        except ValueError:
            return result(
                Outcome.INVALID_ANCHOR_METADATA, "Contract address is malformed"
            )

    anchor_lookup = None
    if rpc_url:
        if chain_id is None:
            return result(
                Outcome.INVALID_ANCHOR_METADATA,
                "Proof package does not declare a chain id",
            )
        if not contract:
            return result(
                Outcome.INVALID_ANCHOR_METADATA,
                "Proof package does not declare a contract address",
            )
        local_rpc = allow_local_chain and chain_id == LOCAL_ANVIL_CHAIN_ID
        try:
            validate_rpc_url(rpc_url, allow_local=local_rpc)
        except ConfigError:
            return result(
                Outcome.CHAIN_UNAVAILABLE, "RPC endpoint configuration is not allowed"
            )
        try:
            from web3 import Web3

            from .anchor import AnchorClient

            w3 = Web3(Web3.HTTPProvider(rpc_url))
            if not w3.is_connected():
                return result(
                    Outcome.CHAIN_UNAVAILABLE,
                    "Cannot connect to RPC endpoint (URL redacted)",
                )
            client = AnchorClient(
                w3,
                contract_address=contract,
                confirmations_required=confirmations,
            )
            anchor_lookup = client.lookup
        except ImportError:
            return result(
                Outcome.CHAIN_UNAVAILABLE,
                "web3 package is required for on-chain lookup (pip install '.[chain]')",
            )
        except Exception:
            return result(
                Outcome.CHAIN_UNAVAILABLE, "RPC setup failed (details redacted)"
            )

    try:
        outcome = verify_proof_package(
            manifest,
            package,
            anchor_lookup=anchor_lookup,
            offline=offline if not rpc_url else False,
            allow_local_chain=allow_local_chain,
            min_confirmations=confirmations,
        )
    except ValueError:
        return result(
            Outcome.INVALID_ANCHOR_METADATA, "Proof package validation failed"
        )

    details: str | None = None
    if outcome == Outcome.HASH_MISMATCH:
        details = "Computed report hash does not match the package report hash"
    elif outcome == Outcome.INVALID_MANIFEST:
        details = "Manifest failed RFC 8785 canonicalisation or schema constraints"
    elif outcome == Outcome.INVALID_MERKLE_PROOF:
        details = "Merkle proof, root, batch id or leaf parameters do not verify"
    elif outcome == Outcome.INVALID_ANCHOR_METADATA:
        details = "Transaction metadata is missing, malformed, or inconsistent with observed chain evidence"
    elif outcome == Outcome.ANCHOR_NOT_FOUND:
        details = "Batch ID was not found in the anchor contract"
    elif outcome == Outcome.ANCHOR_PENDING:
        details = "Anchor transaction has not reached the required confirmation depth"
    elif outcome == Outcome.UNSUPPORTED_VERSION:
        details = "Package schema, canonicalisation, or hashing version is unsupported"
    elif outcome == Outcome.OFFLINE_CONSISTENT:
        details = "Offline cryptographic consistency only; no independent on-chain verification"

    return result(outcome, details, offline_result=offline and not rpc_url)


def exit_code_for_outcome(outcome: Outcome) -> int:
    if outcome == Outcome.VERIFIED:
        return 0
    if outcome in (
        Outcome.HASH_MISMATCH,
        Outcome.INVALID_MANIFEST,
        Outcome.INVALID_MERKLE_PROOF,
        Outcome.INVALID_ANCHOR_METADATA,
        Outcome.UNSUPPORTED_VERSION,
    ):
        return 1
    if outcome in (Outcome.ANCHOR_NOT_FOUND, Outcome.ANCHOR_PENDING):
        return 2
    if outcome == Outcome.CHAIN_UNAVAILABLE:
        return 3
    if outcome == Outcome.OFFLINE_CONSISTENT:
        return 5
    return 4


def format_text_output(result: VerificationResult, verbose: bool = False, use_color: bool = False) -> str:
    lines: list[str] = []
    if result.outcome == Outcome.VERIFIED:
        header = "[VERIFIED]"
        if use_color:
            header = "[\033[92mVERIFIED\033[0m]"
        lines.append(f"{header} Independently confirmed on-chain (report integrity only).")
    elif result.outcome == Outcome.OFFLINE_CONSISTENT:
        header = "[OFFLINE CONSISTENT]"
        if use_color:
            header = "[\033[93mOFFLINE CONSISTENT\033[0m]"
        lines.append(
            f"{header} Offline cryptographic consistency only; NOT independently verified (verified=false)."
        )
        lines.append("  Notice: no chain lookup was performed; do not treat this as on-chain confirmation.")
    else:
        header = "[FAILED]"
        if use_color:
            header = "[\033[91mFAILED\033[0m]"
        lines.append(f"{header} Verification outcome: {result.outcome.value}")
        if result.details:
            lines.append(f"  Reason: {result.details}")

    lines.append(f"  Report ID:           {result.report_id} (v{result.report_version})")
    lines.append(f"  Computed Hash:       {result.computed_report_hash or 'N/A'}")
    lines.append(f"  Package Hash:        {result.expected_report_hash or 'N/A'}")
    lines.append(f"  Merkle Root:         {result.merkle_root or 'N/A'}")
    lines.append(f"  Batch ID:            {result.batch_id or 'N/A'}")

    if result.chain_id is not None or result.contract_address:
        chain_label = (
            "approved"
            if is_approved_chain_id(result.chain_id, allow_local=True)
            else "unapproved"
        )
        lines.append(
            f"  Chain ID / Contract: {result.chain_id} ({chain_label}) / {result.contract_address}"
        )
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
    parser.add_argument(
        "--rpc",
        "--rpc-url",
        dest="rpc_url",
        type=str,
        default=None,
        help="RPC HTTP URL (may appear in shell history; prefer an exported environment variable)",
    )
    parser.add_argument("--contract", dest="contract_address", type=str, default=None, help="Contract address override; must match the package")
    parser.add_argument("--confirmations", type=int, default=3, help="Required confirmation depth (default: 3)")
    parser.add_argument("--offline", action="store_true", help="Check only internal consistency; never reports VERIFIED")
    parser.add_argument(
        "--allow-local-chain",
        action="store_true",
        help="Allow chain 31337 for isolated local tests only",
    )
    parser.add_argument("--json", action="store_true", help="Output verification result in JSON format")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args(argv)

    if args.confirmations < 1:
        sys.stderr.write("Error: --confirmations must be a positive integer.\n")
        return 4
    if not args.rpc_url and not args.offline:
        sys.stderr.write(
            "Error: --rpc URL is required for independent verification.\n"
            "To perform an offline consistency check without chain verification, specify --offline.\n"
        )
        return 4

    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.stderr.write(f"Error: manifest file not found: {args.manifest}\n")
        return 4
    except Exception:
        sys.stderr.write(f"Error: invalid manifest JSON ({args.manifest}, details redacted)\n")
        return 4

    try:
        package = json.loads(args.package.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.stderr.write(f"Error: proof package file not found: {args.package}\n")
        return 4
    except Exception:
        sys.stderr.write(f"Error: invalid proof package JSON ({args.package}, details redacted)\n")
        return 4

    result = verify_manifest_and_package(
        manifest,
        package,
        rpc_url=args.rpc_url,
        contract_address=args.contract_address,
        confirmations=args.confirmations,
        offline=args.offline,
        allow_local_chain=args.allow_local_chain,
    )

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(format_text_output(result, verbose=args.verbose, use_color=sys.stdout.isatty()))

    return exit_code_for_outcome(result.outcome)


if __name__ == "__main__":
    sys.exit(main())
