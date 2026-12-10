"""Arbitrum One anchoring configuration defaults and overrides."""

from app.core.config import Settings

_ENV_KEYS = (
    "BLOCKCHAIN_RPC_URL",
    "BLOCKCHAIN_CHAIN_ID",
    "BLOCKCHAIN_CONTRACT_ADDRESS",
    "BATCH_CONFIRMATIONS_REQUIRED",
)


def _clean_settings(monkeypatch) -> Settings:
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    return Settings(_env_file=None)


def test_arbitrum_one_anchoring_defaults(monkeypatch):
    settings = _clean_settings(monkeypatch)
    assert settings.blockchain_chain_id == 42161
    assert settings.blockchain_contract_address == "0xfa0adCE32c62862027E6eac315C49fB46e7E2899"
    assert settings.batch_confirmations_required == 12
    assert settings.blockchain_rpc_url.startswith("https://")


def test_batch_confirmations_override(monkeypatch):
    _clean_settings(monkeypatch)
    monkeypatch.setenv("BATCH_CONFIRMATIONS_REQUIRED", "7")
    assert Settings(_env_file=None).batch_confirmations_required == 7
