from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest
from eth_account import Account

from integrity import (
    ManifestError,
    Outcome,
    build_batch,
    build_proof_package,
    canonicalise,
    report_hash,
    verify_proof_package,
)
from integrity.chains import (
    ARBITRUM_ONE_CHAIN_ID,
    ARBITRUM_SEPOLIA_CHAIN_ID,
    LOCAL_ANVIL_CHAIN_ID,
    chain_label,
    is_approved_chain_id,
)
from integrity.identifiers import IdentifierError, normalize_transaction_hash
from integrity.merkle import expected_directions
from integrity.opsconfig import (
    ConfigError,
    require_allowed_chain,
    resolve_confirmations_required,
    resolve_signer,
    rpc_host_allowlist,
    validate_rpc_url,
)
from integrity.redaction import redact_url
from integrity.verify import (
    exit_code_for_outcome,
    format_text_output,
    verify_manifest_and_package,
)

ROOT = Path(__file__).resolve().parent.parent
CHAIN_ID = 421614
CONTRACT = "0x" + "11" * 20
TX_HASH = "0x" + "22" * 32
BLOCK_HASH = "0x" + "33" * 32


def manifest(n: int = 1) -> dict:
    return {
        "schema_version": "1.0",
        "report_id": f"00000000-0000-4000-8000-{n:012d}",
        "report_version": 1,
        "status": "PUBLISHED",
        "classification": "SUPPORTED",
        "claim": f"Synthetic claim {n}",
        "summary": "Synthetic fixture",
        "evidence_references": [],
        "review": {"decision": "APPROVED", "reviewed_at": "2026-11-12T10:00:00Z"},
        "published_at": "2026-11-12T10:15:00Z",
    }


def fixture(n: int = 3, idx: int = 1, metadata: bool = True):
    manifests = [manifest(i) for i in range(1, n + 1)]
    batch = build_batch([report_hash(m) for m in manifests])
    kwargs = {}
    if metadata:
        kwargs = {
            "chain_id": CHAIN_ID,
            "contract_address": CONTRACT,
            "transaction_hash": TX_HASH,
            "block_number": 10,
            "block_hash": BLOCK_HASH,
            "confirmation_status": "CONFIRMED",
            "confirmations": 3,
        }
    pkg = build_proof_package(
        manifest=manifests[idx], batch=batch, leaf_index=idx, **kwargs
    )
    return manifests[idx], batch, pkg


def trusted_anchor(batch, *, confirmed: bool = True) -> dict:
    return {
        "merkle_root": batch.merkle_root,
        "leaf_count": batch.leaf_count,
        "confirmed": confirmed,
        "chain_id": CHAIN_ID,
        "contract_address": CONTRACT,
        "transaction_hash": TX_HASH,
        "block_number": 10,
        "block_hash": BLOCK_HASH,
        "confirmations": 3 if confirmed else 1,
        "receipt_status": 1,
        "reorged": False,
    }


def lookup(batch, *, confirmed: bool = True):
    return lambda *_: trusted_anchor(batch, confirmed=confirmed)


def load_script(name: str):
    path = ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(f"_script_{name[:-3]}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_offline_consistency_is_not_verified():
    m, _, metadata_free = fixture(metadata=False)
    result = verify_manifest_and_package(m, metadata_free, offline=True)
    assert result.outcome is Outcome.OFFLINE_CONSISTENT
    assert result.to_dict()["verified"] is False
    assert result.to_dict()["independently_verified"] is False
    assert result.to_dict()["offline_consistent"] is True
    assert exit_code_for_outcome(result.outcome) == 5
    output = format_text_output(result)
    assert "[OFFLINE CONSISTENT]" in output
    assert "NOT independently verified" in output
    assert "[VERIFIED]" not in output


def test_offline_rejects_every_transaction_metadata_field():
    m, _, package = fixture()
    result = verify_manifest_and_package(m, package, offline=True)
    assert result.outcome is Outcome.INVALID_ANCHOR_METADATA
    assert result.to_dict()["verified"] is False
    for field in (
        "transaction_hash",
        "block_number",
        "block_hash",
        "chain_id",
        "contract_address",
        "confirmation_status",
        "confirmed_at",
        "confirmations",
    ):
        reduced = copy.deepcopy(package)
        reduced.pop(field, None)
        if field == "confirmed_at":
            reduced["confirmed_at"] = "2026-11-12T10:20:00Z"
            outcome = verify_manifest_and_package(m, reduced, offline=True).outcome
            assert outcome is Outcome.INVALID_ANCHOR_METADATA
            continue
        outcome = verify_manifest_and_package(m, reduced, offline=True).outcome
        assert outcome is not Outcome.OFFLINE_CONSISTENT


@pytest.mark.parametrize(
    "field,value",
    [
        ("transaction_hash", "0x" + "ff" * 32),
        ("block_number", 11),
        ("block_hash", "0x" + "ee" * 32),
        ("chain_id", 421615),
        ("contract_address", "0x" + "99" * 20),
        ("confirmations", 99),
        ("confirmation_status", "PENDING"),
        ("receipt_status", 0),
    ],
)
def test_forged_metadata_fields_fail(field, value):
    m, batch, package = fixture()
    anchor = trusted_anchor(batch)
    if field == "receipt_status":
        anchor[field] = value
        forged = package
    else:
        forged = dict(package, **{field: value})
    outcome = verify_proof_package(m, forged, lambda *_: anchor)
    assert outcome is not Outcome.VERIFIED


def test_forged_leaf_index_in_package_and_proof_fails():
    m, batch, package = fixture(n=8, idx=2)
    forged = copy.deepcopy(package)
    forged["leaf_index"] = 7
    forged["proof"]["leaf_index"] = 7
    forged["proof"]["directions"] = list(expected_directions(7, batch.leaf_count))
    outcome = verify_proof_package(m, forged, lookup(batch))
    assert outcome is Outcome.INVALID_MERKLE_PROOF


def test_chain_allowlist_is_fail_closed():
    assert ARBITRUM_ONE_CHAIN_ID == 42161
    assert ARBITRUM_SEPOLIA_CHAIN_ID == 421614
    assert LOCAL_ANVIL_CHAIN_ID == 31337
    assert is_approved_chain_id(CHAIN_ID)
    assert is_approved_chain_id(ARBITRUM_ONE_CHAIN_ID)
    assert chain_label(ARBITRUM_ONE_CHAIN_ID) == "Arbitrum One"
    assert chain_label(ARBITRUM_SEPOLIA_CHAIN_ID) == "Arbitrum Sepolia"
    assert chain_label(LOCAL_ANVIL_CHAIN_ID) == "Local Anvil"
    assert chain_label(1) == "unapproved chain"
    assert chain_label(True) == "unapproved chain"
    assert not is_approved_chain_id(31337)
    assert is_approved_chain_id(31337, allow_local=True)
    assert not is_approved_chain_id(1, allow_local=True)
    assert not is_approved_chain_id(True)
    m, batch, package = fixture()
    mainnet_package = dict(package, chain_id=ARBITRUM_ONE_CHAIN_ID)
    mainnet_anchor = dict(trusted_anchor(batch), chain_id=ARBITRUM_ONE_CHAIN_ID)
    assert (
        verify_proof_package(m, mainnet_package, lambda *_: mainnet_anchor)
        is Outcome.VERIFIED
    )
    local_package = dict(package, chain_id=31337)
    anchor = dict(trusted_anchor(batch), chain_id=31337)
    assert (
        verify_proof_package(m, local_package, lambda *_: anchor)
        is Outcome.INVALID_ANCHOR_METADATA
    )
    assert (
        verify_proof_package(
            m, local_package, lambda *_: anchor, allow_local_chain=True
        )
        is Outcome.VERIFIED
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(leaf_index=-1, proof=dict(p["proof"], leaf_index=-1)),
        lambda p: p.update(leaf_index=True, proof=dict(p["proof"], leaf_index=True)),
        lambda p: p.update(leaf_count=0, proof=dict(p["proof"], leaf_count=0)),
        lambda p: p.update(leaf_index=7, proof=dict(p["proof"], leaf_index=7)),
        lambda p: p["proof"]["directions"].pop(),
        lambda p: p["proof"]["directions"].__setitem__(0, "up"),
        lambda p: p["proof"]["siblings"].__setitem__(0, "not-hex"),
        lambda p: p["proof"].update(siblings="not-a-list"),
    ],
)
def test_proof_shape_is_strict(mutate):
    m, _, package = fixture(metadata=False)
    mutated = copy.deepcopy(package)
    mutate(mutated)
    outcome = verify_proof_package(m, mutated, offline=True)
    assert outcome is Outcome.INVALID_MERKLE_PROOF


@pytest.mark.parametrize(
    "timestamp",
    ["2026-13-01T00:00:00Z", "2026-02-30T00:00:00Z", "2026-01-01T24:00:00Z"],
)
def test_impossible_timestamps_rejected(timestamp):
    m = manifest()
    m["published_at"] = timestamp
    with pytest.raises(ManifestError):
        canonicalise(m)


def test_transaction_hash_normalisation_without_prefix():
    unprefixed = TX_HASH[2:].upper()
    assert normalize_transaction_hash(unprefixed) == TX_HASH
    with pytest.raises(IdentifierError):
        normalize_transaction_hash("0x1234")


def test_deploy_script_rejects_private_key_argv_and_role_defaults():
    deploy = load_script("deploy_testnet.py")
    options = [
        option
        for action in deploy.build_parser()._actions
        for option in action.option_strings
    ]
    assert "--private-key" not in options
    assert "--local" in options
    assert "--confirmations" in options
    assert deploy.require_allowed_chain(CHAIN_ID, local=False) == CHAIN_ID
    assert deploy.require_allowed_chain(ARBITRUM_ONE_CHAIN_ID, local=False) == ARBITRUM_ONE_CHAIN_ID
    assert deploy.require_allowed_chain(LOCAL_ANVIL_CHAIN_ID, local=True) == LOCAL_ANVIL_CHAIN_ID
    with pytest.raises(ConfigError):
        deploy.require_allowed_chain(1, local=False)
    with pytest.raises(ConfigError):
        deploy.require_allowed_chain(LOCAL_ANVIL_CHAIN_ID, local=False)
    with pytest.raises(ConfigError):
        deploy.require_allowed_chain(CHAIN_ID, local=True)
    with pytest.raises(ConfigError):
        deploy.require_allowed_chain(ARBITRUM_ONE_CHAIN_ID, local=True)
    deployer = "0x" + "11" * 20
    admin = "0x" + "22" * 20
    relayer = "0x" + "33" * 20
    assert deploy.resolve_role_addresses(None, None, deployer, local=True) == (
        deployer,
        deployer,
    )
    with pytest.raises(ConfigError):
        deploy.resolve_role_addresses(None, None, deployer, local=False)
    with pytest.raises(ConfigError):
        deploy.resolve_role_addresses(admin, admin, deployer, local=False)
    assert deploy.resolve_role_addresses(admin, relayer, deployer, local=False) == (
        admin,
        relayer,
    )


def test_signer_sources_are_environment_or_keystore(tmp_path):
    account = Account.create()
    signer, source = resolve_signer(
        private_key=account.key.hex(), keystore_path=None, prompt=False
    )
    assert source == "environment"
    assert signer.address.lower() == account.address.lower()
    with pytest.raises(ConfigError):
        resolve_signer(private_key=None, keystore_path=None, prompt=False)
    keystore = tmp_path / "signer.json"
    keystore.write_text(json.dumps(account.encrypt("test-password")), encoding="utf-8")
    signer, source = resolve_signer(
        private_key=None,
        keystore_path=str(keystore),
        password="test-password",
        prompt=False,
    )
    assert source == "keystore"
    assert signer.address.lower() == account.address.lower()


def test_rpc_validation_and_output_redaction(monkeypatch):
    monkeypatch.delenv("BLOCKCHAIN_RPC_HOST_ALLOWLIST", raising=False)
    assert rpc_host_allowlist() == frozenset({"arb1.arbitrum.io", "sepolia-rollup.arbitrum.io"})
    assert validate_rpc_url("https://sepolia-rollup.arbitrum.io/rpc")
    assert validate_rpc_url("https://arb1.arbitrum.io/rpc")
    with pytest.raises(ConfigError):
        validate_rpc_url("http://sepolia-rollup.arbitrum.io/rpc")
    with pytest.raises(ConfigError):
        validate_rpc_url("http://arb1.arbitrum.io/rpc")
    with pytest.raises(ConfigError):
        validate_rpc_url("https://sepolia-rollup.arbitrum.io/rpc?api_key=SECRET")
    with pytest.raises(ConfigError):
        validate_rpc_url("https://arb1.arbitrum.io/rpc?api_key=SECRET")
    with pytest.raises(ConfigError):
        validate_rpc_url("https://user:pass@arb1.arbitrum.io/rpc")
    with pytest.raises(ConfigError):
        validate_rpc_url("https://example.invalid/rpc")
    monkeypatch.setenv("BLOCKCHAIN_RPC_HOST_ALLOWLIST", "rpc.custom.example")
    assert validate_rpc_url("https://rpc.custom.example/v1")
    with pytest.raises(ConfigError):
        validate_rpc_url("https://arb1.arbitrum.io/rpc")
    monkeypatch.delenv("BLOCKCHAIN_RPC_HOST_ALLOWLIST", raising=False)
    secret_url = "https://sepolia-rollup.arbitrum.io/v3/VERYSECRET?key=ALSOSECRET"
    redacted = redact_url(secret_url)
    assert "VERYSECRET" not in redacted and "ALSOSECRET" not in redacted

    import web3

    class OfflineProvider:
        def __init__(self, url):
            self.url = url

    class OfflineWeb3:
        HTTPProvider = OfflineProvider

        def __init__(self, provider):
            self.provider = provider

        def is_connected(self):
            return False

    monkeypatch.setattr(web3, "Web3", OfflineWeb3)
    m, _, package = fixture()
    result = verify_manifest_and_package(m, package, rpc_url=secret_url)
    assert result.outcome is Outcome.CHAIN_UNAVAILABLE
    rendered = json.dumps(result.to_dict())
    assert "VERYSECRET" not in rendered and "ALSOSECRET" not in rendered


def test_live_script_has_no_hardcoded_contract_or_deployer_key():
    source = (ROOT / "scripts" / "test_live_anchor.py").read_text(encoding="utf-8")
    assert "0x244353C23f4922D174E6D95995021dc103ff7F5a" not in source
    assert "DEPLOYER_PRIVATE_KEY" not in source
    assert "ALLOW_LIVE_ANCHOR" in source

    live = load_script("test_live_anchor.py")
    options = [
        option
        for action in live.build_parser()._actions
        for option in action.option_strings
    ]
    assert "--local" in options
    assert "--confirmations" in options
    assert live.require_allowed_chain(ARBITRUM_ONE_CHAIN_ID, local=False) == ARBITRUM_ONE_CHAIN_ID
    assert live.require_allowed_chain(ARBITRUM_SEPOLIA_CHAIN_ID, local=False) == ARBITRUM_SEPOLIA_CHAIN_ID
    assert live.require_allowed_chain(LOCAL_ANVIL_CHAIN_ID, local=True) == LOCAL_ANVIL_CHAIN_ID
    with pytest.raises(ConfigError):
        live.require_allowed_chain(LOCAL_ANVIL_CHAIN_ID, local=False)


def test_confirmations_required_defaults_and_overrides(monkeypatch):
    for env_name in (
        "ANCHOR_CONFIRMATIONS_REQUIRED",
        "BLOCKCHAIN_CONFIRMATIONS_REQUIRED",
        "BATCH_CONFIRMATIONS_REQUIRED",
    ):
        monkeypatch.delenv(env_name, raising=False)

    assert resolve_confirmations_required(ARBITRUM_ONE_CHAIN_ID) == 12
    assert resolve_confirmations_required(ARBITRUM_SEPOLIA_CHAIN_ID) == 3
    assert resolve_confirmations_required(LOCAL_ANVIL_CHAIN_ID) == 3
    assert resolve_confirmations_required(ARBITRUM_ONE_CHAIN_ID, 6) == 6
    assert require_allowed_chain(ARBITRUM_ONE_CHAIN_ID, local=False) == ARBITRUM_ONE_CHAIN_ID

    monkeypatch.setenv("ANCHOR_CONFIRMATIONS_REQUIRED", "15")
    assert resolve_confirmations_required(ARBITRUM_SEPOLIA_CHAIN_ID) == 15
    assert resolve_confirmations_required(ARBITRUM_SEPOLIA_CHAIN_ID, 5) == 5

    for bad in (0, -1, True, "abc"):
        with pytest.raises(ConfigError):
            resolve_confirmations_required(ARBITRUM_ONE_CHAIN_ID, bad)
