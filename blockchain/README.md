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

## Contracts

```bash
cd blockchain/contracts
mkdir -p lib
git clone --depth 1 https://github.com/foundry-rs/forge-std lib/forge-std
git clone --depth 1 --branch v5.0.2 https://github.com/OpenZeppelin/openzeppelin-contracts lib/openzeppelin-contracts
forge build && forge test
```

Deploy to the approved testnet with a keystore signer (password is prompted,
never passed on the command line):

```bash
export BLOCKCHAIN_RPC_URL=... ADMIN_ADDRESS=0x... ANCHOR_ADDRESS=0x...
export DEPLOYER_KEYSTORE_PATH=/path/to/encrypted-keystore
forge script script/Deploy.s.sol --rpc-url "$BLOCKCHAIN_RPC_URL" --broadcast --keystore "$DEPLOYER_KEYSTORE_PATH"
```

The Foundry script and the Python deployment script only accept chain 421614;
`--local` / `LOCAL_DEPLOYMENT=true` enable chain 31337 for isolated tests. Admin
and relayer addresses must be configured and distinct outside local mode.
Never commit keys. RPC endpoints and signer material are redacted from output.

## Layout

```
integrity/   canonical.py hashing.py merkle.py proof.py anchor.py vectors/
contracts/   src/ test/ script/ foundry.toml
tests/       test_integrity.py test_anchor_e2e.py test_verify_cli.py
scripts/     make_vectors.py deploy_testnet.py test_live_anchor.py
docs/        INTEGRITY_CONTRACT.md OPERATIONS.md BATCHING_WORKER.md
```
