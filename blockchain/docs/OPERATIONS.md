# Blockchain Integrity Operations & Key Management Guide

**Status**: ACTIVE  
**Audience**: Blockchain Engineers, DevOps, SRE, Election Observers  
**Target Contract**: `ReportIntegrityAnchor.sol`  
**Reference**: [`Docs/BLOCKCHAIN.md`](../../Docs/BLOCKCHAIN.md), [`INTEGRITY_CONTRACT.md`](INTEGRITY_CONTRACT.md)

---

## 1. Key Management & Role Separation

The `ReportIntegrityAnchor` contract enforces strict role-based access control (RBAC) via OpenZeppelin's `AccessControl`:

```
┌─────────────────────────────────┐       ┌─────────────────────────────────┐
│       DEFAULT_ADMIN_ROLE        │       │           ANCHOR_ROLE           │
│   (Multisig / Cold Storage)     │       │     (Relayer Hot Key / KMS)     │
├─────────────────────────────────┤       ├─────────────────────────────────┤
│ • Grant / revoke ANCHOR_ROLE    │       │ • Call anchorRoot(...)          │
│ • Rotate admin keys             │       │ • Zero admin / upgrade rights   │
│ • Set future contracts          │       │ • Cannot tamper with state      │
└─────────────────────────────────┘       └─────────────────────────────────┘
```

### Storage Guidelines by Environment

| Environment | Key Type | Storage Location | Protection |
|---|---|---|---|
| **Local Dev / Anvil** | Ephemeral | Well-known test private keys | Disposable anvil instances |
| **Testnet (Sepolia/Base)** | Hot Key | Environment variable `ANCHOR_PRIVATE_KEY` (untracked `.env`) | Restricted cloud secret manager |
| **Production** | Hot Relayer | AWS KMS / GCP KMS / OpenZeppelin Defender | Hardware-backed HSM signing; key export forbidden |
| **Production Admin** | Cold Key | Safe Multi-Signature (e.g., 3-of-5 signers) | Hardware wallets (Ledger/Trezor) |

---

## 2. Signer Rotation Runbook

When rotating the operational relayer key (routine monthly rotation or emergency compromise):

### Step 1: Provision New Relayer
1. Generate a new address: `0xNEW_RELAYER`.
2. Fund the new relayer with initial gas (e.g., $0.1$ ETH on testnet, or native L2 token).

### Step 2: Grant Role (Admin Action)
From the admin account or multi-sig:
```solidity
// Call grantRole on ReportIntegrityAnchor
contract.grantRole(ANCHOR_ROLE, 0xNEW_RELAYER);
```
Verify role assignment:
```bash
# Verify via cast or web3 call
cast call $CONTRACT_ADDRESS "hasRole(bytes32,address)(bool)" \
  $(cast keccak "ANCHOR_ROLE") 0xNEW_RELAYER --rpc-url $RPC_URL
```

### Step 3: Switch Worker Configuration
Update the worker's runtime secret `ANCHOR_PRIVATE_KEY` (or KMS Key ID) to point to `0xNEW_RELAYER`. Restart the worker process.

### Step 4: Revoke Old Relayer (Admin Action)
Once the new relayer has successfully broadcast at least one batch:
```solidity
contract.revokeRole(ANCHOR_ROLE, 0xOLD_RELAYER);
```
Sweep any remaining gas balance from `0xOLD_RELAYER` back to the operational treasury.

---

## 3. Gas & Relayer Balance Monitoring

The anchoring worker monitors relayer balance before every batch submission.

### Alert Thresholds
* **WARNING**: Balance $< 0.10$ ETH (Alert ops team for automated top-up).
* **CRITICAL**: Balance $< 0.02$ ETH (Batch submission pauses to prevent out-of-gas reverts; fallback alert sent).

### Prometheus Metrics
* `blockchain_relayer_balance_wei`: Gauge of relayer native token balance.
* `blockchain_anchor_submissions_total{status="submitted|failed|reorged"}`: Counter of anchoring attempts.
* `blockchain_anchor_gas_used_total`: Cumulative gas consumed.
* `blockchain_anchor_confirmation_duration_seconds`: Histogram of time to reach required depth.

---

## 4. RPC Reliability & Failover Strategy

To ensure high availability during peak election periods:

1. **RPC Pools**: Configure primary and secondary RPC endpoints in the worker environment:
   ```env
   BLOCKCHAIN_RPC_URL="https://sepolia.infura.io/v3/YOUR-KEY"
   BLOCKCHAIN_RPC_FALLBACK_URL="https://rpc.sepolia.org"
   ```
2. **Exponential Backoff**: Transient RPC connection errors or HTTP 429 (rate-limiting) trigger exponential backoff ($2^k \times 1.5\text{s}$, max 60s).
3. **Decoupled User Experience**: Even if all RPC endpoints are temporarily offline, **public report publication is never blocked**. Reports remain fully accessible, displaying `PENDING` integrity status until anchoring catches up.

---

## 5. Chain Reorganisation (Reorg) Response

EVM chains can experience block reorganisations. The integrity client actively protects against reorgs:

```python
canonical = w3.eth.get_block(receipt["blockNumber"])
if canonical["hash"] != receipt["blockHash"]:
    return ConfirmationResult(AnchorStatus.REORGED, transaction_hash)
```

### Operational Procedure for Reorgs:
1. When `REORGED` is reported, the batch status is updated to `REORGED`.
2. The worker inspects the new canonical chain:
   * If the transaction was included in the new canonical chain under a different block, update the `block_number` and `block_hash` once it reaches `confirmations_required`.
   * If the transaction was dropped from the mempool and not mined within 20 blocks, reset the batch to `CREATED` and re-submit under a new batch ID.

---

## 6. Independent Public Verification

Third-party election observers, journalists, and voters can independently verify any published report without trusting our servers:

### Verification Command
```bash
python -m integrity.verify manifest.json proof_package.json --rpc https://sepolia.infura.io/v3/YOUR-KEY
```

### Offline Verification (Cryptographic Check)
```bash
python -m integrity.verify manifest.json proof_package.json --offline
```

### Verification Criteria
1. **RFC 8785 Canonicalisation**: Recomputed `report_hash` matches `proof_package.report_hash`.
2. **Merkle Inclusion Proof**: `proof_package.proof` verifies `leaf_hash` into `merkle_root`.
3. **On-Chain Anchor**: `merkle_root` and `leaf_count` match contract storage on-chain.
4. **Depth**: The anchoring transaction is confirmed in a canonical block at least `confirmations_required` deep.
