"""Validation and normalisation of on-chain identifiers."""

from __future__ import annotations

import re

_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_HEX32_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_UNPREFIXED_HEX32_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_UINT64_MAX = 2**64 - 1


class IdentifierError(ValueError):
    pass


def normalize_transaction_hash(value: object) -> str:
    if not isinstance(value, str):
        raise IdentifierError("transaction hash must be a string")
    raw = value.strip()
    if raw.startswith("0x"):
        raw = raw[2:]
    if not _UNPREFIXED_HEX32_RE.fullmatch(raw):
        raise IdentifierError("transaction hash must be 32 bytes of hex")
    return "0x" + raw.lower()


def normalize_hash32(value: object) -> str:
    if not isinstance(value, str) or not _HEX32_RE.fullmatch(value):
        raise IdentifierError("hash must be 0x-prefixed 32-byte hex")
    return value.lower()


def validate_address(value: object) -> str:
    if not isinstance(value, str) or not _ADDRESS_RE.fullmatch(value):
        raise IdentifierError("address must be 0x-prefixed 20-byte hex")
    return value.lower()


def valid_block_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and 0 <= value <= _UINT64_MAX


def valid_confirmations(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and 0 <= value <= _UINT64_MAX
