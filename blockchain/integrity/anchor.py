"""On-chain anchoring client (web3.py). Optional dependency: pip install '.[chain]'.

Responsibilities (BLOCKCHAIN.md sections 12 and 13):
  * submit anchorRoot(batchId, root, leafCount, schemaHash) idempotently
  * track SUBMITTED -> CONFIRMED with a confirmation-depth policy
  * detect reorgs / replaced transactions
  * provide an `anchor_lookup` for independent verification

The signer key is read by the caller from the environment or a KMS. This
module never logs or persists it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Any

from web3 import Web3
from web3.exceptions import ContractLogicError, TransactionNotFound

from .hashing import from_hex

ABI = [
    {
        "type": "event", "name": "RootAnchored", "anonymous": False,
        "inputs": [
            {"name": "batchId", "type": "bytes32", "indexed": True},
            {"name": "merkleRoot", "type": "bytes32", "indexed": True},
            {"name": "leafCount", "type": "uint64", "indexed": False},
            {"name": "schemaHash", "type": "bytes32", "indexed": False},
            {"name": "submitter", "type": "address", "indexed": True},
        ],
    },
    {
        "type": "function", "name": "anchorRoot", "stateMutability": "nonpayable",
        "inputs": [
            {"name": "batchId", "type": "bytes32"},
            {"name": "merkleRoot", "type": "bytes32"},
            {"name": "leafCount", "type": "uint64"},
            {"name": "schemaHash", "type": "bytes32"},
        ],
        "outputs": [],
    },
    {
        "type": "function", "name": "getRoot", "stateMutability": "view",
        "inputs": [{"name": "batchId", "type": "bytes32"}],
        "outputs": [
            {"name": "merkleRoot", "type": "bytes32"},
            {"name": "leafCount", "type": "uint64"},
            {"name": "schemaHash", "type": "bytes32"},
            {"name": "submitter", "type": "address"},
        ],
    },
    {
        "type": "function", "name": "isAnchored", "stateMutability": "view",
        "inputs": [{"name": "batchId", "type": "bytes32"}],
        "outputs": [{"name": "", "type": "bool"}],
    },
]


class AnchorStatus(str, Enum):
    CREATED = "CREATED"
    BATCHED = "BATCHED"
    SUBMITTED = "SUBMITTED"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"
    REPLACED = "REPLACED"
    REORGED = "REORGED"
    RETRY_PENDING = "RETRY_PENDING"


def schema_hash(manifest_schema_version: str = "1.0") -> str:
    """bytes32 identifier of the manifest schema version, as 0x hex."""
    return "0x" + hashlib.sha256(f"ELECTION_MANIFEST_SCHEMA:{manifest_schema_version}".encode()).hexdigest()


@dataclass(frozen=True)
class SubmitResult:
    status: AnchorStatus
    transaction_hash: str | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class ConfirmationResult:
    status: AnchorStatus
    transaction_hash: str
    block_number: int | None = None
    block_hash: str | None = None
    confirmations: int = 0


class AnchorClient:
    def __init__(
        self,
        w3: Web3,
        contract_address: str,
        private_key: str | None = None,
        *,
        confirmations_required: int = 3,
        from_block: int | None = None,
    ) -> None:
        self.w3 = w3
        self.contract = w3.eth.contract(address=Web3.to_checksum_address(contract_address), abi=ABI)
        self._account = w3.eth.account.from_key(private_key) if private_key else None
        self.confirmations_required = confirmations_required
        self.from_block = from_block

    @property
    def chain_id(self) -> int:
        return self.w3.eth.chain_id

    @property
    def contract_address(self) -> str:
        return self.contract.address

    def is_anchored(self, batch_id: str) -> bool:
        return bool(self.contract.functions.isAnchored(from_hex(batch_id)).call())

    def submit(self, batch_id: str, merkle_root: str, leaf_count: int, schema: str) -> SubmitResult:
        """Idempotent: a batch already on chain is never re-submitted."""
        if self._account is None:
            raise ValueError("private_key is required to submit transactions")
        try:
            if self.is_anchored(batch_id):
                return SubmitResult(AnchorStatus.SUBMITTED, None, "ALREADY_ANCHORED")
            fn = self.contract.functions.anchorRoot(
                from_hex(batch_id), from_hex(merkle_root), leaf_count, from_hex(schema)
            )
            tx = fn.build_transaction(
                {
                    "from": self._account.address,
                    "nonce": self.w3.eth.get_transaction_count(self._account.address, "pending"),
                    "chainId": self.chain_id,
                }
            )
            signed = self._account.sign_transaction(tx)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            return SubmitResult(AnchorStatus.SUBMITTED, "0x" + tx_hash.hex().removeprefix("0x"))
        except (ConnectionError, TimeoutError, OSError):
            return SubmitResult(AnchorStatus.RETRY_PENDING, None, "RPC_UNAVAILABLE")
        except ContractLogicError:
            return SubmitResult(AnchorStatus.FAILED, None, "CONTRACT_REVERT")
        except ValueError as e:
            msg = str(e).lower()
            if "insufficient funds" in msg:
                return SubmitResult(AnchorStatus.FAILED, None, "INSUFFICIENT_FUNDS")
            if "nonce" in msg:
                return SubmitResult(AnchorStatus.RETRY_PENDING, None, "NONCE_CONFLICT")
            return SubmitResult(AnchorStatus.FAILED, None, "SUBMIT_ERROR")

    def check(self, transaction_hash: str) -> ConfirmationResult:
        """Poll a submitted transaction. Call repeatedly until CONFIRMED/FAILED."""
        try:
            receipt = self.w3.eth.get_transaction_receipt(transaction_hash)
        except TransactionNotFound:
            return ConfirmationResult(AnchorStatus.SUBMITTED, transaction_hash)

        if receipt["status"] != 1:
            return ConfirmationResult(AnchorStatus.FAILED, transaction_hash)

        head = self.w3.eth.block_number
        confs = head - receipt["blockNumber"] + 1
        # Reorg guard: the block we saw must still be canonical.
        canonical = self.w3.eth.get_block(receipt["blockNumber"])
        if canonical["hash"] != receipt["blockHash"]:
            return ConfirmationResult(AnchorStatus.REORGED, transaction_hash)

        status = AnchorStatus.CONFIRMED if confs >= self.confirmations_required else AnchorStatus.SUBMITTED
        return ConfirmationResult(
            status, transaction_hash, receipt["blockNumber"],
            "0x" + receipt["blockHash"].hex().removeprefix("0x"), confs,
        )

    def lookup(self, chain_id: int, contract_address: str, batch_id: str) -> dict[str, Any] | None:
        """AnchorLookup for integrity.proof.verify_proof_package."""
        if chain_id != self.chain_id or Web3.to_checksum_address(contract_address) != self.contract_address:
            return None
        if not self.is_anchored(batch_id):
            return None
        root, count, _schema, _submitter = self.contract.functions.getRoot(from_hex(batch_id)).call()
        return {
            "merkle_root": "0x" + root.hex(),
            "leaf_count": count,
            "confirmed": self._anchor_is_confirmed(batch_id),
        }

    def _anchor_is_confirmed(self, batch_id: str) -> bool:
        """Confirmed = the RootAnchored event sits in a canonical block that
        is at least `confirmations_required` deep."""
        head = self.w3.eth.block_number
        batch_bytes = from_hex(batch_id)

        # Chunked search backwards to respect public RPC query limits (e.g. Arbitrum max 10M blocks)
        chunk_size = 50_000
        min_block = self.from_block if self.from_block is not None else max(0, head - 500_000)
        to_block = head
        logs = []

        # If from_block is specifically given (e.g. proof package block number), query that exact range first
        if self.from_block is not None:
            query_to = min(head, self.from_block + 50)
            logs = self.contract.events.RootAnchored().get_logs(
                from_block=self.from_block,
                to_block=query_to,
                argument_filters={"batchId": batch_bytes},
            )

        if not logs:
            while to_block >= min_block:
                from_blk = max(min_block, to_block - chunk_size)
                chunk_logs = self.contract.events.RootAnchored().get_logs(
                    from_block=from_blk,
                    to_block=to_block,
                    argument_filters={"batchId": batch_bytes},
                )
                if chunk_logs:
                    logs = chunk_logs
                    break
                if from_blk == min_block:
                    break
                to_block = from_blk - 1

        if not logs:
            return False
        log = logs[0]
        canonical = self.w3.eth.get_block(log["blockNumber"])
        if canonical["hash"] != log["blockHash"]:
            return False
        return head - log["blockNumber"] + 1 >= self.confirmations_required
