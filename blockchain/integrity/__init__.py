"""Integrity layer for the Electoral Information Platform.

Public API (stable, versioned):

    canonicalise(manifest) -> bytes
    report_hash(manifest) -> str            # 0x-prefixed lowercase hex
    build_batch(report_hashes) -> Batch
    get_proof(batch, index) -> MerkleProof
    verify_inclusion(report_hash, proof, expected_root) -> bool
    build_proof_package(...) / verify_proof_package(...)

This package proves integrity (a record matches an anchored fingerprint).
It does not prove that any report is factually true. OFFLINE_CONSISTENT is
internal consistency only; VERIFIED requires independent chain evidence.
"""

from .canonical import CANONICALISATION_VERSION, ManifestError, canonicalise
from .hashing import HASH_ALGORITHM, REPORT_DOMAIN, report_hash, report_hash_bytes
from .merkle import (
    MERKLE_ALGORITHM_VERSION,
    Batch,
    MerkleProof,
    MerkleError,
    build_batch,
    get_proof,
    leaf_hash,
    verify_inclusion,
)
from .proof import (
    Outcome,
    build_proof_package,
    verify_proof_package,
)

__all__ = [
    "CANONICALISATION_VERSION",
    "HASH_ALGORITHM",
    "MERKLE_ALGORITHM_VERSION",
    "REPORT_DOMAIN",
    "Batch",
    "ManifestError",
    "MerkleError",
    "MerkleProof",
    "Outcome",
    "build_batch",
    "build_proof_package",
    "canonicalise",
    "get_proof",
    "leaf_hash",
    "report_hash",
    "report_hash_bytes",
    "verify_inclusion",
    "verify_proof_package",
]
