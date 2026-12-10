"""Narrow, provider-neutral adapter for immutable report hash anchoring.

Only public identifiers, a version number and the canonical SHA-256 digest are
allowed across this boundary. Report content, submissions and user identifiers
are deliberately absent from the contract.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from dataclasses import asdict, dataclass
from typing import Protocol

from app.core.config import get_settings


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


class LiveBatchAnchorAdapter:
    """Configured Arbitrum client; chain dependencies are loaded only by the worker."""

    def __init__(self):
        try:
            from web3 import Web3
            try:
                from integrity.anchor import AnchorClient
            except ImportError:
                from blockchain.integrity.anchor import AnchorClient
        except ImportError as exc:
            raise RuntimeError("Install blockchain[chain] to run the anchor worker") from exc
        settings = get_settings()
        private_key = os.environ.get("BLOCKCHAIN_PRIVATE_KEY")
        if not private_key:
            raise RuntimeError("BLOCKCHAIN_PRIVATE_KEY is required for anchoring")
        self.client = AnchorClient(
            Web3(Web3.HTTPProvider(settings.blockchain_rpc_url)),
            contract_address=settings.blockchain_contract_address,
            private_key=private_key,
            confirmations_required=settings.batch_confirmations_required,
        )
        if self.client.chain_id != settings.blockchain_chain_id:
            raise RuntimeError("Blockchain RPC chain ID does not match configuration")

    @property
    def chain_id(self) -> int:
        return self.client.chain_id

    @property
    def contract_address(self) -> str:
        return self.client.contract_address

    def submit(self, batch_id: str, root: str, count: int):
        try:
            from integrity.anchor import schema_hash
        except ImportError:
            from blockchain.integrity.anchor import schema_hash

        return self.client.submit(batch_id, root, count, schema_hash("1.0"))

    def check(self, transaction_hash: str):
        return self.client.check(transaction_hash)
