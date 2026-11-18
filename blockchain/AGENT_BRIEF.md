# Agent brief: blockchain workstream (next steps)

Phases 1 to 4 of Docs/BLOCKCHAIN.md are implemented in this folder and tested
(55 Python tests including a local anvil chain, 12 Foundry tests).
Do not rewrite them. Your job is integration and the remaining phases.

## Rules
- Work only inside `blockchain/` unless a step says otherwise. Do not edit other
  people's backend files except `backend/app/integrations/blockchain/adapter.py`
  and only after step 1 is reported.
- Never commit private keys, `.env`, `contracts/lib`, `contracts/out`, `contracts/cache`.
- Never claim blockchain proves truth. No tokens, no mainnet.
- Use a feature branch `feat/blockchain-integrity`. Do not push to main.

## Step 1: compare with existing backend (report only, change nothing)
Read `backend/app/services/integrity.py`, `backend/tests/unit/test_canonical_hash.py`,
`backend/app/services/report_publication.py`, `backend/app/integrations/blockchain/adapter.py`.
Report: how the backend currently canonicalises and hashes, what it stores in
`report_versions`, and what the adapter stub expects. List every difference from
`blockchain/docs/INTEGRITY_CONTRACT.md` (JCS, NFC, domain separator, manifest vs
full payload, event fields). Stop and summarise.

## Step 2: adapter proposal
Draft (do not apply) a patch for the adapter so it calls
`integrity.report_hash`, `build_batch`, `AnchorClient`. Include how the backend
should order batch leaves and where `proof` JSONB is stored.

## Step 3: remaining phases
- Batching worker design (max leaves, max wait) as a short doc, values OPEN.
- Testnet deploy script run once the team picks a network.
- Independent verifier CLI: `python -m integrity.verify manifest.json package.json --rpc URL`
  using `AnchorClient.lookup` (new file, with tests).
- Cost and gas measurement script for batch sizes 1, 10, 100.
- Operations doc: key management, signer rotation, monitoring.

## Definition of done
Changing one character of a published manifest makes verification fail, shown
by an automated test and the CLI.
