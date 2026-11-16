"""Generate deterministic test vectors into integrity/vectors/*.json.

Run:  python scripts/make_vectors.py
Re-running must produce byte-identical files (checked in tests).
"""

from __future__ import annotations

import json
from pathlib import Path

from integrity import build_batch, canonicalise, get_proof, report_hash
from integrity.hashing import hash_canonical_bytes, to_hex

OUT = Path(__file__).resolve().parent.parent / "integrity" / "vectors"


def manifest(n: int, label: str = "SUPPORTED") -> dict:
    return {
        "schema_version": "1.0",
        "report_id": f"00000000-0000-4000-8000-{n:012d}",
        "report_version": 1,
        "status": "PUBLISHED",
        "classification": label,
        "claim": f"Example electoral information claim {n}",
        "summary": "Example human-reviewed explanation",
        "evidence_references": [
            {
                "evidence_id": f"00000000-0000-4000-9000-{n:012d}",
                "source_type": "official",
                "source_url": "https://example.org/official-document",
                "content_hash": "0x" + "ab" * 32,
            }
        ],
        "review": {"decision": "APPROVED", "reviewed_at": "2026-11-12T10:00:00Z"},
        "published_at": "2026-11-12T10:15:00Z",
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # Hash vectors, including key-order and NFC cases.
    base = manifest(1)
    reordered = dict(reversed(list(base.items())))
    nfd = manifest(2)
    nfd["claim"] = "Café polling unit"  # NFD e + combining acute
    nfc = manifest(2)
    nfc["claim"] = "Café polling unit"  # NFC
    unsorted_ev = manifest(3)
    unsorted_ev["evidence_references"] = [
        {"evidence_id": "b", "source_type": "media", "source_url": "https://example.org/b"},
        {"evidence_id": "a", "source_type": "official", "source_url": "https://example.org/a"},
    ]

    cases = {"basic": base, "key_order_reversed": reordered, "nfd_input": nfd,
             "nfc_input": nfc, "unsorted_evidence": unsorted_ev}
    hash_vectors = []
    for name, m in cases.items():
        cb = canonicalise(m)
        hash_vectors.append(
            {
                "name": name,
                "manifest": m,
                "canonical_bytes_utf8": cb.decode("utf-8"),
                "canonical_bytes_hex": cb.hex(),
                "report_hash": to_hex(hash_canonical_bytes(cb)),
            }
        )
    (OUT / "hash_vectors.json").write_text(
        json.dumps(hash_vectors, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Merkle vectors for 1, 2, 3, 4, 5 leaves.
    merkle_vectors = []
    for count in (1, 2, 3, 4, 5):
        manifests = [manifest(i) for i in range(10, 10 + count)]
        hashes = [report_hash(m) for m in manifests]
        batch = build_batch(hashes)
        merkle_vectors.append(
            {
                "leaf_count": count,
                "report_hashes": hashes,
                "leaf_hashes": list(batch.leaf_hashes),
                "merkle_root": batch.merkle_root,
                "batch_id": batch.batch_id,
                "proofs": [get_proof(batch, i).to_dict() for i in range(count)],
            }
        )
    (OUT / "merkle_vectors.json").write_text(
        json.dumps(merkle_vectors, indent=2) + "\n", encoding="utf-8"
    )
    print("wrote", OUT)


if __name__ == "__main__":
    main()
