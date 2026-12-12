#!/usr/bin/env python3
"""Export the staged INEC documents (READ-ONLY database access).

Writes the full text only to the private file named by INFOTRUST_FACTCHECK_SNAPSHOT
(outside the repository) and the public metadata manifest to ``evidence_snapshot.json``.
Run from the repository root with DATABASE_URL in the environment (never printed):

    export INFOTRUST_FACTCHECK_SNAPSHOT=/private/path/factcheck_evidence_snapshot.json
    PYTHONPATH=backend python backend/tests/evals/factcheck/export_snapshot.py

The query runs inside a READ ONLY transaction and only SELECTs from ``documents``.
Nothing is written to the database. Approval status is recorded as found.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa

HERE = Path(__file__).resolve().parent
OUT = HERE / "evidence_snapshot.json"  # public metadata manifest (no document text)

# From delivery-evidence/EVIDENCE_REVIEW.md (2026-12-11): id -> (key, review digest, review status)
DOCUMENTS = {
    "ebd1ae40-d334-4e28-9e29-297a0a54b5e5": ("calendar", "81c46891c4b4c6fc97abee9690d0a7053fb3f3fbd880e6390474c417b630218b", "APPROVE-CANDIDATE"),
    "5872c754-6268-4199-b964-8bac09d13798": ("voter_education", "a332ace00096df1812a2a69c3c6bd8fddad9440ea78962e0846376f681ddf87d", "APPROVE-CANDIDATE"),
    "5c4f0284-e0a0-47cf-9e2a-eb76dc2079a7": ("mock_accreditation", "811fc8ab58a6cc09b32b783728e9b315daf4d6ed10706672b40d13a8a1d80fd1", "APPROVE-CANDIDATE"),
    "fb46112c-768b-4170-b507-988caf992549": ("contact", "8d7cf4a210f836d6b6255aec4568655bfdd3c31e3077846908284e0c1795d3cd", "APPROVE-CANDIDATE"),
    "ea83f96f-4a6d-4e6b-b07b-6c2c68590573": ("press_listing", "998bb722c90df7f816064b01b66ee35ecde631728d7d47e63f02c35a62cb74ca", "APPROVE-CANDIDATE"),
    "b7e22e4b-90fc-4a5e-93b6-e120869255f2": ("parties", "f9a9bd230f6e90a36a8dcc8d2b9b03dcf747be95b3e400d662807ea7c0805b8b", "APPROVE-CANDIDATE"),
    "2bb41f83-267c-48ce-b5df-ea94635082eb": ("state_offices", "835973c9c518b128df35984da3fc1c2901a658ed89dfd0c0459a35d2bf53c29c", "APPROVE-CANDIDATE"),
    "e0bf73d4-3cd8-4a0f-9868-cd0dc50e72a5": ("ge2027_update", "dddb6641810c6304edd09813c2d83c6ffe67469ed518b2241f569855bd4d2e3f", "WITHHOLD"),
    "56033e6d-1f60-45d9-9745-dc080770ffbd": ("guidelines", "78a3fa176f4f3209ac2f99dc1acc677d943e9cba53f8f7f1c257b70dc660c2ae", "WITHHOLD"),
    "06a0db11-0874-4b75-9f01-49463f828c98": ("press_archive", "5c9bd74bd44c83dc68c51e3116c008ac8b2d5a226914c684c5c29ed21eef411b", "WITHHOLD"),
    "90c6cc78-d02a-41cf-8161-024d2e15cfe6": ("presidential_candidates", "c73f5dc8d1c097263350d51ebc53c7818239f7666a5ea3cf28c9ebfe49917a6d", "WITHHOLD"),
    "892c1502-91e9-4c2d-a6d1-5ac992bb2c0e": ("governorship_candidates", "15cc1fcb0b54075b8a52eaf676f33b2b553af8e931164044ee392f87b8d0a231", "WITHHOLD"),
    "61b8046b-0ac6-49d1-918b-2ac29fa435cc": ("ai_photos_clarification", "c40ede8affa53b6f4a474e683dccf53fcc877da25493b8fa14986f1133b48986", "WITHHOLD"),
    "44bba47e-b824-49fa-bf91-35000cae4da5": ("petad", "5472a49828d2473185eb1621cf9d0c45c143750ab03b271d352a74a851474179", "WITHHOLD"),
    "15eaf5cc-1c26-4764-b0c9-f1672daa335f": ("archived_presidential", "7a376ec63eee82fb82728a8449eead2cb97790208c1b0657417ad4364ae79569", "WITHHOLD"),
    "60b8b9ce-2e33-41fb-baa0-d2091838c3c8": ("archived_senatorial", "6e1a715fd9d8e244ab46dcfcc9fd1cec08244dd372a08d59bf50c2db7098d521", "WITHHOLD"),
    "e5c4b1fa-452b-4c46-98e7-a175750a74ae": ("home_page", "d8687d4bb2f78b4fc74cfb718751f79b3e5e96e549b5ec0479fda118f949d5a2", "WITHHOLD"),
}


def main() -> None:
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg", "postgresql+psycopg", 1)
    engine = sa.create_engine(url)
    with engine.connect() as conn:
        conn.execute(sa.text("SET TRANSACTION READ ONLY"))
        rows = conn.execute(sa.text(
            "SELECT id::text AS id, title, canonical_url, content_hash, retrieved_at, is_public, "
            "reviewed_at, published_at, version_number, language, content_type, text_content "
            "FROM documents WHERE id::text = ANY(:ids)"
        ), {"ids": list(DOCUMENTS)}).mappings().all()
        conn.rollback()
    by_id = {row["id"]: row for row in rows}
    missing = sorted(set(DOCUMENTS) - set(by_id))
    if missing:
        raise SystemExit(f"missing documents: {missing}")
    documents = []
    for doc_id, (key, digest, review) in DOCUMENTS.items():
        row = by_id[doc_id]
        text = row["text_content"] or ""
        documents.append({
            "id": doc_id,
            "key": key,
            "evidence_review_recommendation": review,
            "benchmark_role": "simulated_approved" if review == "APPROVE-CANDIDATE" else "withheld_unapproved",
            "title": row["title"],
            "canonical_url": row["canonical_url"],
            "content_hash_stored": row["content_hash"],
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "review_digest": digest,
            "retrieved_at": row["retrieved_at"].isoformat(),
            "published_at": row["published_at"].isoformat() if row["published_at"] else None,
            "approval_status_at_snapshot": "unreviewed" if row["reviewed_at"] is None else "reviewed",
            "is_public_at_snapshot": bool(row["is_public"]),
            "version_number": row["version_number"],
            "language": row["language"],
            "content_type": row["content_type"],
            "text": text,
        })
    snapshot = {
        "provenance": {
            "snapshot_taken": datetime.now(timezone.utc).date().isoformat(),
            "retrieved_from": "staged documents table (read-only SELECT inside a READ ONLY transaction)",
            "publisher": "Independent National Electoral Commission (INEC), public pages on www.inecnigeria.org",
            "approval_status_at_snapshot": "unreviewed (all 17 documents: is_public=false, reviewed_at=NULL)",
            "benchmark_use": (
                "The 7 APPROVE-CANDIDATE documents are marked approved/public/current ONLY inside the "
                "isolated benchmark database (simulated approval). The 10 WITHHOLD documents are loaded "
                "unapproved to test that withheld evidence is never used. The demo database is never written."
            ),
            "review_reference": "delivery-evidence/EVIDENCE_REVIEW.md",
            "content_hash_note": (
                "content_hash_stored is the value in documents.content_hash (computed by the crawler over its "
                "own normalisation input); text_sha256 is SHA-256 of the stored text_content."
            ),
        },
        "documents": documents,
    }
    # The full text stays private (licence unconfirmed): write it only to the path in
    # INFOTRUST_FACTCHECK_SNAPSHOT, which must be outside the repository.
    import sys
    sys.path.insert(0, str(HERE))
    from snapshot_source import ENV, make_manifest
    private = os.path.expanduser(os.environ.get(ENV, "").strip())
    if not private or Path(private).resolve().is_relative_to(HERE.parents[3]):
        raise SystemExit(f"Set {ENV} to a private path outside the repository for the full text.")
    Path(private).write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n")
    OUT.write_text(json.dumps(make_manifest(snapshot), ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {len(documents)} documents: full text to {ENV}, manifest to {OUT}")


if __name__ == "__main__":
    main()
