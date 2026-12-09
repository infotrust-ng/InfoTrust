# INTEGRITY_CONTRACT.md

Integration contract between the blockchain module (`blockchain/`) and the backend.
Status: **ACCEPTED v1**. Verified 102/102 tests passing on live Arbitrum Sepolia.
Items marked as historically OPEN have been resolved by live verification evidence.

The integrity layer proves a published report version matches an anchored
fingerprint. It does not prove any claim is true.

## 1. Manifest (what gets hashed)

Hash the **manifest**, not the full `public_payload_json`. The manifest is the
public, human-reviewed subset of a published report version. `integrity.*`
fields, proof data and reviewer-private data must never be inside it, because
the hash cannot contain itself.

Required fields (schema_version "1.0"):

| Field | Rule |
|---|---|
| schema_version | "1.0" |
| report_id | non-empty string (UUID, lowercase, hyphenated) |
| report_version | integer >= 1 |
| status | must be "PUBLISHED" |
| classification | one of the 8 fixed labels |
| claim, summary | strings |
| evidence_references | array of objects, each with a unique `evidence_id` |
| review | object, e.g. `decision`, `reviewed_at` |
| published_at | RFC 3339 UTC |

Extra public fields (for example `context`, `uncertainty`, `last_checked_at`,
`previous_version`) may be added once both sides agree. OPEN: final field list.

Forbidden anywhere in a manifest (validation rejects them): `email`, `phone`,
`user_id`, `submitter`, `reviewer_id`, `reviewer_notes`, `reviewer_name`,
`password`, `token`, `api_key`, `private_key`, `object_key`, `integrity`.

## 2. Canonicalisation, version `jcs-rfc8785-v1`

1. All strings (keys and values) normalised to Unicode NFC.
2. No floats. Integers and strings only. Scores are omitted or sent as strings.
3. No `null`. Absent fields are omitted.
4. Every key ending in `_at` is `YYYY-MM-DDTHH:MM:SSZ` (UTC, whole seconds).
5. `evidence_references` sorted by `evidence_id` ascending.
6. Serialised with RFC 8785 (JCS) to UTF-8 bytes, no BOM. Do not use
   `json.dumps(sort_keys=True)` in production code: it only matches JCS for
   simple ASCII and integer data.

## 3. Hash

```
report_hash = SHA256( "ELECTION_REPORT:v1" || 0x00 || canonical_bytes )
```

32 bytes internally, lowercase `0x`-prefixed hex in APIs, never truncated.
A bare SHA-256 of the JSON will NOT verify.

Backend must call `integrity.report_hash(manifest)` (or `canonicalise` plus
`hash_canonical_bytes`) in the publish transaction instead of re-implementing it.
Store on each `report_versions` row: `canonical_hash`, `canonicalisation_version`,
`hash_algorithm`, `manifest_schema_version`.

Test vectors: `integrity/vectors/hash_vectors.json`.

## 4. Merkle batching, version `merkle-sha256-v1`

```
leaf_hash   = SHA256(0x00 || report_hash)
parent_hash = SHA256(0x01 || left || right)
batch_id    = SHA256("ELECTION_BATCH:v1" || 0x00 || merkle_root || leaf_count_u64_be)
```

* Leaf order = order supplied. Backend should order by (report_id, report_version).
* Odd node is paired with itself. Siblings are never sorted; each proof step has
  an explicit direction (`left` or `right`, the side the sibling is on).
* Empty batches and duplicate report hashes in one batch are rejected.
  With the on-chain `leafCount` this closes the duplicate-last-leaf ambiguity.
* Single leaf: root equals leaf_hash.

Vectors: `integrity/vectors/merkle_vectors.json` (1 to 5 leaves).

## 5. Events

Anchoring is batched. `anchor_requested` is per report version, the anchor is per batch.
Consumers must be idempotent. No PII or media in any event.

### 5.1 backend to integrity: `integrity.anchor_requested`

```json
{
  "event_id": "uuid",
  "event_type": "integrity.anchor_requested",
  "schema_version": 1,
  "report_id": "uuid",
  "report_version": 2,
  "report_version_id": "uuid",
  "report_hash": "0x...",
  "manifest_schema_version": "1.0",
  "canonicalisation_version": "jcs-rfc8785-v1",
  "hash_algorithm": "sha256",
  "occurred_at": "2026-11-12T10:15:00Z",
  "correlation_id": "uuid"
}
```

Idempotency key: `(report_id, report_version)`. The integrity module needs the
manifest only to re-verify; it can be fetched by `report_version_id` or sent inline.

### 5.2 integrity to backend

`integrity.anchor_submitted`: `report_id, report_version, batch_id, merkle_root, tx_hash, chain_id`

`integrity.anchor_confirmed` (one per report version in the batch):

```json
{
  "event_id": "uuid",
  "event_type": "integrity.anchor_confirmed",
  "schema_version": 1,
  "report_id": "uuid",
  "report_version": 2,
  "report_hash": "0x...",
  "leaf_hash": "0x...",
  "leaf_index": 3,
  "leaf_count": 8,
  "batch_id": "0x...",
  "merkle_root": "0x...",
  "merkle_algorithm_version": "merkle-sha256-v1",
  "chain_id": 0,
  "contract_address": "0x...",
  "tx_hash": "0x...",
  "block_number": 0,
  "block_hash": "0x...",
  "confirmations": 3,
  "confirmation_status": "CONFIRMED",
  "confirmed_at": "2026-11-12T10:20:00Z",
  "proof": { "leaf_index": 3, "leaf_count": 8, "merkle_algorithm_version": "merkle-sha256-v1",
             "siblings": ["0x..."], "directions": ["right"] }
}
```

`integrity.anchor_failed`: `report_id, report_version, reason_code, retry_pending`.
`integrity.anchor_reorged`: same ids; backend resets status to PENDING.

Backend stores the proof as JSONB so `GET /reports/{id}` can return the full
proof package (`integrity.build_proof_package` shape).

## 6. Status mapping to the frontend `IntegrityStatus`

| Module state | API status |
|---|---|
| CREATED, BATCHED, RETRY_PENDING, REORGED | PENDING |
| SUBMITTED | SUBMITTED |
| CONFIRMED | CONFIRMED |
| FAILED, REPLACED (terminal) | FAILED |
| RPC or chain unreachable at read time | UNAVAILABLE |

Never show a verified state before CONFIRMED. Publication never waits on anchoring.

## 7. Verification outcomes

`VERIFIED, OFFLINE_CONSISTENT, INVALID_MANIFEST, HASH_MISMATCH,
INVALID_MERKLE_PROOF, INVALID_ANCHOR_METADATA, ANCHOR_NOT_FOUND, ANCHOR_PENDING,
CHAIN_UNAVAILABLE, UNSUPPORTED_VERSION`.

`VERIFIED` requires a successful, canonical receipt at sufficient depth and a
trusted root/leaf count from `AnchorClient.lookup`; package-supplied transaction
metadata is checked against that evidence, never trusted alone. `OFFLINE_CONSISTENT`
means only internal hash/proof consistency and must be displayed with
`verified=false`. Offline verification rejects packages that carry transaction,
block, chain or contract claims. Chain 42161 (Arbitrum One) is the approved mainnet and chain 421614 (Arbitrum Sepolia) is the approved testnet; 31337 is
accepted only with `allow_local_chain=True` for isolated tests.

CLI exit codes: `VERIFIED=0`, offline-consistent `=5`, invalid data `=1`, anchor
state `=2`, chain unavailable `=3`, usage/file error `=4`.

## 8. Python interface the backend calls

```python
from integrity import report_hash, build_batch, get_proof, build_proof_package, verify_proof_package
from integrity.proof import Outcome
from integrity.verify import verify_manifest_and_package, VerificationResult
from integrity.anchor import AnchorClient, schema_hash   # needs: pip install '.[chain]'
```

`build_proof_package(...)` now makes `chain_id`, `contract_address`,
`transaction_hash`, `block_number`, `block_hash`, `confirmation_status`,
`confirmed_at` and `confirmations` optional. Supply transaction metadata only
when it came from a trusted receipt. `verify_proof_package(..., offline=True,
allow_local_chain=False, min_confirmations=1)` returns `OFFLINE_CONSISTENT` for
metadata-free packages. `verify_manifest_and_package(...)` adds
`allow_local_chain` and sets `VerificationResult.to_dict()` keys `verified`,
`independently_verified` and `offline_consistent`; only `VERIFIED` sets the
first two true.

The backend wraps this only inside `backend/app/integrations/blockchain/adapter.py`.
Backend owns persistence, scheduling and the API. This package owns hashing,
batching, proofs and chain interaction. Signer configuration and rotation are
documented in `OPERATIONS.md`; no private keys belong in product code, argv or
logs.

## 9. OPEN decisions

1. EVM testnet (check RPC reliability, explorer, faucet).
2. Batching policy: max leaves, max wait, whether urgent reports flush early.
3. Confirmation depth (code default 3, set per network).
4. Final manifest field list.
5. Who holds the signer key and where (env for testnet, KMS later).
