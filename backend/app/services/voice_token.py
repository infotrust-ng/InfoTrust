"""Gemini Live ephemeral tokens for the browser voice session.

The long-lived GEMINI_API_KEY never leaves this process. Each token is single use, must
open its session within a minute, expires after thirty minutes and is locked to the model,
voice, prompt and tool in ``voice_live_config.json``.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Protocol

logger = logging.getLogger(__name__)

NEW_SESSION_WINDOW = timedelta(minutes=1)
TOKEN_LIFETIME = timedelta(minutes=30)
RATE_WINDOW_SECONDS = 3600


@lru_cache
def live_session_config() -> dict[str, Any]:
    raw = json.loads((Path(__file__).with_name("voice_live_config.json")).read_text(encoding="utf-8"))
    raw.pop("_comment", None)
    return raw


class VoiceTokenError(Exception):
    """A failure the browser handles by falling back to the on-device Talk flow."""

    def __init__(self, code: str, status_code: int, retry_after: int | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.retry_after = retry_after


@dataclass(frozen=True)
class LiveToken:
    token: str
    model: str
    expires_at: datetime
    new_session_expires_at: datetime


class CounterStore(Protocol):
    def incr(self, name: str) -> int: ...
    def expire(self, name: str, time: int, nx: bool = ...) -> Any: ...
    def ttl(self, name: str) -> int: ...


class HourlyLimiter:
    """Fixed one-hour window per client, keyed by a hash so raw IPs are not stored."""

    def __init__(self, store: CounterStore, limit: int):
        self.store = store
        self.limit = limit

    def check(self, client_ip: str) -> None:
        digest = hashlib.sha256(client_ip.encode()).hexdigest()[:32]
        key = f"voice:token:{digest}"
        try:
            count = int(self.store.incr(key))
            if count == 1:
                self.store.expire(key, RATE_WINDOW_SECONDS)
            if count > self.limit:
                ttl = int(self.store.ttl(key))
                if ttl < 0:  # A lost EXPIRE must not lock a client out forever.
                    self.store.expire(key, RATE_WINDOW_SECONDS)
                    ttl = RATE_WINDOW_SECONDS
                raise VoiceTokenError("VOICE_RATE_LIMITED", 429, retry_after=max(ttl, 1))
        except VoiceTokenError:
            raise
        except Exception as exc:  # Redis unavailable: fail closed to protect the key's quota.
            logger.warning("voice.token.limiter_unavailable", extra={"error_type": type(exc).__name__})
            raise VoiceTokenError("VOICE_UNAVAILABLE", 503) from None


def client_ip(forwarded_for: str | None, peer: str | None, trusted_hops: int) -> str:
    """Use the address appended by our own proxies; earlier entries are client-controlled."""
    if trusted_hops > 0 and forwarded_for:
        hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        if hops:
            return hops[-min(trusted_hops, len(hops))]
    return peer or "unknown"


def _default_client(api_key: str):
    from google import genai
    from google.genai import types

    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1alpha", timeout=10_000))


def mint_live_token(
    api_key: str,
    model: str,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    client_factory: Callable[[str], Any] = _default_client,
) -> LiveToken:
    key = api_key.strip()
    if not key:
        raise VoiceTokenError("VOICE_UNAVAILABLE", 503)
    issued = now()
    expires_at = issued + TOKEN_LIFETIME
    new_session_expires_at = issued + NEW_SESSION_WINDOW
    locked = live_session_config()
    try:
        client = client_factory(key)
        token = client.auth_tokens.create(config={
            "uses": 1,
            "expire_time": expires_at,
            "new_session_expire_time": new_session_expires_at,
            "live_connect_constraints": {"model": model, "config": locked["config"]},
            # Lock every field set above. sessionResumption stays free for reconnects.
            "lock_additional_fields": [],
        })
    except Exception as exc:
        raise _provider_error(exc) from None
    name = getattr(token, "name", None)
    if not isinstance(name, str) or not name.startswith("auth_tokens/"):
        logger.warning("voice.token.unexpected_response")
        raise VoiceTokenError("VOICE_UNAVAILABLE", 502)
    return LiveToken(name, model, expires_at, new_session_expires_at)


def _provider_error(exc: Exception) -> VoiceTokenError:
    # Log only the class and status. SDK messages are never logged or returned.
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    status = status if isinstance(status, int) else None
    logger.warning("voice.token.provider_error", extra={"error_type": type(exc).__name__, "provider_status": status})
    if status == 429:
        return VoiceTokenError("VOICE_QUOTA_EXHAUSTED", 503)
    return VoiceTokenError("VOICE_UNAVAILABLE", 502 if status is None or status >= 500 else 503)
