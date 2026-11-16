"""Proof package build and independent verification.

VERIFIED means the manifest matches a confirmed on-chain Merkle root.
It does NOT mean the report's claims are true.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Optional

from .canonical import CANONICALISATION_VERSION, ManifestError
from .hashing import HASH_ALGORITHM, report_hash
from .merkle import (
    MERKLE_ALGORITHM_VERSION,
    Batch,
    MerkleError,
    MerkleProof,
    derive_batch_id,
    get_proof,
    verify_inclusion,
    leaf_hash,
)

PROOF_SCHEMA_VERSION = 1


class Outcome(str, Enum):
    VERIFIED = "VERIFIED"
    INVALID_MANIFEST = "INVALID_MANIFEST"
    HASH_MISMATCH = "HASH_MISMATCH"
    INVALID_MERKLE_PROOF = "INVALID_MERKLE_PROOF"
    ANCHOR_NOT_FOUND = "ANCHOR_NOT_FOUND"
    ANCHOR_PENDING = "ANCHOR_PENDING"
    CHAIN_UNAVAILABLE = "CHAIN_UNAVAILABLE"
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"


# anchor_lookup(chain_id, contract_address, batch_id_hex) ->
#   None if the batch is not on chain, else
#   {"merkle_root": "0x..", "leaf_count": int, "confirmed": bool}
# It may raise ConnectionError / TimeoutError when the RPC is unreachable.
AnchorLookup = Callable[[int, str, str], Optional[dict[str, Any]]]


def build_proof_package(
    *,
    manifest: dict[str, Any],
    batch: Batch,
    leaf_index: int,
    chain_id: int,
    contract_address: str,
    transaction_hash: str,
    block_number: int | None = None,
    block_hash: str | None = None,
    confirmation_status: str = "CONFIRMED",
    confirmed_at: str | None = None,
) -> dict[str, Any]:
    rh = report_hash(manifest)
    if batch.report_hashes[leaf_index] != rh:
        raise MerkleError("manifest does not match the batch leaf at this index")
    proof = get_proof(batch, leaf_index)
    pkg: dict[str, Any] = {
        "proof_schema_version": PROOF_SCHEMA_VERSION,
        "report_id": manifest["report_id"],
        "report_version": manifest["report_version"],
        "manifest_schema_version": manifest["schema_version"],
        "canonicalisation_version": CANONICALISATION_VERSION,
        "hash_algorithm": HASH_ALGORITHM,
        "merkle_algorithm_version": MERKLE_ALGORITHM_VERSION,
        "report_hash": rh,
        "leaf_hash": leaf_hash(rh),
        "merkle_root": batch.merkle_root,
        "batch_id": batch.batch_id,
        "leaf_index": leaf_index,
        "leaf_count": batch.leaf_count,
        "proof": proof.to_dict(),
        "chain_id": chain_id,
        "contract_address": contract_address,
        "transaction_hash": transaction_hash,
        "confirmation_status": confirmation_status,
    }
    if block_number is not None:
        pkg["block_number"] = block_number
    if block_hash is not None:
        pkg["block_hash"] = block_hash
    if confirmed_at is not None:
        pkg["confirmed_at"] = confirmed_at
    return pkg


def verify_proof_package(
    manifest: dict[str, Any],
    package: dict[str, Any],
    anchor_lookup: AnchorLookup | None = None,
    *,
    offline: bool = False,
) -> Outcome:
    """Verify a manifest against a proof package.

    Pass `anchor_lookup` for independent verification against the chain.
    Without it, `offline=True` is required, and VERIFIED then only means the
    package is internally consistent and claims CONFIRMED. Do not present an
    offline result as independent verification.
    """
    # 1. Versions
    if (
        package.get("proof_schema_version") != PROOF_SCHEMA_VERSION
        or package.get("canonicalisation_version") != CANONICALISATION_VERSION
        or package.get("hash_algorithm") != HASH_ALGORITHM
        or package.get("merkle_algorithm_version") != MERKLE_ALGORITHM_VERSION
    ):
        return Outcome.UNSUPPORTED_VERSION

    # 2. Manifest -> hash
    try:
        rh = report_hash(manifest)
    except (ManifestError, ValueError, TypeError):
        return Outcome.INVALID_MANIFEST
    if rh != package.get("report_hash"):
        return Outcome.HASH_MISMATCH
    if (
        manifest.get("report_id") != package.get("report_id")
        or manifest.get("report_version") != package.get("report_version")
    ):
        return Outcome.HASH_MISMATCH

    # 3. Merkle path
    try:
        proof = MerkleProof.from_dict(package["proof"])
        root = package["merkle_root"]
        if (
            proof.leaf_index != package["leaf_index"]
            or proof.leaf_count != package["leaf_count"]
            or package["leaf_hash"] != leaf_hash(rh)
            or derive_batch_id(root, package["leaf_count"]) != package["batch_id"]
        ):
            return Outcome.INVALID_MERKLE_PROOF
        if not verify_inclusion(rh, proof, root):
            return Outcome.INVALID_MERKLE_PROOF
    except (KeyError, MerkleError, ValueError, TypeError):
        return Outcome.INVALID_MERKLE_PROOF

    # 4. Chain
    if anchor_lookup is None:
        if not offline:
            raise ValueError("anchor_lookup is required unless offline=True")
        return (
            Outcome.VERIFIED
            if package.get("confirmation_status") == "CONFIRMED"
            else Outcome.ANCHOR_PENDING
        )

    try:
        anchor = anchor_lookup(
            package["chain_id"], package["contract_address"], package["batch_id"]
        )
    except (ConnectionError, TimeoutError, OSError):
        return Outcome.CHAIN_UNAVAILABLE
    if anchor is None:
        return Outcome.ANCHOR_NOT_FOUND
    if anchor["merkle_root"] != root or anchor["leaf_count"] != package["leaf_count"]:
        return Outcome.INVALID_MERKLE_PROOF
    if not anchor.get("confirmed", False):
        return Outcome.ANCHOR_PENDING
    return Outcome.VERIFIED
