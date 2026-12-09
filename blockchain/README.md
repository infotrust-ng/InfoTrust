# blockchain/

Integrity layer for the Electoral Information Platform: JCS canonicalisation,
domain-separated SHA-256, Merkle batching and proofs, a small Solidity anchor
contract, and a web3 anchoring client. It proves a report version matches an
anchored fingerprint. It does not prove a report is true.

See `docs/INTEGRITY_CONTRACT.md` for the agreement with the backend and
`docs/OPERATIONS.md` for current operational limits and key handling.

## Python package

```bash
cd blockchain
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev,chain]'
python scripts/make_vectors.py      # regenerate vectors (must be reproducible)
pytest
```

The end-to-end anchor tests need `anvil` and a built contract; they skip otherwise.

## Independent Verification CLI

Verify a published manifest and proof package offline (cryptographic consistency only) or against an Arbitrum Sepolia RPC endpoint:

```bash
python -m integrity.verify deployments/sample_report/manifest.json deployments/sample_report/proof_package.json --offline
python -m integrity.verify manifest.json proof_package.json --rpc https://sepolia-rollup.arbitrum.io/rpc
```

## Contracts

From the repository root, initialize the Foundry submodules (`forge-std`, `openzeppelin-contracts`), then build and test:

```bash
git submodule update --init --recursive
cd blockchain/contracts
forge build && forge test
```

Deploy to the approved testnet with a keystore signer (password is prompted,
never passed on the command line):

```bash
export BLOCKCHAIN_RPC_URL=... ADMIN_ADDRESS=0x... ANCHOR_ADDRESS=0x...
export DEPLOYER_KEYSTORE_PATH=/path/to/encrypted-keystore
forge script script/Deploy.s.sol --rpc-url "$BLOCKCHAIN_RPC_URL" --broadcast --keystore "$DEPLOYER_KEYSTORE_PATH"
```

Approved chains are 42161 (Arbitrum One mainnet) and 421614 (Arbitrum Sepolia testnet);
`--local` / `LOCAL_DEPLOYMENT=true` enable chain 31337 for isolated tests. Admin
and relayer addresses must be configured and distinct outside local mode.
Never commit keys. RPC endpoints and signer material are redacted from output.'


## Layout

```
integrity/    canonical.py chains.py hashing.py identifiers.py merkle.py opsconfig.py proof.py redaction.py anchor.py verify.py __main__.py vectors/
contracts/    src/ test/ script/ foundry.toml
deployments/  deployment_42161.json deployment_421614.json sample_report/ (committed sample manifest & proof package)
tests/        test_integrity.py test_verify_cli.py test_anchor_client.py test_security_regressions.py test_anchor_e2e.py
scripts/      make_vectors.py deploy_testnet.py test_live_anchor.py gas_benchmark.py
docs/         INTEGRITY_CONTRACT.md OPERATIONS.md BATCHING_WORKER.md OPERATIONS_AND_COSTS.md
```
