import copy
import hashlib
import json
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from integrity import (
    ManifestError,
    MerkleError,
    MerkleProof,
    Outcome,
    build_batch,
    build_proof_package,
    canonicalise,
    get_proof,
    report_hash,
    verify_inclusion,
    verify_proof_package,
)
from integrity.merkle import ProofStep, leaf_hash_bytes, parent_hash_bytes

ROOT = Path(__file__).resolve().parent.parent
VEC = ROOT / "integrity" / "vectors"


def make(n=1, label="SUPPORTED"):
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


# ---------- canonicalisation / hashing ----------

def test_key_order_does_not_change_hash():
    m = make()
    assert report_hash(m) == report_hash(dict(reversed(list(m.items()))))


def test_independent_implementation_agrees():
    """Second implementation: stdlib json with sorted keys matches JCS for
    ASCII, integer-only manifests."""
    m = make()
    m["evidence_references"].sort(key=lambda r: r["evidence_id"])
    cb = json.dumps(m, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    assert cb == canonicalise(make())
    expected = hashlib.sha256(b"ELECTION_REPORT:v1" + b"\x00" + cb).hexdigest()
    assert report_hash(make()) == "0x" + expected


def test_domain_separator_matters():
    cb = canonicalise(make())
    bare = "0x" + hashlib.sha256(cb).hexdigest()
    assert report_hash(make()) != bare


def test_nfc_normalisation():
    a, b = make(2), make(2)
    a["claim"] = "Café polling unit"
    b["claim"] = "Café polling unit"
    assert report_hash(a) == report_hash(b)
    assert unicodedata.is_normalized("NFC", canonicalise(a).decode())


def test_evidence_sorted():
    a, b = make(), make()
    refs = [
        {"evidence_id": "b", "source_type": "media"},
        {"evidence_id": "a", "source_type": "official"},
    ]
    a["evidence_references"] = refs
    b["evidence_references"] = list(reversed(refs))
    assert report_hash(a) == report_hash(b)


def test_one_character_change_changes_hash():
    a, b = make(), make()
    b["summary"] += "."
    assert report_hash(a) != report_hash(b)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: m.update(summary=None),
        lambda m: m.update(report_version=1.5),
        lambda m: m.update(published_at="2026-11-12T10:15:00.123Z"),
        lambda m: m.update(published_at="2026-11-12T10:15:00+01:00"),
        lambda m: m.update(classification="TRUE"),
        lambda m: m.update(status="DRAFT"),
        lambda m: m.pop("claim"),
        lambda m: m.update(user_id="abc"),
        lambda m: m["review"].update(reviewer_id="abc"),
        lambda m: m.update(schema_version="9.9"),
        lambda m: m.update(report_version=0),
        lambda m: m["evidence_references"].append(copy.deepcopy(m["evidence_references"][0])),
    ],
)
def test_invalid_manifests_rejected(mutate):
    m = make()
    mutate(m)
    with pytest.raises(ManifestError):
        canonicalise(m)


def test_hash_format():
    h = report_hash(make())
    assert h.startswith("0x") and len(h) == 66 and h == h.lower()


# ---------- merkle ----------

def hashes(n):
    return [report_hash(make(i)) for i in range(1, n + 1)]


def test_empty_batch_rejected():
    with pytest.raises(MerkleError):
        build_batch([])


def test_duplicate_hash_rejected():
    h = hashes(2)
    with pytest.raises(MerkleError):
        build_batch([h[0], h[0]])


def test_single_leaf_root_is_leaf():
    h = hashes(1)
    b = build_batch(h)
    assert b.merkle_root == b.leaf_hashes[0]
    assert get_proof(b, 0).steps == ()


def test_two_leaf_manual_root():
    h = hashes(2)
    b = build_batch(h)
    l0, l1 = (leaf_hash_bytes(bytes.fromhex(x[2:])) for x in h)
    assert b.merkle_root == "0x" + parent_hash_bytes(l0, l1).hex()


def test_odd_leaf_duplicated_manual_root():
    h = hashes(3)
    b = build_batch(h)
    l = [leaf_hash_bytes(bytes.fromhex(x[2:])) for x in h]
    p01 = parent_hash_bytes(l[0], l[1])
    p22 = parent_hash_bytes(l[2], l[2])
    assert b.merkle_root == "0x" + parent_hash_bytes(p01, p22).hex()


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6, 7, 8, 9, 16, 17])
def test_all_proofs_verify(n):
    h = hashes(n)
    b = build_batch(h)
    for i in range(n):
        assert verify_inclusion(h[i], get_proof(b, i), b.merkle_root)


def test_batch_id_is_deterministic():
    h = hashes(4)
    assert build_batch(h).batch_id == build_batch(h).batch_id
    assert build_batch(h).batch_id != build_batch(h[:3]).batch_id


def test_order_changes_root():
    h = hashes(4)
    assert build_batch(h).merkle_root != build_batch(list(reversed(h))).merkle_root


def test_tampered_proof_rejected():
    h = hashes(5)
    b = build_batch(h)
    p = get_proof(b, 2)
    # wrong hash
    assert not verify_inclusion(h[3], p, b.merkle_root)
    # altered sibling
    bad = MerkleProof(p.leaf_index, p.leaf_count,
                      (ProofStep("0x" + "00" * 32, p.steps[0].direction),) + p.steps[1:])
    assert not verify_inclusion(h[2], bad, b.merkle_root)
    # flipped direction
    flip = "left" if p.steps[0].direction == "right" else "right"
    bad2 = MerkleProof(p.leaf_index, p.leaf_count,
                       (ProofStep(p.steps[0].sibling, flip),) + p.steps[1:])
    assert not verify_inclusion(h[2], bad2, b.merkle_root)
    # malformed direction
    bad3 = MerkleProof(p.leaf_index, p.leaf_count,
                       (ProofStep(p.steps[0].sibling, "up"),) + p.steps[1:])
    assert not verify_inclusion(h[2], bad3, b.merkle_root)


def test_leaf_and_parent_domains_differ():
    # A leaf hash must never equal an internal node hash of the same bytes.
    x = bytes(32)
    assert leaf_hash_bytes(x) != parent_hash_bytes(x[:16], x[16:])


# ---------- proof package ----------

CHAIN = 421614
ADDR = "0x" + "11" * 20
TX = "0x" + "22" * 32
BLOCK_HASH = "0x" + "33" * 32


def package(n=5, idx=2):
    ms = [make(i) for i in range(1, n + 1)]
    b = build_batch([report_hash(m) for m in ms])
    pkg = build_proof_package(
        manifest=ms[idx], batch=b, leaf_index=idx, chain_id=CHAIN,
        contract_address=ADDR, transaction_hash=TX, block_number=1,
        block_hash=BLOCK_HASH, confirmation_status="CONFIRMED", confirmations=3,
    )
    return ms, b, pkg


def lookup_for(b, confirmed=True):
    def f(chain_id, addr, batch_id):
        if (chain_id, addr, batch_id) != (CHAIN, ADDR, b.batch_id):
            return None
        return {
            "merkle_root": b.merkle_root,
            "leaf_count": b.leaf_count,
            "confirmed": confirmed,
            "chain_id": CHAIN,
            "contract_address": ADDR,
            "transaction_hash": TX,
            "block_number": 1,
            "block_hash": BLOCK_HASH,
            "confirmations": 3 if confirmed else 1,
            "receipt_status": 1,
            "reorged": False,
        }
    return f


def test_verified():
    ms, b, pkg = package()
    assert verify_proof_package(ms[2], pkg, lookup_for(b)) is Outcome.VERIFIED


def test_changing_one_character_fails():
    ms, b, pkg = package()
    m = copy.deepcopy(ms[2])
    m["summary"] = m["summary"].replace("Example", "Exampel")
    assert verify_proof_package(m, pkg, lookup_for(b)) is Outcome.HASH_MISMATCH


def test_invalid_manifest():
    ms, b, pkg = package()
    m = copy.deepcopy(ms[2])
    m["classification"] = "NOPE"
    assert verify_proof_package(m, pkg, lookup_for(b)) is Outcome.INVALID_MANIFEST


def test_altered_sibling():
    ms, b, pkg = package()
    pkg["proof"]["siblings"][0] = "0x" + "00" * 32
    assert verify_proof_package(ms[2], pkg, lookup_for(b)) is Outcome.INVALID_MERKLE_PROOF


def test_wrong_leaf_index():
    ms, b, pkg = package()
    pkg["leaf_index"] = 3
    assert verify_proof_package(ms[2], pkg, lookup_for(b)) is Outcome.INVALID_MERKLE_PROOF


def test_wrong_contract_or_chain():
    ms, b, pkg = package()
    pkg["contract_address"] = "0x" + "99" * 20
    assert verify_proof_package(ms[2], pkg, lookup_for(b)) is Outcome.ANCHOR_NOT_FOUND
    ms, b, pkg = package()
    pkg["chain_id"] = 1
    assert verify_proof_package(ms[2], pkg, lookup_for(b)) is Outcome.INVALID_ANCHOR_METADATA


def test_onchain_root_mismatch():
    ms, b, pkg = package()

    def lying(chain_id, addr, batch_id):
        anchor = lookup_for(b)(chain_id, addr, batch_id)
        anchor["merkle_root"] = "0x" + "ee" * 32
        return anchor

    assert verify_proof_package(ms[2], pkg, lying) is Outcome.INVALID_MERKLE_PROOF


def test_pending_and_unavailable():
    ms, b, pkg = package()
    assert verify_proof_package(ms[2], pkg, lookup_for(b, confirmed=False)) is Outcome.ANCHOR_PENDING

    def down(*a):
        raise ConnectionError("rpc down")

    assert verify_proof_package(ms[2], pkg, down) is Outcome.CHAIN_UNAVAILABLE


def test_unsupported_version():
    ms, b, pkg = package()
    pkg["merkle_algorithm_version"] = "merkle-v2"
    assert verify_proof_package(ms[2], pkg, lookup_for(b)) is Outcome.UNSUPPORTED_VERSION


def test_lookup_required_unless_offline():
    ms, b, pkg = package()
    with pytest.raises(ValueError):
        verify_proof_package(ms[2], pkg)
    assert (
        verify_proof_package(ms[2], pkg, offline=True)
        is Outcome.INVALID_ANCHOR_METADATA
    )


def test_offline_consistency_without_metadata():
    ms = [make(i) for i in range(1, 6)]
    b = build_batch([report_hash(m) for m in ms])
    pkg = build_proof_package(manifest=ms[2], batch=b, leaf_index=2)
    assert verify_proof_package(ms[2], pkg, offline=True) is Outcome.OFFLINE_CONSISTENT


def test_missing_or_invalid_chain_metadata_rejected():
    ms, b, pkg = package()
    missing_chain = dict(pkg)
    del missing_chain["chain_id"]
    assert verify_proof_package(ms[2], missing_chain, lookup_for(b)) is Outcome.INVALID_ANCHOR_METADATA

    bool_chain = dict(pkg, chain_id=True)
    assert verify_proof_package(ms[2], bool_chain, lookup_for(b)) is Outcome.INVALID_ANCHOR_METADATA

    empty_contract = dict(pkg, contract_address="")
    assert verify_proof_package(ms[2], empty_contract, lookup_for(b)) is Outcome.INVALID_ANCHOR_METADATA


def test_package_is_json_serialisable():
    _, _, pkg = package()
    json.dumps(pkg)


# ---------- vectors ----------

def test_vectors_are_reproducible():
    before = {p.name: p.read_bytes() for p in VEC.glob("*.json")}
    assert before, "run scripts/make_vectors.py first"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_vectors.py")],
                   check=True, cwd=ROOT, capture_output=True,
                   env={**__import__("os").environ, "PYTHONPATH": str(ROOT)})
    after = {p.name: p.read_bytes() for p in VEC.glob("*.json")}
    assert before == after


def test_vectors_match_code():
    for v in json.loads((VEC / "hash_vectors.json").read_text(encoding="utf-8")):
        cb = canonicalise(v["manifest"])
        assert cb.hex() == v["canonical_bytes_hex"]
        assert report_hash(v["manifest"]) == v["report_hash"]
    for v in json.loads((VEC / "merkle_vectors.json").read_text()):
        b = build_batch(v["report_hashes"])
        assert b.merkle_root == v["merkle_root"] and b.batch_id == v["batch_id"]
        for i, pd in enumerate(v["proofs"]):
            assert get_proof(b, i).to_dict() == pd
            assert verify_inclusion(v["report_hashes"][i], MerkleProof.from_dict(pd), v["merkle_root"])
