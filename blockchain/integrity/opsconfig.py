"""Operator configuration helpers for deployment and live-anchor scripts."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from .chains import (
    LOCAL_ANVIL_CHAIN_ID,
    default_confirmations_for_chain,
    is_approved_chain_id,
)
from .identifiers import IdentifierError, normalize_transaction_hash, validate_address
from .redaction import redact_exception, redact_url, url_has_embedded_credentials

_DEFAULT_RPC_HOSTS = frozenset({"arb1.arbitrum.io", "sepolia-rollup.arbitrum.io"})
_LOCAL_RPC_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")


class ConfigError(ValueError):
    pass


def load_env_file(filepath: Path) -> None:
    if not filepath.exists():
        return
    for line in filepath.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def rpc_host_allowlist() -> frozenset[str]:
    raw = os.getenv("BLOCKCHAIN_RPC_HOST_ALLOWLIST", "")
    hosts = frozenset(item.strip().lower() for item in raw.split(",") if item.strip())
    if not hosts:
        return _DEFAULT_RPC_HOSTS
    for host in hosts:
        if not _HOST_RE.fullmatch(host):
            raise ConfigError("BLOCKCHAIN_RPC_HOST_ALLOWLIST contains an invalid host")
    return hosts


def require_allowed_chain(chain_id: object, *, local: bool = False) -> int:
    """Validate that chain_id matches either local Anvil or an approved Arbitrum network."""
    if local:
        if type(chain_id) is not int or chain_id != LOCAL_ANVIL_CHAIN_ID:
            raise ConfigError(f"chain id {chain_id!r} is not the approved local chain")
        return chain_id
    if not is_approved_chain_id(chain_id, allow_local=False):
        raise ConfigError(f"chain id {chain_id!r} is not an approved deployment chain")
    return int(chain_id)


def resolve_confirmations_required(
    chain_id: object,
    explicit: int | str | None = None,
) -> int:
    """Resolve confirmation depth from explicit/env override or chain default."""
    raw: int | str | None = explicit
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        for env_name in (
            "ANCHOR_CONFIRMATIONS_REQUIRED",
            "BLOCKCHAIN_CONFIRMATIONS_REQUIRED",
            "BATCH_CONFIRMATIONS_REQUIRED",
        ):
            env_val = os.getenv(env_name)
            if env_val is not None and env_val.strip():
                raw = env_val.strip()
                break
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        default = default_confirmations_for_chain(chain_id)
        if default is None:
            raise ConfigError(f"chain id {chain_id!r} is not an approved chain")
        return default
    if isinstance(raw, bool):
        raise ConfigError("confirmations_required must be a positive integer")
    try:
        value = int(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise ConfigError("confirmations_required must be a positive integer") from None
    if type(value) is not int or value < 1:
        raise ConfigError("confirmations_required must be a positive integer")
    return value


def validate_rpc_url(
    url: object,
    *,
    allow_local: bool = False,
    allowed_hosts: frozenset[str] | None = None,
) -> str:
    if not isinstance(url, str) or not url:
        raise ConfigError("RPC URL is required")
    if url_has_embedded_credentials(url):
        raise ConfigError("RPC URL must not embed credentials or API keys")
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
    except ValueError:
        raise ConfigError("RPC URL is invalid") from None
    if not host:
        raise ConfigError("RPC URL host is required")
    if allow_local:
        if host not in _LOCAL_RPC_HOSTS:
            raise ConfigError("Local RPC host is not a loopback address")
        if parsed.scheme not in {"http", "https"}:
            raise ConfigError("Local RPC URL scheme is invalid")
        return url
    if parsed.scheme != "https":
        raise ConfigError("RPC URL must use https")
    permitted = rpc_host_allowlist() if allowed_hosts is None else allowed_hosts
    if host not in permitted:
        raise ConfigError("RPC host is not allowlisted")
    return url


def checksum_address(value: object, label: str) -> str:
    try:
        normalised = validate_address(value)
    except IdentifierError:
        raise ConfigError(f"{label} is not a valid EVM address") from None
    try:
        from web3 import Web3

        return Web3.to_checksum_address(normalised)
    except Exception:
        raise ConfigError(f"{label} is not a valid EVM address") from None


def normalise_tx_hash(value: object, label: str = "transaction hash") -> str:
    try:
        return normalize_transaction_hash(value)
    except IdentifierError:
        raise ConfigError(f"{label} is not 32 bytes of hex") from None


def resolve_signer(
    *,
    private_key: str | None,
    keystore_path: str | None,
    password: str | None = None,
    prompt: bool = True,
) -> tuple[object, str]:
    from eth_account import Account

    if keystore_path:
        path = Path(keystore_path).expanduser()
        if not path.is_file():
            raise ConfigError("Keystore file not found")
        if password is None:
            if not prompt:
                raise ConfigError("Keystore password is required")
            import getpass

            password = getpass.getpass("Keystore password: ")
        try:
            with path.open("r", encoding="utf-8") as keystore_file:
                encrypted = json.load(keystore_file)
            return Account.from_key(Account.decrypt(encrypted, password)), "keystore"
        except Exception as exc:
            raise ConfigError(f"Keystore could not be opened ({redact_exception(exc)})") from None
    if private_key:
        try:
            return Account.from_key(private_key), "environment"
        except Exception as exc:
            raise ConfigError(f"Signer configuration is invalid ({redact_exception(exc)})") from None
    raise ConfigError("No signer configured: set a keystore path or an injected private-key environment variable")


def describe_endpoint(url: object) -> str:
    return redact_url(url)
