"""Merkle batching (algorithm version "merkle-sha256-v1").

    leaf_hash   = SHA256(0x00 || report_hash)
    parent_hash = SHA256(0x01 || left || right)

Rules:
  * Leaves keep the order they were supplied in (deterministic order is the
    caller's job; the backend should order by (report_id, report_version)).
  * Odd node at any level is paired with a copy of itself.
  * Siblings are NOT sorted. Each proof step carries an explicit direction.
  * A single-leaf tree has root == leaf_hash.
  * Duplicate report hashes in one batch are rejected. Together with the
    on-chain leafCount and the batch id this blocks the classic
    "duplicate last leaf" ambiguity of odd-node duplication.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .hashing import from_hex, to_hex

MERKLE_ALGORITHM_VERSION = "merkle-sha256-v1"
BATCH_DOMAIN = b"ELECTION_BATCH:v1"


class MerkleError(ValueError):
    pass


def _sha(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def leaf_hash_bytes(report_hash: bytes) -> bytes:
    if len(report_hash) != 32:
        raise MerkleError("report hash must be 32 bytes")
    return _sha(b"\x00" + report_hash)


def leaf_hash(report_hash_hex: str) -> str:
    return to_hex(leaf_hash_bytes(from_hex(report_hash_hex)))


def parent_hash_bytes(left: bytes, right: bytes) -> bytes:
    return _sha(b"\x01" + left + right)


@dataclass(frozen=True)
class ProofStep:
    sibling: str  # 0x hex
    direction: str  # "left" or "right": where the SIBLING sits


@dataclass(frozen=True)
class MerkleProof:
    leaf_index: int
    leaf_count: int
    steps: tuple[ProofStep, ...]
    merkle_algorithm_version: str = MERKLE_ALGORITHM_VERSION

    def to_dict(self) -> dict:
        return {
            "leaf_index": self.leaf_index,
            "leaf_count": self.leaf_count,
            "merkle_algorithm_version": self.merkle_algorithm_version,
            "siblings": [s.sibling for s in self.steps],
            "directions": [s.direction for s in self.steps],
        }

    @staticmethod
    def from_dict(d: dict) -> "MerkleProof":
        if not isinstance(d, dict):
            raise MerkleError("proof must be an object")
        leaf_index, leaf_count = d.get("leaf_index"), d.get("leaf_count")
        expected = expected_directions(leaf_index, leaf_count)
        sibs, dirs = d.get("siblings"), d.get("directions")
        if not isinstance(sibs, list) or not isinstance(dirs, list):
            raise MerkleError("siblings and directions must be arrays")
        if len(sibs) != len(expected) or len(dirs) != len(expected):
            raise MerkleError("proof depth does not match leaf count")
        for sibling in sibs:
            from_hex(sibling)
        if tuple(dirs) != expected:
            raise MerkleError("proof directions do not match leaf index")
        version = d.get("merkle_algorithm_version", MERKLE_ALGORITHM_VERSION)
        if version != MERKLE_ALGORITHM_VERSION:
            raise MerkleError("unsupported merkle algorithm version")
        return MerkleProof(
            leaf_index=leaf_index,
            leaf_count=leaf_count,
            steps=tuple(ProofStep(s, di) for s, di in zip(sibs, dirs)),
            merkle_algorithm_version=version,
        )


def expected_directions(leaf_index: object, leaf_count: object) -> tuple[str, ...]:
    if (
        isinstance(leaf_index, bool)
        or not isinstance(leaf_index, int)
        or isinstance(leaf_count, bool)
        or not isinstance(leaf_count, int)
        or leaf_count < 1
        or not 0 <= leaf_index < leaf_count
    ):
        raise MerkleError("leaf index and leaf count are out of range")
    directions: list[str] = []
    index, count = leaf_index, leaf_count
    while count > 1:
        directions.append("right" if index % 2 == 0 else "left")
        index //= 2
        count = (count + 1) // 2
    return tuple(directions)


@dataclass(frozen=True)
class Batch:
    report_hashes: tuple[str, ...]
    leaf_hashes: tuple[str, ...]
    merkle_root: str
    leaf_count: int
    batch_id: str
    levels: tuple[tuple[bytes, ...], ...] = field(repr=False, default=())
    merkle_algorithm_version: str = MERKLE_ALGORITHM_VERSION


def derive_batch_id(merkle_root_hex: str, leaf_count: int) -> str:
    """Deterministic, idempotent batch id: SHA256(domain || 0x00 || root || count)."""
    root = from_hex(merkle_root_hex)
    return to_hex(_sha(BATCH_DOMAIN + b"\x00" + root + leaf_count.to_bytes(8, "big")))


def build_batch(report_hashes: list[str]) -> Batch:
    if not report_hashes:
        raise MerkleError("empty batches are not allowed")
    if len(set(report_hashes)) != len(report_hashes):
        raise MerkleError("duplicate report hashes in a batch")

    leaves = [leaf_hash_bytes(from_hex(h)) for h in report_hashes]
    levels: list[tuple[bytes, ...]] = [tuple(leaves)]
    level = leaves
    while len(level) > 1:
        nxt: list[bytes] = []
        for i in range(0, len(level), 2):
            left = level[i]
            right = level[i + 1] if i + 1 < len(level) else level[i]
            nxt.append(parent_hash_bytes(left, right))
        levels.append(tuple(nxt))
        level = nxt

    root_hex = to_hex(level[0])
    return Batch(
        report_hashes=tuple(report_hashes),
        leaf_hashes=tuple(to_hex(x) for x in leaves),
        merkle_root=root_hex,
        leaf_count=len(leaves),
        batch_id=derive_batch_id(root_hex, len(leaves)),
        levels=tuple(levels),
    )


def get_proof(batch: Batch, index: int) -> MerkleProof:
    if not 0 <= index < batch.leaf_count:
        raise MerkleError("leaf index out of range")
    steps: list[ProofStep] = []
    idx = index
    for level in batch.levels[:-1]:
        if idx % 2 == 0:
            sib_i = idx + 1 if idx + 1 < len(level) else idx
            steps.append(ProofStep(to_hex(level[sib_i]), "right"))
        else:
            steps.append(ProofStep(to_hex(level[idx - 1]), "left"))
        idx //= 2
    return MerkleProof(leaf_index=index, leaf_count=batch.leaf_count, steps=tuple(steps))


def compute_root_from_proof(report_hash_hex: str, proof: MerkleProof) -> str:
    if proof.merkle_algorithm_version != MERKLE_ALGORITHM_VERSION:
        raise MerkleError("unsupported merkle algorithm version")
    node = leaf_hash_bytes(from_hex(report_hash_hex))
    for step in proof.steps:
        sib = from_hex(step.sibling)
        if step.direction == "left":
            node = parent_hash_bytes(sib, node)
        elif step.direction == "right":
            node = parent_hash_bytes(node, sib)
        else:
            raise MerkleError("direction must be 'left' or 'right'")
    return to_hex(node)


def verify_inclusion(report_hash_hex: str, proof: MerkleProof, expected_root_hex: str) -> bool:
    try:
        return compute_root_from_proof(report_hash_hex, proof) == expected_root_hex
    except (MerkleError, ValueError):
        return False
