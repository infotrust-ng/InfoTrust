# blockchain/

Integrity layer for the Electoral Information Platform: JCS canonicalisation,
domain-separated SHA-256, Merkle batching and proofs, a small Solidity anchor
contract, and a web3 anchoring client. It proves a report version matches an
anchored fingerprint. It does not prove a report is true.

See `docs/INTEGRITY_CONTRACT.md` for the agreement with the backend.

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

Deploy (testnet only):

```bash
export ADMIN_ADDRESS=0x...  ANCHOR_ADDRESS=0x...  RPC_URL=...
forge script script/Deploy.s.sol --rpc-url $RPC_URL --broadcast --private-key $DEPLOYER_PRIVATE_KEY
```

Never commit keys. The deploy script refuses chain id 1.

## Layout

```
integrity/   canonical.py hashing.py merkle.py proof.py anchor.py vectors/
contracts/   src/ test/ script/ foundry.toml
tests/       test_integrity.py test_anchor_e2e.py
scripts/     make_vectors.py
docs/        INTEGRITY_CONTRACT.md
```
