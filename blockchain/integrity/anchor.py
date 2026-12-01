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
from web3.exceptions import ContractLogicError, TransactionNotFound, Web3Exception

try:
    from requests import RequestException
except ImportError:  # pragma: no cover - requests is a web3 HTTPProvider dependency
    RequestException = ()  # type: ignore[misc,assignment]

from .hashing import from_hex
from .identifiers import (
    normalize_hash32,
    normalize_transaction_hash,
    valid_block_number,
    validate_address,
)

_RPC_ERRORS = (ConnectionError, TimeoutError, OSError, Web3Exception, RequestException)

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
    {
        "type": "function", "name": "hasRole", "stateMutability": "view",
        "inputs": [{"name": "role", "type": "bytes32"}, {"name": "account", "type": "address"}],
        "outputs": [{"name": "", "type": "bool"}],
    },
    {
        "type": "function", "name": "ANCHOR_ROLE", "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "bytes32"}],
    },
]


def _hex32(value: Any) -> str:
    if hasattr(value, "hex"):
        raw = value.hex()
    else:
        raw = str(value)
    return normalize_hash32("0x" + raw.removeprefix("0x"))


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
        lookback_blocks: int = 500_000,
    ) -> None:
        self.w3 = w3
        self.contract = w3.eth.contract(
            address=Web3.to_checksum_address(validate_address(contract_address)), abi=ABI
        )
        self._account = w3.eth.account.from_key(private_key) if private_key else None
        self.confirmations_required = confirmations_required
        self.from_block = from_block
        self.lookback_blocks = lookback_blocks

    @property
    def chain_id(self) -> int:
        return self.w3.eth.chain_id

    @property
    def contract_address(self) -> str:
        return self.contract.address

    def has_anchor_role(self, address: str) -> bool:
        role = Web3.keccak(text="ANCHOR_ROLE")
        account = Web3.to_checksum_address(validate_address(address))
        return bool(self.contract.functions.hasRole(role, account).call())

    def relayer_balance_wei(self) -> int:
        """Return the configured signer account balance in wei."""
        if self._account is None:
            raise ValueError("private_key is required to check relayer balance")
        return int(self.w3.eth.get_balance(self._account.address))

    def is_anchored(self, batch_id: str) -> bool:
        return bool(self.contract.functions.isAnchored(from_hex(batch_id)).call())

    def submit(
        self,
        batch_id: str,
        merkle_root: str,
        leaf_count: int,
        schema: str,
        *,
        nonce: int | None = None,
        fee_multiplier: float = 1.0,
    ) -> SubmitResult:
        """Idempotent: a batch already on chain is never re-submitted."""
        if self._account is None:
            raise ValueError("private_key is required to submit transactions")
        if fee_multiplier < 1.0:
            raise ValueError("fee_multiplier must be >= 1.0")
        try:
            if self.is_anchored(batch_id):
                return SubmitResult(AnchorStatus.SUBMITTED, None, "ALREADY_ANCHORED")
            fn = self.contract.functions.anchorRoot(
                from_hex(batch_id), from_hex(merkle_root), leaf_count, from_hex(schema)
            )
            tx_nonce = (
                nonce
                if nonce is not None
                else self.w3.eth.get_transaction_count(self._account.address, "pending")
            )
            tx = fn.build_transaction(
                {
                    "from": self._account.address,
                    "nonce": tx_nonce,
                    "chainId": self.chain_id,
                }
            )
            if fee_multiplier > 1.0:
                for fee_key in ("maxFeePerGas", "maxPriorityFeePerGas", "gasPrice"):
                    if fee_key in tx and isinstance(tx[fee_key], int):
                        tx[fee_key] = int(tx[fee_key] * fee_multiplier)
            signed = self._account.sign_transaction(tx)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            return SubmitResult(AnchorStatus.SUBMITTED, _hex32(tx_hash))
        except ContractLogicError:
            return SubmitResult(AnchorStatus.FAILED, None, "CONTRACT_REVERT")
        except _RPC_ERRORS:
            return SubmitResult(AnchorStatus.RETRY_PENDING, None, "RPC_UNAVAILABLE")
        except ValueError as e:
            msg = str(e).lower()
            if "insufficient funds" in msg:
                return SubmitResult(AnchorStatus.FAILED, None, "INSUFFICIENT_FUNDS")
            if "nonce" in msg or "underpriced" in msg or "already known" in msg:
                return SubmitResult(AnchorStatus.RETRY_PENDING, None, "NONCE_CONFLICT")
            return SubmitResult(AnchorStatus.FAILED, None, "SUBMIT_ERROR")

    def check(
        self,
        transaction_hash: str,
        *,
        batch_id: str | None = None,
        submitted_at_block: int | None = None,
        max_pending_blocks: int = 20,
    ) -> ConfirmationResult:
        """Poll a submitted transaction. Call repeatedly until CONFIRMED/FAILED/REPLACED/REORGED."""
        transaction_hash = normalize_transaction_hash(transaction_hash)
        try:
            receipt = self.w3.eth.get_transaction_receipt(transaction_hash)
        except TransactionNotFound:
            try:
                if batch_id is not None and self.is_anchored(batch_id):
                    return ConfirmationResult(AnchorStatus.REPLACED, transaction_hash)
                if submitted_at_block is not None:
                    head = self.w3.eth.block_number
                    if head - submitted_at_block >= max_pending_blocks:
                        return ConfirmationResult(AnchorStatus.REORGED, transaction_hash)
            except _RPC_ERRORS:
                return ConfirmationResult(AnchorStatus.RETRY_PENDING, transaction_hash)
            return ConfirmationResult(AnchorStatus.SUBMITTED, transaction_hash)
        except _RPC_ERRORS:
            return ConfirmationResult(AnchorStatus.RETRY_PENDING, transaction_hash)

        if receipt["status"] != 1:
            return ConfirmationResult(AnchorStatus.FAILED, transaction_hash)

        try:
            head = self.w3.eth.block_number
            confs = head - receipt["blockNumber"] + 1
            # Reorg guard: the block we saw must still be canonical.
            canonical = self.w3.eth.get_block(receipt["blockNumber"])
        except _RPC_ERRORS:
            return ConfirmationResult(AnchorStatus.RETRY_PENDING, transaction_hash)

        if canonical["hash"] != receipt["blockHash"]:
            return ConfirmationResult(AnchorStatus.REORGED, transaction_hash)

        status = AnchorStatus.CONFIRMED if confs >= self.confirmations_required else AnchorStatus.SUBMITTED
        return ConfirmationResult(
            status, transaction_hash, receipt["blockNumber"],
            _hex32(receipt["blockHash"]), confs,
        )

    def lookup(self, chain_id: int, contract_address: str, batch_id: str) -> dict[str, Any] | None:
        """Return trusted root, receipt and block evidence for the verifier."""
        if (
            isinstance(chain_id, bool)
            or not isinstance(chain_id, int)
            or chain_id != self.chain_id
        ):
            return None
        try:
            supplied_address = validate_address(contract_address)
        except ValueError:
            return None
        if Web3.to_checksum_address(supplied_address) != self.contract_address:
            return None
        try:
            if not self.is_anchored(batch_id):
                return None
            root, count, schema, _submitter = self.contract.functions.getRoot(from_hex(batch_id)).call()
            evidence = self._anchor_evidence(batch_id)
            if evidence is None:
                return None
            return {
                "merkle_root": _hex32(root),
                "leaf_count": count,
                "confirmed": evidence["confirmed"],
                "chain_id": self.chain_id,
                "contract_address": self.contract_address,
                "transaction_hash": evidence["transaction_hash"],
                "block_number": evidence["block_number"],
                "block_hash": evidence["block_hash"],
                "confirmations": evidence["confirmations"],
                "receipt_status": evidence["receipt_status"],
                "reorged": evidence["reorged"],
                "schema_hash": _hex32(schema),
            }
        except ContractLogicError:
            return None
        except _RPC_ERRORS as exc:
            raise ConnectionError(f"RPC lookup failed: {exc}") from exc

    def _anchor_evidence(self, batch_id: str) -> dict[str, Any] | None:
        logs = self._find_logs(batch_id)
        if not logs:
            return None
        head = self.w3.eth.block_number
        for log in logs:
            try:
                receipt = self.w3.eth.get_transaction_receipt(log["transactionHash"])
            except TransactionNotFound:
                continue
            receipt_status = int(receipt.get("status", 0))
            block_hash = _hex32(receipt["blockHash"])
            reorged = block_hash != _hex32(log["blockHash"])
            canonical = self.w3.eth.get_block(receipt["blockNumber"])
            if _hex32(canonical["hash"]) != block_hash:
                reorged = True
            confirmations = max(0, head - receipt["blockNumber"] + 1)
            return {
                "transaction_hash": _hex32(log["transactionHash"]),
                "block_number": receipt["blockNumber"],
                "block_hash": block_hash,
                "confirmations": confirmations,
                "receipt_status": receipt_status,
                "reorged": reorged,
                "confirmed": (
                    receipt_status == 1
                    and not reorged
                    and confirmations >= self.confirmations_required
                ),
            }
        return None

    def _find_logs(self, batch_id: str) -> list[dict[str, Any]]:
        head = self.w3.eth.block_number
        batch_bytes = from_hex(batch_id)
        chunk_size = 50_000
        min_block = (
            self.from_block
            if valid_block_number(self.from_block)
            else max(0, head - max(0, self.lookback_blocks))
        )
        to_block = head
        logs: list[dict[str, Any]] = []
        if self.from_block is not None and valid_block_number(self.from_block):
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
        return logs

    def _anchor_is_confirmed(self, batch_id: str) -> bool:
        evidence = self._anchor_evidence(batch_id)
        return bool(evidence and evidence["confirmed"])
