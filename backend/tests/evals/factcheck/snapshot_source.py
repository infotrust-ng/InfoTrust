"""Load the fact-check benchmark's evidence documents.

The public repository holds only a **metadata manifest** (``evidence_snapshot.json``):
title, URL, dates, benchmark role and the SHA-256 of each document's text. The full text
of the 17 public INEC web pages is not redistributed, because its licence is unconfirmed.

To run the benchmark, point ``INFOTRUST_FACTCHECK_SNAPSHOT`` at a private copy of the
full snapshot (for example one produced by ``export_snapshot.py``). Every document's text
must hash to the value in the manifest, so a different or edited copy is refused.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "evidence_snapshot.json"
ENV = "INFOTRUST_FACTCHECK_SNAPSHOT"
WITHHELD_NOTE = ("Full text not redistributed (licence of the source pages unconfirmed). "
                 f"Set {ENV} to a private copy whose text hashes match text_sha256.")


class SnapshotTextUnavailable(RuntimeError):
    """No private copy is configured (``INFOTRUST_FACTCHECK_SNAPSHOT`` unset): skip."""


class SnapshotTextInvalid(RuntimeError):
    """A private copy is configured but missing, unreadable or not matching: fail loudly."""


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def make_manifest(full: dict) -> dict:
    """Strip document text from a full snapshot, keeping metadata and hashes."""
    out = {key: value for key, value in full.items() if key != "documents"}
    out["text_policy"] = WITHHELD_NOTE
    out["documents"] = []
    for doc in full["documents"]:
        text = doc.get("text")
        meta = {key: value for key, value in doc.items() if key != "text"}
        if isinstance(text, str):
            if hashlib.sha256(text.encode()).hexdigest() != doc["text_sha256"]:
                raise ValueError(f"text_sha256 mismatch for document {doc['id']}")
            meta["text_chars"] = len(text)
        meta["text"] = None
        out["documents"].append(meta)
    return out


def load_snapshot() -> dict:
    """Manifest merged with verified full text.

    Raises ``SnapshotTextUnavailable`` when no copy is configured, and
    ``SnapshotTextInvalid`` when a configured copy cannot be used.
    """
    manifest = load_manifest()
    location = os.environ.get(ENV, "").strip()
    if not location:
        raise SnapshotTextUnavailable(WITHHELD_NOTE)
    path = Path(location).expanduser()
    if not path.is_file():
        raise SnapshotTextInvalid(f"{ENV} does not point to a readable file.")
    try:
        full = json.loads(path.read_text(encoding="utf-8"))
        texts = {doc["id"]: doc.get("text") for doc in full.get("documents", [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SnapshotTextInvalid(f"{ENV} is not a valid snapshot file ({type(exc).__name__}).") from exc
    merged = dict(manifest)
    merged["documents"] = []
    for doc in manifest["documents"]:
        text = texts.get(doc["id"])
        if not isinstance(text, str) or hashlib.sha256(text.encode()).hexdigest() != doc["text_sha256"]:
            raise SnapshotTextInvalid(f"Text for document {doc['id']} is missing or does not match the manifest.")
        merged["documents"].append({**doc, "text": text})
    return merged


def quote_ref(text: str, quote: str) -> dict:
    """A verifiable pointer to ``quote`` inside ``text`` (no quoted words stored)."""
    start = text.find(quote)
    if start < 0:
        raise ValueError("quote is not verbatim in the document")
    return {"start": start, "length": len(quote), "sha256": hashlib.sha256(quote.encode()).hexdigest()}


def resolve_quote(text: str, ref: dict) -> str:
    """Rebuild a quoted span from the private text and check its hash."""
    quote = text[ref["start"]:ref["start"] + ref["length"]]
    if len(quote) != ref["length"] or hashlib.sha256(quote.encode()).hexdigest() != ref["sha256"]:
        raise SnapshotTextInvalid("A label quote reference does not match the private document text.")
    return quote


def resolve_cases(cases: list[dict], snapshot: dict) -> list[dict]:
    """Copy of benchmark cases with each ``quote_ref`` resolved to its ``quote``."""
    texts = {doc["id"]: doc["text"] for doc in snapshot["documents"]}
    out = []
    for case in cases:
        evidence = []
        for item in case["expected_evidence"]:
            try:
                quote = resolve_quote(texts[item["document_id"]], item["quote_ref"])
            except (KeyError, TypeError) as exc:
                raise SnapshotTextInvalid(
                    f"Case {case.get('id')}: evidence reference cannot be resolved ({exc!r})."
                ) from exc
            evidence.append({**{k: v for k, v in item.items() if k != "quote_ref"}, "quote": quote})
        out.append({**case, "expected_evidence": evidence})
    return out
