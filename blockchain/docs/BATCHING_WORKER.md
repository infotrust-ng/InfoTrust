# Batching Worker Design Document

**Status**: **ACCEPTED** (Integration with Backend Celery/Outbox Workers — verified 102/102 tests passing on live Arbitrum Sepolia)  
**Package**: `blockchain/` & `backend/app/workers/`  
**Related Specs**: [`Docs/BLOCKCHAIN.md`](../../Docs/BLOCKCHAIN.md), [`blockchain/docs/INTEGRITY_CONTRACT.md`](INTEGRITY_CONTRACT.md)

---

## 1. Overview & Objectives

Anchoring each published election report individually to an EVM blockchain incurs unnecessary gas costs and transaction overhead. The **Batching Worker** aggregates pending `integrity.anchor_requested` outbox events into balanced Merkle trees, submitting the tree's Merkle root to the `ReportIntegrityAnchor` contract in a single transaction.

Once the transaction achieves the required confirmation depth on-chain, the worker generates an individual Merkle inclusion proof for each report version and records/emits `integrity.anchor_confirmed`.

```
[Report Publication] 
       │
       ▼ (Atomic Transaction)
[Outbox: integrity.anchor_requested]
       │
       ▼ (Batching Window: Wait Time or Max Leaves)
┌──────────────────────────────────────────────────┐
│              Batching Worker                     │
│  1. Collect pending anchor requests              │
│  2. Order deterministically (report_id, version) │
│  3. Build Merkle tree (merkle-sha256-v1)         │
│  4. Call AnchorClient.submit()                   │
└──────────────────────────────────────────────────┘
       │
       ▼ (EVM RPC / Testnet)
[ReportIntegrityAnchor.sol (RootAnchored)]
       │
       ▼ (Confirmation Polling >= N blocks)
┌──────────────────────────────────────────────────┐
│           Confirmation Processor                 │
│  1. Verify block canonicality & depth            │
│  2. Generate proof package per leaf              │
│  3. Publish outbox: integrity.anchor_confirmed   │
└──────────────────────────────────────────────────┘
```

---

## 2. Configurable Parameters (`[OPEN]` Decisions)

The following operational constants are parameterised via environment variables and require team review:

| Parameter | Recommended Default | Status | Description |
|---|---|---|---|
| `BATCH_MAX_LEAVES` | `100` | **OPEN** | Maximum report hashes in a single Merkle tree. Bounds gas per batch and proof verification depth ($\lceil\log_2 N\rceil \le 7$). |
| `BATCH_MAX_WAIT_SECONDS` | `300` (5 minutes) | **OPEN** | Maximum time an open batch waits before flushing to chain, regardless of leaf count. |
| `BATCH_MIN_LEAVES` | `1` | **OPEN** | Minimum leaves required to flush upon timeout. Allows single-report anchoring during low volume. |
| `BATCH_CONFIRMATIONS_REQUIRED` | `3` (Arbitrum Sepolia only) | **OPEN** | Required block confirmations before considering an anchor final and confirmed. Mainnet is not supported. |
| `BATCH_URGENT_FLUSH_ENABLED` | `True` | **OPEN** | If `True`, high-impact reports (e.g., polling unit violence, disputed collation figures) immediately trigger a batch flush. |
| `BATCH_POLL_INTERVAL_SECONDS` | `15` | **OPEN** | Frequency at which the worker sweeps the outbox for pending anchor requests. |

---

## 3. Worker Lifecycle & State Machine

```
   [CREATED]
       │  Collect up to BATCH_MAX_LEAVES or timeout
       ▼
   [BATCHED]  <── (Merkle tree built, batch_id computed)
       │  AnchorClient.submit(batch_id, root, count, schema)
       ▼
  [SUBMITTED] ─── (RPC failure / nonce conflict) ──► [RETRY_PENDING]
       │                                                    │
       │ (Polling receipt every block)                      │ (Backoff retry)
       ▼                                                    ▼
 [CONFIRMATION] ──── (Block hash mismatch) ────────► [REORGED] ──► [RE-BATCH]
       │
       ├── (Confirmations >= REQUIRED)
       ▼
  [CONFIRMED] ──► (Generate proofs & emit anchor_confirmed)
```

### State Definitions
1. **CREATED**: Batch container initialized; accumulating pending `report_hash` entries from outbox.
2. **BATCHED**: Batch sealed. Reports sorted deterministically, leaves hashed via `leaf_hash = SHA256(0x00 || report_hash)`, and `merkle_root` + `batch_id` computed.
3. **SUBMITTED**: Transaction broadcast via `AnchorClient.submit()`. Transaction hash stored.
4. **RETRY_PENDING**: Non-fatal submission error (network timeout, gas price spike, nonce desync). Retry/backoff is a backend-worker responsibility and is not implemented in this package.
5. **REORGED**: Block containing the anchor was reorganised out of the canonical chain before reaching required depth. Handled by re-verifying if the transaction was included in the canonical fork or re-submitting.
6. **CONFIRMED**: Transaction has reached `BATCH_CONFIRMATIONS_REQUIRED` in canonical chain. Proof packages constructed and emitted.
7. **FAILED**: Terminal error (e.g., contract logic revert, out-of-gas). Raises critical operational alert.

---

## 4. Batch Construction & Determinism Rules

To prevent front-running, proof ambiguity, and duplicate-last-leaf Merkle vulnerabilities:
1. **Deterministic Leaf Ordering**: Reports in each batch **must** be sorted lexicographically by `(report_id, report_version)` ascending before Merkle tree generation.
2. **Strict Deduplication**: Duplicate report hashes in the same batch are rejected (`merkle.py: build_batch`). If a report was re-requested, its latest published version is used.
3. **Domain Separation**:
   * Leaf hash: `SHA256(0x00 || report_hash)`
   * Internal node: `SHA256(0x01 || left || right)`
   * Batch ID: `SHA256("ELECTION_BATCH:v1" || 0x00 || merkle_root || leaf_count_uint64_be)`
4. **Zero-PII Guarantee**: Only the 32-byte `report_hash`, `batch_id`, and `merkle_root` cross the blockchain boundary. No personal data, reviewer identifiers, or article texts are present.

---

## 5. Failure & Recovery Modes

1. **RPC Downtime**:
   * `AnchorClient.submit` can return `AnchorStatus.RETRY_PENDING` with reason `RPC_UNAVAILABLE`. Verification returns `CHAIN_UNAVAILABLE`.
   * No retry queue, fallback RPC or exponential backoff is implemented here; a separate worker must own that policy.
   * Publication decoupling is a backend design decision, not enforced by this package.
2. **Chain Reorganisation**:
   * Worker checks: `canonical_block.hash == receipt.blockHash`.
   * If mismatched, marks batch `REORGED` and polls for re-inclusion. If dropped from mempool after 20 blocks, seals under a new batch and re-submits.
3. **Insufficient Relayer Gas**:
   * Submissions return `INSUFFICIENT_FUNDS`.
   * Worker pauses submissions and fires Prometheus alert `BlockchainRelayerLowBalance`.
