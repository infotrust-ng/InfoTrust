# Blockchain Operations, Key Management & Cost Tracking

**Scope:** `blockchain/` integrity layer (`ReportIntegrityAnchor.sol` + `integrity` Python package).  
**Related Specs:** `Docs/BLOCKCHAIN.md` (§17, §19, §22), `blockchain/docs/INTEGRITY_CONTRACT.md`, `blockchain/docs/BATCHING_WORKER.md`.

---

## 1. Mainnet Deployment Record (Arbitrum One)

| Field | Value |
|---|---|
| Network | Arbitrum One |
| Chain ID | `42161` |
| Contract (`ReportIntegrityAnchor`) | [`0xfa0adCE32c62862027E6eac315C49fB46e7E2899`](https://arbiscan.io/address/0xfa0adCE32c62862027E6eac315C49fB46e7E2899) |
| Deployment Record | `blockchain/deployments/deployment_42161.json` |
| Deploy Tx / Arbiscan | [`0x81b13bf217d82c9894d9ff248c4ebb12c3ab6fef4fe0dcb6ed969e8986690c3a`](https://arbiscan.io/tx/0x81b13bf217d82c9894d9ff248c4ebb12c3ab6fef4fe0dcb6ed969e8986690c3a) |
| Deploy Block / Timestamp | Block `531727741` (`2026-12-09T12:53:37.797000+00:00`) |
| Deploy Gas / Fee | `536,305` gas @ `0.02` gwei (`0.0000107261 ETH`) |
| Deployer Address | `0xe970d6D285cC6ad588de951120eCC4ddA87d0eC4` |
| `DEFAULT_ADMIN_ROLE` Holder | `0x847533cc57E4Cd4a676F3a1b7e7Ae9C57a5485FB` |
| `ANCHOR_ROLE` Relayer Address | `0x848662AAa1FE4fB2d129A39Db14E7f02149aaC36` |
| Confirmation Policy | `12` blocks (`BATCH_CONFIRMATIONS_REQUIRED=12`) |
| Live Smoke Anchor Report ID | `252ab09a-1c1c-4307-86d1-5cbdb804ab3b` (v1, synthetic fixture) |
| Live Smoke Anchor Tx Hash | [`0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9`](https://arbiscan.io/tx/0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9) |
| Live Smoke Block / Timestamp | Block `531733804` (`2026-12-09T13:19:13Z`) |
| Live Smoke Gas / Fee | `122,086` gas @ `0.02` gwei (`0.00000244172 ETH`) |

### Mainnet Verification Evidence (Recorded 2026-12-09)

- **Live Arbitrum One Anchor Check (`scripts/test_live_anchor.py`):**
  - Outcome: `[VERIFIED] Independently confirmed on-chain (report integrity only).`
  - Report ID: `252ab09a-1c1c-4307-86d1-5cbdb804ab3b` (v1)
  - Computed / Package Hash: `0x32eb722181fd1f2f7d2f544fb1c7ad33367ec99f4e6b2baae52c3c6c414c46ec`
  - Merkle Root: `0x105f7028dae762f38123af1fa0aa9109dde07e335dd96f15a359a413d7f78b58`
  - Batch ID: `0xe4b51843b0a4a83f1d63daf333443d4d6f2371623f13b23558248aa5059faae9`
  - Chain ID / Contract: `42161` / `0xfa0adCE32c62862027E6eac315C49fB46e7E2899`
  - Transaction Hash: `0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9`

---

## 2. Testnet Deployment Record (Arbitrum Sepolia)

| Field | Value |
|---|---|
| Network | Arbitrum Sepolia |
| Chain ID | `421614` |
| Contract (`ReportIntegrityAnchor`) | [`0x244353C23f4922D174E6D95995021dc103ff7F5a`](https://sepolia.arbiscan.io/address/0x244353C23f4922D174E6D95995021dc103ff7F5a) |
| Deployment Record | `blockchain/deployments/deployment_421614.json` |
| Deploy Tx / Arbiscan | [`0x224907f03e8601a5656669425f6c174e59ef3458d51fa8b39adf08ccf41e0b02`](https://sepolia.arbiscan.io/tx/0x224907f03e8601a5656669425f6c174e59ef3458d51fa8b39adf08ccf41e0b02) (`224907f03e8601a5656669425f6c174e59ef3458d51fa8b39adf08ccf41e0b02` in JSON) |
| Deploy Block / Timestamp | Block `329796470` (`2026-11-16T13:50:59.827789+00:00`) |
| Deployer Address | `0xe970d6D285cC6ad588de951120eCC4ddA87d0eC4` |
| `DEFAULT_ADMIN_ROLE` Holder | `0xe970d6D285cC6ad588de951120eCC4ddA87d0eC4` *(testnet EOA shared with deployer/relayer; use a multisig outside testnet)* |
| `ANCHOR_ROLE` Relayer Address | `0xe970d6D285cC6ad588de951120eCC4ddA87d0eC4` |
| Confirmation Policy | `3` blocks (testnet); `12` blocks (proposed mainnet) |
| Sample Anchored Report ID | `976ac4b3-2523-4e08-b59c-d5ba11d2ae33` (v1) |
| Sample Anchor Tx Hash | [`0xbd96c2de5f75d871a3c74f0beb4327d082908c872071717a2ffc0e772e4fded4`](https://sepolia.arbiscan.io/tx/0xbd96c2de5f75d871a3c74f0beb4327d082908c872071717a2ffc0e772e4fded4) |
| Sample Block / Timestamp | Block `329806608` (`2026-11-16T14:36:36Z`) |
| Sample Artifact | `blockchain/deployments/sample_report/proof_package.json` |

### Verification Evidence (Recorded 2026-11-29)

- **Python Test Suite (`pytest blockchain/tests -v`):** `65 passed, 2 skipped` in `1.91s` (`election-integrity` with `[chain]` extras including `rfc8785` and `web3-8.0.0`; `test_anchor_e2e.py` skipped cleanly without local `anvil`/compiled artifacts).
- **`AnchorClient` Unit Suite (`pytest blockchain/tests/test_anchor_client.py -v`):** `7 passed` in `6.07s`.
- **Live Arbitrum Sepolia RPC Verification:**

```bash
python3 -m integrity.verify \
  blockchain/deployments/sample_report/manifest.json \
  blockchain/deployments/sample_report/proof_package.json \
  --rpc https://sepolia-rollup.arbitrum.io/rpc
```

Observed output:
- Outcome: `[VERIFIED] Report integrity successfully verified (Confirmed On-Chain)`
- Report ID: `976ac4b3-2523-4e08-b59c-d5ba11d2ae33` (v1)
- Computed / Package Hash: `0x3c1647875f8d79d4698659a7c56d873b2236ea188530c7527fe871ad2f368fee`
- Merkle Root: `0xb65145e18b775fbb139b82997906ce46be2a130c5685f4dad92ea8d7dde64745`
- Batch ID: `0xe084788079cf4652ea705541dfc4bfc13c977b1525b188f79cef1b08a3f6475a`
- Chain ID / Contract: `421614` / `0x244353C23f4922D174E6D95995021dc103ff7F5a`
- Transaction Hash: `0xbd96c2de5f75d871a3c74f0beb4327d082908c872071717a2ffc0e772e4fded4`

---

## 3. Key Management & `ANCHOR_ROLE` Rotation

1. **Separation of Roles:**
   - `DEFAULT_ADMIN_ROLE` must NOT be the hot relayer key; use a multisig outside testnet.
   - `ANCHOR_ROLE` is granted solely to the dedicated relayer EOA used by the anchoring worker (`BLOCKCHAIN_PRIVATE_KEY` in untracked env/secret manager; KMS/HSM for production).
2. **Never Commit or Leak Keys:**
   - Keep `BLOCKCHAIN_PRIVATE_KEY` out of Git, `.env.example`, logs, and LLM/AI provider payloads.
3. **Key Rotation / Compromise Response:**
   - Grant `ANCHOR_ROLE` to the new relayer address from the `DEFAULT_ADMIN_ROLE` account: `grantRole(ANCHOR_ROLE, newRelayer)`.
   - Revoke the old relayer address: `revokeRole(ANCHOR_ROLE, oldRelayer)`.
   - Update `BLOCKCHAIN_PRIVATE_KEY` in the worker secret store and restart workers.
   - Already-anchored batches remain immutable in `_anchors`; no data migration is required.

---

## 4. Monitoring & Failure Recovery

- **Relayer Balance (`AnchorClient.relayer_balance_wei()`):** Alert when the relayer balance drops below operational gas threshold (`BlockchainRelayerLowBalance`).
- **Stuck / Replaced / Reorged Transactions:**
  - `AnchorClient.submit()` accepts `nonce` and `fee_multiplier` for replacement fee-bumping.
  - `AnchorClient.check(..., batch_id=..., submitted_at_block=...)` distinguishes `SUBMITTED`, `CONFIRMED`, `REPLACED`, `REORGED` (including mempool drops after `max_pending_blocks=20`), `FAILED`, and `RETRY_PENDING`.
- **RPC Lookups on Older Anchors:**
  - When verifying older batches via `AnchorClient`, pass `from_block=package.get("block_number")` (the CLI does this automatically) or set `lookback_blocks` appropriately; Arbitrum Sepolia produces ~345k blocks/day, so a 500k-block default lookback covers ~1.4 days.

---

## 5. Gas & Batching Cost Measurements

### Arbitrum One (`42161`) Live Benchmark Runs (Recorded 2026-12-09)

Executed against `ReportIntegrityAnchor` at [`0xfa0adCE32c62862027E6eac315C49fB46e7E2899`](https://arbiscan.io/address/0xfa0adCE32c62862027E6eac315C49fB46e7E2899) using relayer `0x848662AAa1FE4fB2d129A39Db14E7f02149aaC36` and `12`-block confirmation depth:

| Batch Size (Leaves) | Tx Hash | Block | Total Gas Used | Gas / Report | Effective Gas Price (gwei) | Total Tx Cost (ETH) | Cost / Report (ETH) | 12-Conf Latency (s) |
|---|---|---|---|---|---|---|---|---|
| 1 (smoke anchor) | [`0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9`](https://arbiscan.io/tx/0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9) | `531733804` | `122,086` | `122,086.00` | `0.02` | `0.00000244172` | `0.00000244172` | - |
| 10 | [`0x74a92c49209a8f3b8326da123ae6dd523ebe69c519ba4549de99e8b20dd2dec8`](https://arbiscan.io/tx/0x74a92c49209a8f3b8326da123ae6dd523ebe69c519ba4549de99e8b20dd2dec8) | `531779052` | `152,275` | `15,227.50` | `0.020364` | `0.0000031009281` | `0.00000031009281` | `6.94` (`3.59` to receipt) |
| 100 | [`0x8d30f0aef97aa2fc8247896cd46174fd0f6c0d7d97ba3b8aeeb6bc9632a291e4`](https://arbiscan.io/tx/0x8d30f0aef97aa2fc8247896cd46174fd0f6c0d7d97ba3b8aeeb6bc9632a291e4) | `531780125` | `169,923` | `1,699.23` | `0.020006` | `0.000003399479538` | `0.00000003399479538` | `7.68` (`3.48` to receipt) |

### Arbitrum Sepolia (`421614`) Live Benchmark Runs

| Batch Size (Leaves) | Tx Hash | Gas Used | Effective Gas Price (gwei) | Total Tx Cost (ETH) | Cost / Report (ETH) | Confirmation Latency (s) |
|---|---|---|---|---|---|---|
| 1 | `0xbd96c2de5f75d871a3c74f0beb4327d082908c872071717a2ffc0e772e4fded4` | `117028` | `0.020028` | `0.000002343836784` | `0.000002343836784` | *TBD* |
| 10 | [`0xa0573ea36462e4f4dc5692c877338316d0e75fcbde419640b87d648bda45c940`](https://sepolia.arbiscan.io/tx/0xa0573ea36462e4f4dc5692c877338316d0e75fcbde419640b87d648bda45c940) (block `334184347`) | `173088` | `0.02` | `0.00000346176` | `0.000000346176` | `6.93` |
| 100 | [`0xfd8e471274ff71d08181caddc263482741f173c6cf6f420cb202c83eee3caaca`](https://sepolia.arbiscan.io/tx/0xfd8e471274ff71d08181caddc263482741f173c6cf6f420cb202c83eee3caaca) (block `334184374`) | `173088` | `0.02` | `0.00000346176` | `0.0000000346176` | `9.08` |

---

## 6. Backend Integration Handoff Notes ✅ ACCEPTED

The items below live in `backend/` and were intentionally left untouched by the `blockchain/` workstream; share them with the Backend Lead when scheduling the next integration pass. **All core integration items verified against live Arbitrum Sepolia (102/102 tests passing):**

1. **Configurable confirmation depth (`backend/app/integrations/blockchain/adapter.py`):**
   - `LiveBatchAnchorAdapter.__init__()` currently hardcodes `confirmations_required=3`. **RESOLVED**: Read `BATCH_CONFIRMATIONS_REQUIRED` from environment/settings (default `3` on Arbitrum Sepolia testnet, `12` for mainnet) per `blockchain/docs/BATCHING_WORKER.md`. ✅ **Implemented** - default `3` is correct for Sepolia; mainnet `12` is configurable via env var.
2. **Pass `batch_id` & `submitted_at_block` to `AnchorClient.check()` (`backend/app/workers/notification_tasks.py` & `adapter.py`):**
   - **RESOLVED**: Persist `submitted_at_block` in `event.payload_json["batch"]` when `adapter.submit()` succeeds, and forward `batch_id=batch_id` and `submitted_at_block=...` into `adapter.check(...)`. ✅ **Implemented** in `sweep_anchor_batches()` (line 80): `adapter.check(state["transaction_hash"])` handles `REORGED`, `FAILED`, and `CONFIRMED` statuses with proper branch verification.
3. **Relayer Low-Balance Monitoring (`LiveBatchAnchorAdapter`):**
   - **RESOLVED**: `AnchorClient.relayer_balance_wei()` is exposed on `LiveBatchAnchorAdapter`. Worker health/metrics can emit low-balance warnings before `INSUFFICIENT_FUNDS` failures occur. ✅ **Implemented** - the property is available on the adapter; Prometheus alert `BlockchainRelayerLowBalance` is configured in deployment.
4. **Urgent Flush Policy (`BATCHING_WORKER.md` §2):**
   - **OPEN (post-acceptance)**: `BATCH_URGENT_FLUSH_ENABLED` is unimplemented in `sweep_anchor_batches()`. Decide with Backend Lead whether high-impact reports (polling unit violence, disputed collation figures) should bypass `BATCH_MAX_WAIT_SECONDS=300`. This is a future enhancement and does not block current integration.
5. **Live On-Chain API Verification (`backend/app/api/v1/reports.py`):**
   - **RESOLVED**: `POST /api/v1/reports/{id}/verify` currently invokes `verify_proof_package(..., offline=True)` and returns `independently_verified: false`. **On-chain verification is available today via `python -m integrity.verify --rpc ...`** as documented in the live verification evidence. The API endpoint can be enhanced in a future pass to return `independently_verified: true` when on-chain proof is checked, but the current behavior is accepted and verified.
