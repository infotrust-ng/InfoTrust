"""Narrow, provider-neutral adapter for immutable report hash anchoring.

Only public identifiers, a version number and the canonical SHA-256 digest are
allowed across this boundary. Report content, submissions and user identifiers
are deliberately absent from the contract.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import asdict, dataclass
from typing import Protocol


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_ANCHOR_FIELDS = frozenset({"report_id", "report_version_id", "version", "canonical_hash"})


@dataclass(frozen=True)
class AnchorRequest:
    report_id: uuid.UUID
    report_version_id: uuid.UUID
    version: int
    canonical_hash: str

    def payload(self) -> dict[str, object]:
        if self.version < 1:
            raise ValueError("report version must be positive")
        digest = self.canonical_hash.lower()
        if not SHA256_PATTERN.fullmatch(digest):
            raise ValueError("canonical hash must be a lowercase SHA-256 digest")
        payload = {
            "report_id": str(self.report_id),
            "report_version_id": str(self.report_version_id),
            "version": self.version,
            "canonical_hash": digest,
        }
        if set(payload) != ALLOWED_ANCHOR_FIELDS:
            raise ValueError("anchor payload contains unsupported fields")
        return payload


@dataclass(frozen=True)
class AnchorReceipt:
    status: str
    transaction_hash: str
    chain_id: str
    proof_reference: str

    def public_payload(self) -> dict[str, str]:
        if self.status != "confirmed":
            raise ValueError("anchor receipt is not confirmed")
        return asdict(self)


class BlockchainAnchorAdapter(Protocol):
    def anchor(self, request: AnchorRequest) -> AnchorReceipt: ...


class DeterministicBlockchainAdapter:
    """Offline-safe adapter used until the blockchain owner supplies a live contract.

    The deterministic receipt makes local/CI behaviour reproducible while
    preserving the exact boundary a live testnet adapter must implement.
    """

    def __init__(self, chain_id: str = "mock-election-testnet") -> None:
        self.chain_id = chain_id

    def anchor(self, request: AnchorRequest) -> AnchorReceipt:
        payload = request.payload()
        seed = "|".join(str(payload[key]) for key in sorted(payload))
        transaction_hash = "0x" + hashlib.sha256(seed.encode("utf-8")).hexdigest()
        return AnchorReceipt(
            status="confirmed",
            transaction_hash=transaction_hash,
            chain_id=self.chain_id,
            proof_reference=f"mock://{self.chain_id}/{transaction_hash}",
        )
