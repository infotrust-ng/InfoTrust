"""Domain-separated SHA-256 report fingerprints.

    report_hash = SHA256(b"ELECTION_REPORT:v1" || 0x00 || canonical_bytes)

Returned as 32 raw bytes internally and as lowercase 0x-prefixed hex in APIs.
Never truncated.
"""

from __future__ import annotations

import hashlib
from typing import Any

from .canonical import canonicalise

HASH_ALGORITHM = "sha256"
REPORT_DOMAIN = b"ELECTION_REPORT:v1"


def hash_canonical_bytes(canonical_bytes: bytes) -> bytes:
    return hashlib.sha256(REPORT_DOMAIN + b"\x00" + canonical_bytes).digest()


def report_hash_bytes(manifest: dict[str, Any]) -> bytes:
    return hash_canonical_bytes(canonicalise(manifest))


def report_hash(manifest: dict[str, Any]) -> str:
    return to_hex(report_hash_bytes(manifest))


def to_hex(b: bytes) -> str:
    if len(b) != 32:
        raise ValueError("expected a 32-byte hash")
    return "0x" + b.hex()


def from_hex(s: str) -> bytes:
    if not isinstance(s, str) or not s.startswith("0x") or len(s) != 66 or s != s.lower():
        raise ValueError("hash must be lowercase 0x-prefixed 32-byte hex")
    return bytes.fromhex(s[2:])
