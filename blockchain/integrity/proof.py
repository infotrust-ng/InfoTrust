"""Proof package build and independent verification.

VERIFIED requires trusted on-chain receipt and block evidence.
OFFLINE_CONSISTENT only means a package is internally consistent offline.
Neither outcome claims that a report's factual claims are true.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Optional

from .canonical import CANONICALISATION_VERSION, ManifestError, validate_timestamp
from .chains import is_approved_chain_id
from .hashing import HASH_ALGORITHM, report_hash
from .identifiers import (
    IdentifierError,
    normalize_hash32,
    normalize_transaction_hash,
    valid_block_number,
    valid_confirmations,
    validate_address,
)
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

_CONFIRMATION_STATUSES = frozenset(
    {"SUBMITTED", "CONFIRMED", "PENDING", "FAILED", "REORGED", "RETRY_PENDING"}
)
_METADATA_FIELDS = (
    "chain_id",
    "contract_address",
    "transaction_hash",
    "block_number",
    "block_hash",
    "confirmations",
    "confirmation_status",
    "confirmed_at",
)


class Outcome(str, Enum):
    VERIFIED = "VERIFIED"
    OFFLINE_CONSISTENT = "OFFLINE_CONSISTENT"
    INVALID_MANIFEST = "INVALID_MANIFEST"
    HASH_MISMATCH = "HASH_MISMATCH"
    INVALID_MERKLE_PROOF = "INVALID_MERKLE_PROOF"
    INVALID_ANCHOR_METADATA = "INVALID_ANCHOR_METADATA"
    ANCHOR_NOT_FOUND = "ANCHOR_NOT_FOUND"
    ANCHOR_PENDING = "ANCHOR_PENDING"
    CHAIN_UNAVAILABLE = "CHAIN_UNAVAILABLE"
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"


class MetadataError(ValueError):
    pass


AnchorLookup = Callable[[int, str, str], Optional[dict[str, Any]]]


def _valid_leaf_parameters(leaf_index: object, leaf_count: object) -> bool:
    return (
        not isinstance(leaf_index, bool)
        and isinstance(leaf_index, int)
        and not isinstance(leaf_count, bool)
        and isinstance(leaf_count, int)
        and leaf_count > 0
        and 0 <= leaf_index < leaf_count
    )


def _validate_metadata(package: dict[str, Any], *, allow_local_chain: bool) -> dict[str, Any]:
    if not isinstance(package, dict):
        raise MetadataError("proof package must be an object")
    normalised: dict[str, Any] = {}
    if "chain_id" in package:
        chain_id = package["chain_id"]
        if not is_approved_chain_id(chain_id, allow_local=allow_local_chain):
            raise MetadataError("chain id is not approved")
        normalised["chain_id"] = chain_id
    if "contract_address" in package:
        try:
            normalised["contract_address"] = validate_address(package["contract_address"])
        except IdentifierError:
            raise MetadataError("contract address is malformed") from None
    if "transaction_hash" in package:
        try:
            normalised["transaction_hash"] = normalize_transaction_hash(
                package["transaction_hash"]
            )
        except IdentifierError:
            raise MetadataError("transaction hash is malformed") from None
    if "block_number" in package:
        if not valid_block_number(package["block_number"]):
            raise MetadataError("block number is out of range")
        normalised["block_number"] = package["block_number"]
    if "block_hash" in package:
        try:
            normalised["block_hash"] = normalize_hash32(package["block_hash"])
        except IdentifierError:
            raise MetadataError("block hash is malformed") from None
    if "confirmations" in package:
        if not valid_confirmations(package["confirmations"]):
            raise MetadataError("confirmations are out of range")
        normalised["confirmations"] = package["confirmations"]
    if "confirmation_status" in package:
        status = package["confirmation_status"]
        if not isinstance(status, str) or status.upper() not in _CONFIRMATION_STATUSES:
            raise MetadataError("confirmation status is unsupported")
        normalised["confirmation_status"] = status.upper()
        if status.upper() == "CONFIRMED" and "transaction_hash" not in normalised:
            raise MetadataError("a confirmed claim requires a transaction hash")
    if "confirmed_at" in package:
        try:
            normalised["confirmed_at"] = validate_timestamp(package["confirmed_at"])
        except ManifestError:
            raise MetadataError("confirmed_at is malformed") from None
    if ("block_number" in normalised) != ("block_hash" in normalised):
        raise MetadataError("block number and block hash must be supplied together")
    return normalised


def build_proof_package(
    *,
    manifest: dict[str, Any],
    batch: Batch,
    leaf_index: int,
    chain_id: int | None = None,
    contract_address: str | None = None,
    transaction_hash: str | None = None,
    block_number: int | None = None,
    block_hash: str | None = None,
    confirmation_status: str | None = None,
    confirmed_at: str | None = None,
    confirmations: int | None = None,
) -> dict[str, Any]:
    if not _valid_leaf_parameters(leaf_index, batch.leaf_count):
        raise MerkleError("leaf index out of range")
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
    }
    optional = {
        "chain_id": chain_id,
        "contract_address": contract_address,
        "transaction_hash": transaction_hash,
        "block_number": block_number,
        "block_hash": block_hash,
        "confirmation_status": confirmation_status,
        "confirmed_at": confirmed_at,
        "confirmations": confirmations,
    }
    supplied = {key: value for key, value in optional.items() if value is not None}
    if supplied:
        supplied.update(_validate_metadata(supplied, allow_local_chain=True))
        pkg.update(supplied)
    return pkg


def _verify_versions(manifest: dict[str, Any], package: dict[str, Any]) -> Outcome | None:
    if (
        type(package.get("proof_schema_version")) is not int
        or package.get("proof_schema_version") != PROOF_SCHEMA_VERSION
        or package.get("canonicalisation_version") != CANONICALISATION_VERSION
        or package.get("hash_algorithm") != HASH_ALGORITHM
        or package.get("merkle_algorithm_version") != MERKLE_ALGORITHM_VERSION
        or package.get("manifest_schema_version") != manifest.get("schema_version")
    ):
        return Outcome.UNSUPPORTED_VERSION
    return None


def _verify_merkle(manifest: dict[str, Any], package: dict[str, Any]) -> tuple[Outcome | None, str | None, int | None]:
    try:
        rh = report_hash(manifest)
    except (ManifestError, ValueError, TypeError):
        return Outcome.INVALID_MANIFEST, None, None
    if rh != package.get("report_hash"):
        return Outcome.HASH_MISMATCH, None, None
    if (
        manifest.get("report_id") != package.get("report_id")
        or manifest.get("report_version") != package.get("report_version")
    ):
        return Outcome.HASH_MISMATCH, None, None
    try:
        if not _valid_leaf_parameters(package.get("leaf_index"), package.get("leaf_count")):
            return Outcome.INVALID_MERKLE_PROOF, None, None
        proof = MerkleProof.from_dict(package["proof"])
        root = normalize_hash32(package["merkle_root"])
        batch_id = normalize_hash32(package["batch_id"])
        leaf_hash_value = normalize_hash32(package["leaf_hash"])
        if (
            proof.leaf_index != package["leaf_index"]
            or proof.leaf_count != package["leaf_count"]
            or leaf_hash_value != leaf_hash(rh)
            or derive_batch_id(root, package["leaf_count"]) != batch_id
        ):
            return Outcome.INVALID_MERKLE_PROOF, None, None
        if not verify_inclusion(rh, proof, root):
            return Outcome.INVALID_MERKLE_PROOF, None, None
    except (KeyError, MerkleError, ValueError, TypeError):
        return Outcome.INVALID_MERKLE_PROOF, None, None
    return None, root, package["leaf_count"]


def _verify_anchor_evidence(
    normalised: dict[str, Any],
    anchor: dict[str, Any],
    *,
    root: str,
    leaf_count: int,
    min_confirmations: int,
) -> Outcome | None:
    if not isinstance(anchor, dict):
        raise MetadataError("anchor lookup returned an invalid object")
    try:
        trusted_root = normalize_hash32(anchor["merkle_root"])
        trusted_tx = normalize_transaction_hash(anchor["transaction_hash"])
        trusted_block_hash = normalize_hash32(anchor["block_hash"])
        trusted_contract = validate_address(anchor["contract_address"])
    except (KeyError, IdentifierError):
        raise MetadataError("anchor lookup returned malformed evidence") from None
    if trusted_root != root:
        return Outcome.INVALID_MERKLE_PROOF
    if type(anchor.get("leaf_count")) is not int or anchor["leaf_count"] != leaf_count:
        return Outcome.INVALID_MERKLE_PROOF
    if anchor.get("chain_id") != normalised.get("chain_id"):
        raise MetadataError("anchor chain does not match the package")
    if trusted_contract != normalised.get("contract_address"):
        raise MetadataError("anchor contract does not match the package")
    if anchor.get("reorged") is True or anchor.get("receipt_status") != 1:
        raise MetadataError("anchor receipt is not canonical and successful")
    if not valid_confirmations(anchor.get("confirmations")):
        raise MetadataError("anchor confirmations are invalid")
    confirmations = anchor["confirmations"]
    if not anchor.get("confirmed") or confirmations < min_confirmations:
        return Outcome.ANCHOR_PENDING
    if "transaction_hash" in normalised and normalised["transaction_hash"] != trusted_tx:
        raise MetadataError("transaction hash does not match the observed receipt")
    if "block_number" in normalised:
        if not valid_block_number(anchor.get("block_number")) or anchor["block_number"] != normalised["block_number"]:
            raise MetadataError("block number does not match the observed receipt")
        if trusted_block_hash != normalised["block_hash"]:
            raise MetadataError("block hash does not match the observed block")
    if "confirmations" in normalised and (
        normalised["confirmations"] > confirmations
        or normalised["confirmations"] < min_confirmations
    ):
        raise MetadataError("confirmation claim does not match observed depth")
    if normalised.get("confirmation_status", "CONFIRMED") != "CONFIRMED":
        return Outcome.ANCHOR_PENDING
    return None


def verify_proof_package(
    manifest: dict[str, Any],
    package: dict[str, Any],
    anchor_lookup: AnchorLookup | None = None,
    *,
    offline: bool = False,
    allow_local_chain: bool = False,
    min_confirmations: int = 1,
) -> Outcome:
    """Verify a package using local cryptography and, when available, chain evidence."""
    if not isinstance(manifest, dict):
        return Outcome.INVALID_MANIFEST
    if not isinstance(package, dict):
        return Outcome.INVALID_MERKLE_PROOF
    version_outcome = _verify_versions(manifest, package)
    if version_outcome is not None:
        return version_outcome
    merkle_outcome, root, leaf_count = _verify_merkle(manifest, package)
    if merkle_outcome is not None:
        return merkle_outcome

    try:
        normalised = _validate_metadata(package, allow_local_chain=allow_local_chain)
    except MetadataError:
        return Outcome.INVALID_ANCHOR_METADATA

    if anchor_lookup is None:
        if not offline:
            raise ValueError("anchor_lookup is required unless offline=True")
        if any(field in package for field in _METADATA_FIELDS):
            return Outcome.INVALID_ANCHOR_METADATA
        return Outcome.OFFLINE_CONSISTENT

    if "chain_id" not in normalised or "contract_address" not in normalised:
        return Outcome.INVALID_ANCHOR_METADATA
    if type(min_confirmations) is not int or min_confirmations < 1:
        raise ValueError("min_confirmations must be a positive integer")

    try:
        anchor = anchor_lookup(
            normalised["chain_id"], normalised["contract_address"], package["batch_id"]
        )
    except (ConnectionError, TimeoutError, OSError):
        return Outcome.CHAIN_UNAVAILABLE
    except (ValueError, KeyError, TypeError):
        return Outcome.INVALID_ANCHOR_METADATA
    if anchor is None:
        return Outcome.ANCHOR_NOT_FOUND

    try:
        evidence_outcome = _verify_anchor_evidence(
            normalised,
            anchor,
            root=root,
            leaf_count=leaf_count,
            min_confirmations=min_confirmations,
        )
    except MetadataError:
        return Outcome.INVALID_ANCHOR_METADATA
    return evidence_outcome or Outcome.VERIFIED
