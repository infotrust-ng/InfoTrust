"""Manifest validation and canonicalisation (JCS, RFC 8785).

Rules (version "jcs-rfc8785-v1"):
  * Strings are normalised to Unicode NFC before canonicalisation.
  * No floats and no booleans-as-numbers. Integers only for numeric values.
  * No null values. Absent fields must be omitted.
  * Any key ending in "_at" must be RFC 3339 UTC, whole seconds, "Z" suffix.
  * `evidence_references` is sorted by `evidence_id` ascending.
  * Output is UTF-8 bytes with no BOM, produced by a tested RFC 8785 library.

The same function MUST be used by every component (backend publish
transaction, integrity module, verifier).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any

import rfc8785

CANONICALISATION_VERSION = "jcs-rfc8785-v1"

# The eight fixed labels (BACKEND.md section 7).
LABELS = frozenset(
    {
        "SUPPORTED",
        "CONTRADICTED",
        "PARTIALLY_SUPPORTED",
        "MISLEADING_CONTEXT",
        "OUTDATED",
        "UNVERIFIED",
        "INSUFFICIENT_EVIDENCE",
        "REVIEW_REQUIRED",
    }
)

SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})

REQUIRED_FIELDS = (
    "schema_version",
    "report_id",
    "report_version",
    "status",
    "classification",
    "claim",
    "summary",
    "evidence_references",
    "review",
    "published_at",
)

# YYYY-MM-DDTHH:MM:SSZ, whole seconds, UTC only.
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

# Keys that must never appear anywhere in a manifest (privacy, section 8).
FORBIDDEN_KEYS = frozenset(
    {
        "email",
        "phone",
        "user_id",
        "submitter",
        "reviewer_id",
        "reviewer_notes",
        "reviewer_name",
        "password",
        "token",
        "api_key",
        "private_key",
        "object_key",
        "integrity",
    }
)


class ManifestError(ValueError):
    """The manifest cannot be validated or canonicalised."""


def _normalise(value: Any, path: str = "$") -> Any:
    """Recursively NFC-normalise strings and reject disallowed types."""
    if value is None:
        raise ManifestError(f"{path}: null is not allowed; omit the field")
    if isinstance(value, bool):
        # bool is a subclass of int; allow real JSON booleans.
        return value
    if isinstance(value, float):
        raise ManifestError(f"{path}: floats are not allowed; use integers or strings")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_normalise(v, f"{path}[{i}]") for i, v in enumerate(value)]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise ManifestError(f"{path}: object keys must be strings")
            nk = unicodedata.normalize("NFC", k)
            if nk in out:
                raise ManifestError(f"{path}.{nk}: duplicate key after normalisation")
            if nk.lower() in FORBIDDEN_KEYS:
                raise ManifestError(f"{path}.{nk}: field is forbidden in a public manifest")
            if nk.endswith("_at"):
                try:
                    validate_timestamp(v)
                except ManifestError as exc:
                    raise ManifestError(f"{path}.{nk}: {exc}") from None
            out[nk] = _normalise(v, f"{path}.{nk}")
        return out
    raise ManifestError(f"{path}: unsupported type {type(value).__name__}")


def validate_timestamp(value: object) -> str:
    if not isinstance(value, str) or not _TS_RE.fullmatch(value):
        raise ManifestError("timestamp must be RFC 3339 UTC with 'Z' and whole seconds")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise ManifestError("timestamp is not a real UTC date and time") from None
    return value


def validate_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return a normalised, validated, deterministically ordered copy."""
    if not isinstance(manifest, dict):
        raise ManifestError("manifest must be an object")

    m = _normalise(manifest)

    missing = [f for f in REQUIRED_FIELDS if f not in m]
    if missing:
        raise ManifestError(f"missing required fields: {', '.join(missing)}")

    if m["schema_version"] not in SUPPORTED_SCHEMA_VERSIONS:
        raise ManifestError(f"unsupported schema_version: {m['schema_version']}")
    if not isinstance(m["report_id"], str) or not m["report_id"]:
        raise ManifestError("report_id must be a non-empty string")
    if (
        not isinstance(m["report_version"], int)
        or isinstance(m["report_version"], bool)
        or m["report_version"] < 1
    ):
        raise ManifestError("report_version must be an integer >= 1")
    if m["classification"] not in LABELS:
        raise ManifestError(f"classification must be one of {sorted(LABELS)}")
    if m["status"] != "PUBLISHED":
        raise ManifestError("only PUBLISHED report versions may be committed")

    refs = m["evidence_references"]
    if not isinstance(refs, list):
        raise ManifestError("evidence_references must be an array")
    ids: list[str] = []
    for i, ref in enumerate(refs):
        if not isinstance(ref, dict) or not isinstance(ref.get("evidence_id"), str):
            raise ManifestError(f"evidence_references[{i}].evidence_id is required")
        ids.append(ref["evidence_id"])
    if len(set(ids)) != len(ids):
        raise ManifestError("evidence_references contain duplicate evidence_id values")
    m["evidence_references"] = sorted(refs, key=lambda r: r["evidence_id"])

    return m


def canonicalise(manifest: dict[str, Any]) -> bytes:
    """Validate, normalise and return the JCS canonical UTF-8 bytes."""
    return rfc8785.dumps(validate_manifest(manifest))
