# Blockchain Integrity Operations & Key Management Guide

**Status**: ACTIVE
**Audience**: Blockchain Engineers, DevOps, Election Observers
**Target Contract**: `ReportIntegrityAnchor.sol` on Arbitrum One (`42161`, `0xfa0adCE32c62862027E6eac315C49fB46e7E2899`) and Arbitrum Sepolia (`421614`)
**Reference**: [`Docs/BLOCKCHAIN.md`](../../Docs/BLOCKCHAIN.md), [`INTEGRITY_CONTRACT.md`](INTEGRITY_CONTRACT.md)

## 1. Implemented controls and non-goals

Implemented in this package:

- RFC 8785 canonicalisation, domain-separated SHA-256, Merkle proofs and strict proof-shape validation.
- A Solidity contract with `DEFAULT_ADMIN_ROLE` and `ANCHOR_ROLE`, a pinned `0.8.24` pragma, and rejection of zero batch id, zero root, zero leaf count and zero schema hash.
- Single-RPC connection checks, receipt-status checks, confirmation-depth checks and canonical-block hash comparison for reorg detection.
- Chain allowlisting: 42161 (Arbitrum One) and 421614 (Arbitrum Sepolia) for deployment/live work; 31337 only with explicit local-test opt-in.
- Signer configuration from an injected environment variable or an encrypted keystore path. No private-key CLI argument exists in the deployment scripts or Foundry usage.
- Redaction of RPC URLs, embedded credentials and exception details in script and CLI output.

Not implemented in this package:

- Prometheus metrics, relayer-balance alerts, dashboards and on-call automation.
- RPC fallback pools, retry queues or exponential backoff.
- Automatic re-broadcast after a reorg, or automatic role rotation.
- Mainnet deployment support or any claim of mainnet finality.

## 2. Key management and role separation

| Role | Authority | Configuration |
|---|---|---|
| Deployer | Deploys the contract; no ongoing authority | `DEPLOYER_PRIVATE_KEY` from a secret manager, or `DEPLOYER_KEYSTORE_PATH` with interactive password |
| Administrator | Grants/revokes `ANCHOR_ROLE` | `ADMIN_ADDRESS`, preferably a multisig |
| Relayer | Calls `anchorRoot` | `ANCHOR_PRIVATE_KEY` from a secret manager, or `ANCHOR_KEYSTORE_PATH`; address must match `ANCHOR_ADDRESS` |

Rules:

- No key material is accepted in argv. Keystore passwords are prompted for, not logged.
- `.env` files are untracked; `.env.example` contains names only.
- Real testnet runs require explicit, distinct deployer, admin and relayer addresses. The scripts do not silently reuse the deployer address.
- Local mode (`--local` for `deploy_testnet.py`, `LOCAL_DEPLOYMENT=true` for Foundry) is the only mode that permits chain 31337 and may reuse addresses for disposable local tests.
- The live-anchor script requires `ALLOW_LIVE_ANCHOR=1`, an explicitly configured contract address and on-chain `ANCHOR_ROLE` membership for the signer.

## 3. Signer rotation runbook

1. Generate a new relayer key in the secret manager or keystore; do not paste it into chat, tickets or tracked files.
2. Fund the new relayer address with native testnet gas.
3. As administrator, grant `ANCHOR_ROLE` to the new address.
4. Update the relayer secret/keystore reference used by the worker and restart it.
5. Confirm at least one successful anchor from the new signer, then revoke `ANCHOR_ROLE` from the old address.
6. Rotate any RPC credential that was exposed in shell history or logs; URLs and keys are redacted from program output but shell history is outside this package.

Administrator rotation follows the same sequence with `DEFAULT_ADMIN_ROLE`; use a multisig where available.

## 4. Monitoring and relayer balance

Monitoring is **not implemented** by this repository: there are no Prometheus metrics, balance gauges, alert thresholds or automated top-ups. Operators must observe relayer balance, RPC availability and transaction outcomes with external tooling. The code exposes statuses (`SUBMITTED`, `CONFIRMED`, `FAILED`, `REORGED`, `RETRY_PENDING`) that a separate worker may export, but no exporter or alert rule is included here.

## 5. RPC reliability and redaction

A single endpoint is read from `BLOCKCHAIN_RPC_URL`. Hosts must be allowlisted by `BLOCKCHAIN_RPC_HOST_ALLOWLIST` or default to the approved public Arbitrum Sepolia host. URLs containing userinfo or key-like query parameters are rejected. Non-local endpoints must use HTTPS; local mode restricts RPC to loopback.

There is **no fallback RPC and no exponential backoff** in this package. Connection failures return `CHAIN_UNAVAILABLE` or `RETRY_PENDING` to the caller. Deployments and live submissions are operator-run commands; they do not queue retries. RPC URLs, API keys and exception messages are never printed.

## 6. Reorganisation response

`AnchorClient.check` and `AnchorClient.lookup` compare the receipt/event block hash with the current canonical block. A mismatch is reported as `REORGED` or as non-confirmed evidence; the verifier then returns `ANCHOR_PENDING` or `INVALID_ANCHOR_METADATA`. Automatic re-submission after a reorg is **not implemented** and must be performed by an operator or a separate backend worker.

## 7. Independent public verification

```bash
python -m integrity.verify manifest.json proof_package.json --rpc "$BLOCKCHAIN_RPC_URL"
python -m integrity.verify manifest.json proof_package.json --offline
```

Use `--allow-local-chain` only for isolated chain 31337 tests.

| Outcome | Exit code | Meaning |
|---|---:|---|
| `VERIFIED` | 0 | Root and leaf count came from a successful, canonical, sufficiently confirmed on-chain anchor; package transaction metadata matched the observed receipt |
| `OFFLINE_CONSISTENT` | 5 | Internal hashes and proof are consistent; `verified=false`; no chain claim was accepted |
| `INVALID_MANIFEST`, `HASH_MISMATCH`, `INVALID_MERKLE_PROOF`, `INVALID_ANCHOR_METADATA`, `UNSUPPORTED_VERSION` | 1 | Invalid or mismatched data |
| `ANCHOR_NOT_FOUND`, `ANCHOR_PENDING` | 2 | Anchor absent or not deep enough |
| `CHAIN_UNAVAILABLE` | 3 | RPC setup/connection failed |
| Usage/file error | 4 | CLI misuse or unreadable input |

Offline verification rejects packages that carry transaction, block, chain or contract claims: those claims cannot be checked without chain access and are never treated as proof.
