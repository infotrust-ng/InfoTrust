"""Report hashing for versioned, anchorable report manifests.

Thin wrapper over the shared `integrity` package from blockchain/. The hash is
computed over a MANIFEST (public, reviewed subset), never over the full
public_payload_json. build_manifest() is a pure function of the stored payload,
so anyone can rebuild the manifest from a stored report version later.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any

# Prefer the repository-vendored package (trusted, versioned with the app); fall
# back to the installed `integrity` distribution for deployments that install
# blockchain/ separately. No sys.path mutation: an unpredictable import is a
# dependency-confusion risk and makes failures hard to diagnose.
try:
    from blockchain.integrity import (
        ManifestError, canonicalise, report_hash, verify_proof_package,
    )
except ImportError as vendored_error:  # pragma: no cover - depends on layout
    try:
        from integrity import (  # type: ignore[no-redef]
            ManifestError, canonicalise, report_hash, verify_proof_package,
        )
    except ImportError as installed_error:
        raise ImportError(
            "The integrity package is unavailable. Install it with "
            "`pip install -e ./blockchain` (or run from the repository root) so "
            "report hashing and anchor verification can work."
        ) from installed_error
    del vendored_error

MANIFEST_SCHEMA_VERSION = "1.0"


def utc_ts(value: datetime | str | None) -> str:
    """RFC 3339 UTC, whole seconds, 'Z' suffix (required inside manifests)."""
    if value is None:
        raise ValueError("Timestamp cannot be None")
    if isinstance(value, str):
        if len(value) == 20 and value.endswith("Z"):
            return value
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _drop_none(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_none(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_drop_none(v) for v in value if v is not None]
    return value


def build_manifest(payload: dict[str, Any]) -> dict[str, Any]:
    """Map a stored public_payload_json to the agreed manifest.

    Drops `integrity` and every null. Renames label->classification,
    version->report_version, evidence->evidence_references.
    Sorts evidence_references by evidence_id ascending.
    """
    evidence = [
        {
            "evidence_id": str(e.get("id") or e.get("evidence_id")),
            "source_url": e.get("url") or e.get("source_url"),
            "publisher": e["publisher"],
            "excerpt": e["excerpt"],
            "direction": e["direction"],
            "published_at": e.get("published_at"),
            "retrieved_at": e["retrieved_at"],
            "content_hash": e.get("content_hash"),
        }
        for e in payload.get("evidence", [])
    ]
    evidence = sorted(evidence, key=lambda x: x["evidence_id"])
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "report_id": payload["report_id"],
        "report_version": payload.get("version") or payload.get("report_version"),
        "status": "PUBLISHED",
        "classification": payload.get("label") or payload.get("classification"),
        "claim": payload["claim"],
        "summary": payload.get("summary") or "",
        "context": payload.get("context"),
        "uncertainty": payload.get("uncertainty"),
        "evidence_references": evidence,
        "review": {
            "decision": "APPROVED",
            "reviewed_at": payload.get("reviewed_at") or payload.get("published_at"),
        },
        "published_at": payload["published_at"],
        "last_checked_at": payload.get("last_checked_at") or payload["published_at"],
        "previous_version": payload.get("previous_version"),
        "change_reason": payload.get("change_reason"),
    }
    return _drop_none(manifest)


def canonical_json_bytes(manifest: dict[str, Any]) -> bytes:
    return canonicalise(manifest)


def canonical_hash(manifest: dict[str, Any]) -> str:
    """64 lowercase hex chars, no '0x' (fits String(64) and the existing adapter pattern).

    Use anchor_hash() when talking to the integrity module.
    """
    if "schema_version" not in manifest:
        if "claim" in manifest and ("label" in manifest or "classification" in manifest):
            manifest = build_manifest(manifest)
        else:
            return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode("utf-8")).hexdigest()
    return report_hash(manifest)[2:]


def anchor_hash(digest: str) -> str:
    if digest.startswith("0x"):
        return digest
    return "0x" + digest
