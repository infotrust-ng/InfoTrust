"""Bounded request rate limiting and provider concurrency control.

Usage on a route::

    from app.core.rate_limit import rate_limit

    @router.post("/ask", dependencies=[Depends(rate_limit("qa"))])

Design
------
* Fixed-window counters (``INCR`` + ``EXPIRE`` in one MULTI pipeline) in Redis,
  keyed by an HMAC of the client identity: the authenticated principal subject
  when a valid bearer token is present, otherwise ``request.client.host``.
  ``X-Forwarded-For`` is deliberately ignored: there is no trusted-proxy setting,
  and trusting a client-supplied header would let anyone pick their own bucket.
* Raw IPs/subjects never appear in Redis keys or logs (only a keyed digest).
* If Redis is unreachable the limiter falls back to a bounded in-process store
  (LRU-capped) and logs one warning per outage. It never fails open and never
  turns a Redis error into a 500. Redis is retried after a short back-off.
* With ``APP_ENV=test`` the limiter never touches Redis; it uses the in-process
  store, scoped to the ``Settings`` instance in use. Tests that override
  ``get_settings`` with a fresh ``Settings`` therefore start from empty counters,
  while limits stay enforced. In production ``get_settings`` is cached, so there
  is exactly one limiter (and one provider semaphore) per process.
* ``rate_limit_enabled=False`` disables the per-client request limits. The
  provider concurrency bound always applies (it protects the provider, not a
  client quota); raise ``rate_limit_provider_concurrency`` to loosen it.

Errors use the API envelope: 429 ``RATE_LIMITED`` / 503 ``PROVIDER_BUSY``, both
with ``Retry-After``. Both exceptions subclass ``HTTPException``, so even on a
router without :class:`RateLimitedRoute` they still render through the app's
generic HTTP error handler with the right status and ``Retry-After`` header.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import logging
import math
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# name -> (Settings attribute holding the limit, window length in seconds)
LIMITS: dict[str, tuple[str, int]] = {
    "qa": ("rate_limit_qa_per_minute", 60),
    "voice": ("rate_limit_voice_per_minute", 60),
    "saved": ("rate_limit_verify_per_minute", 60),  # cheap look-ups, as for /verify; counted apart
    "submissions": ("rate_limit_submissions_per_hour", 3600),
    "verify": ("rate_limit_verify_per_minute", 60),
    "auth": ("rate_limit_auth_per_minute", 60),
}

KEY_PREFIX = "infotrust:rl"
MEMORY_MAX_KEYS = 10_000
REDIS_RETRY_AFTER_SECONDS = 30.0
REDIS_SOCKET_TIMEOUT_SECONDS = 0.25
PROVIDER_SLOT_WAIT_SECONDS = 2.0
PROVIDER_BUSY_RETRY_AFTER_SECONDS = 5


# --- errors -------------------------------------------------------------------


class RateLimitExceeded(HTTPException):
    code = "RATE_LIMITED"

    def __init__(self, retry_after: int, message: str = "Too many requests. Please try again later.") -> None:
        self.retry_after = max(1, int(retry_after))
        super().__init__(status_code=429, detail=message, headers={"Retry-After": str(self.retry_after)})


class ProviderBusy(HTTPException):
    code = "PROVIDER_BUSY"

    def __init__(self, retry_after: int = PROVIDER_BUSY_RETRY_AFTER_SECONDS) -> None:
        self.retry_after = max(1, int(retry_after))
        super().__init__(
            status_code=503,
            detail="The service is busy. Please try again shortly.",
            headers={"Retry-After": str(self.retry_after)},
        )


def error_response(request: Request, exc: RateLimitExceeded | ProviderBusy) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {"code": exc.code, "message": str(exc.detail), "details": None},
            "request_id": getattr(request.state, "request_id", None),
        },
        headers=dict(exc.headers or {}),
    )


async def rate_limit_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Optional app-level handler: ``app.add_exception_handler(RateLimitExceeded, ...)``."""
    assert isinstance(exc, (RateLimitExceeded, ProviderBusy))
    return error_response(request, exc)


class RateLimitedRoute(APIRoute):
    """Route class rendering limiter errors with their specific envelope code."""

    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def wrapped(request: Request):
            try:
                return await handler(request)
            except (RateLimitExceeded, ProviderBusy) as exc:
                return error_response(request, exc)

        return wrapped


# --- stores ---------------------------------------------------------------------


class StoreUnavailable(Exception):
    pass


class MemoryWindowStore:
    """Thread-safe fixed-window counters, LRU-capped to ``max_keys`` entries."""

    def __init__(self, max_keys: int = MEMORY_MAX_KEYS) -> None:
        self.max_keys = max_keys
        self._counts: OrderedDict[str, int] = OrderedDict()
        self._lock = threading.Lock()

    def hit(self, key: str, period: int) -> int:  # noqa: ARG002 - window is in the key
        with self._lock:
            count = self._counts.pop(key, 0) + 1
            self._counts[key] = count
            while len(self._counts) > self.max_keys:
                self._counts.popitem(last=False)
            return count

    def __len__(self) -> int:
        return len(self._counts)

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._counts)


class RedisWindowStore:
    def __init__(self, client: Any) -> None:
        self.client = client

    def hit(self, key: str, period: int) -> int:
        try:
            pipe = self.client.pipeline(transaction=True)
            pipe.incr(key)
            pipe.expire(key, period + 1)
            count, _ = pipe.execute()
            return int(count)
        except Exception as exc:  # noqa: BLE001 - any Redis/socket failure means fallback
            raise StoreUnavailable(type(exc).__name__) from exc


def _redis_client(url: str) -> Any:
    from redis import Redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry

    return Redis.from_url(
        url,
        socket_connect_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
        socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 0),
    )


# --- limiter --------------------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    allowed: bool
    limit: int
    count: int
    retry_after: int


class RateLimiter:
    def __init__(
        self,
        settings: Settings,
        *,
        redis_store: RedisWindowStore | None = None,
        memory_store: MemoryWindowStore | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self.redis_store = redis_store
        self.memory_store = memory_store or MemoryWindowStore()
        self.clock = clock
        self._redis_down_until = 0.0
        self._fallback_logged = False
        self._state_lock = threading.Lock()
        self.provider_slots = threading.BoundedSemaphore(settings.rate_limit_provider_concurrency)
        self._hmac_key = hashlib.sha256(
            b"infotrust-rate-limit\x00"
            + (settings.voice_token_secret or settings.jwt_dev_secret or "").encode()
        ).digest()

    # identities ----------------------------------------------------------------
    def digest(self, identity: str) -> str:
        return hmac.new(self._hmac_key, identity.encode(), hashlib.sha256).hexdigest()[:32]

    def key(self, name: str, identity: str, window: int) -> str:
        return f"{KEY_PREFIX}:{name}:{self.digest(identity)}:{window}"

    # counting ------------------------------------------------------------------
    def _count(self, key: str, period: int) -> int:
        if self.redis_store is not None and self.clock() >= self._redis_down_until:
            try:
                count = self.redis_store.hit(key, period)
            except StoreUnavailable as exc:
                with self._state_lock:
                    self._redis_down_until = self.clock() + REDIS_RETRY_AFTER_SECONDS
                    first = not self._fallback_logged
                    self._fallback_logged = True
                if first:
                    logger.warning(
                        "rate_limit.redis_unavailable_fallback_in_process",
                        extra={"rate_limit": {"error_type": str(exc)}},
                    )
            else:
                if self._fallback_logged:
                    with self._state_lock:
                        self._fallback_logged = False
                    logger.info("rate_limit.redis_recovered")
                return count
        return self.memory_store.hit(key, period)

    def check(self, name: str, identity: str) -> Decision:
        attr, period = LIMITS[name]
        limit = int(getattr(self.settings, attr))
        now = self.clock()
        window = int(now // period)
        count = self._count(self.key(name, identity, window), period)
        retry_after = max(1, math.ceil((window + 1) * period - now))
        return Decision(allowed=count <= limit, limit=limit, count=count, retry_after=retry_after)

    # provider concurrency ----------------------------------------------------
    @contextmanager
    def provider_slot(self, wait_seconds: float | None = None) -> Iterator[None]:
        wait = PROVIDER_SLOT_WAIT_SECONDS if wait_seconds is None else wait_seconds
        if not self.provider_slots.acquire(timeout=wait):
            logger.warning("rate_limit.provider_busy")
            raise ProviderBusy()
        try:
            yield
        finally:
            self.provider_slots.release()

    @asynccontextmanager
    async def provider_slot_async(self, wait_seconds: float | None = None) -> AsyncIterator[None]:
        # Polls instead of blocking a worker thread, so a cancelled request can
        # never leave a slot acquired.
        wait = PROVIDER_SLOT_WAIT_SECONDS if wait_seconds is None else wait_seconds
        deadline = time.monotonic() + wait
        while not self.provider_slots.acquire(blocking=False):
            if time.monotonic() >= deadline:
                logger.warning("rate_limit.provider_busy")
                raise ProviderBusy()
            await asyncio.sleep(0.02)
        try:
            yield
        finally:
            self.provider_slots.release()


# --- per-settings registry ------------------------------------------------------

_registry: dict[int, tuple[weakref.ref, RateLimiter]] = {}
_registry_lock = threading.Lock()


def _build_limiter(settings: Settings) -> RateLimiter:
    redis_store = None
    if settings.app_env != "test" and settings.redis_url:
        try:
            redis_store = RedisWindowStore(_redis_client(settings.redis_url))
        except Exception as exc:  # noqa: BLE001 - bad URL/missing package: in-process only
            logger.warning("rate_limit.redis_client_error", extra={"rate_limit": {"error_type": type(exc).__name__}})
    return RateLimiter(settings, redis_store=redis_store)


def get_limiter(settings: Settings) -> RateLimiter:
    key = id(settings)
    with _registry_lock:
        entry = _registry.get(key)
        if entry is not None and entry[0]() is settings:
            return entry[1]
        limiter = _build_limiter(settings)
        _registry[key] = (weakref.ref(settings, lambda _ref, k=key: _registry.pop(k, None)), limiter)
        return limiter


def reset_limiters() -> None:
    with _registry_lock:
        _registry.clear()


# --- identity & dependencies ---------------------------------------------------


def _trusted_proxies(settings: Settings) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Parse ``TRUSTED_PROXY_IPS`` (comma-separated IPs/CIDRs) once per call.

    Empty by default. Only when the direct peer is one of these proxies do we
    believe ``X-Forwarded-For``; otherwise a client could mint a new bucket per
    request by sending the header. Deployment docs configure this for the
    platform proxy (Render/Railway) so per-citizen limits work.
    """
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for raw in settings.trusted_proxy_ips.split(","):
        value = raw.strip()
        if not value:
            continue
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            logger.warning("rate_limit.bad_trusted_proxy", extra={"rate_limit": {"value": value}})
    return networks


def _peer_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _forwarded_client_ip(request: Request, settings: Settings) -> str:
    peer = _peer_ip(request)
    networks = _trusted_proxies(settings)
    if not networks:
        return peer
    try:
        peer_address = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if not any(peer_address in network for network in networks):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    # Walk from the right (the hop appended by our own proxy) and return the
    # first address that is not itself a trusted proxy.
    for hop in reversed(hops):
        try:
            address = ipaddress.ip_address(hop)
        except ValueError:
            continue
        if not any(address in network for network in networks):
            return str(address)
    return peer


def client_identity(request: Request, settings: Settings) -> str:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        try:
            from app.core.security import decode_access_token

            return "sub:" + decode_access_token(token.strip(), settings).subject
        except Exception:  # noqa: BLE001 - invalid token on a public route: limit by IP
            pass
    return "ip:" + _forwarded_client_ip(request, settings)


def rate_limit(name: str) -> Callable[..., None]:
    """FastAPI dependency factory: ``Depends(rate_limit("qa"|"voice"|"submissions"))``."""
    if name not in LIMITS:
        raise ValueError(f"unknown rate limit {name!r}")

    def dependency(request: Request, settings: Settings = Depends(get_settings)) -> None:
        if not settings.rate_limit_enabled:
            return
        limiter = get_limiter(settings)
        identity = client_identity(request, settings)
        decision = limiter.check(name, identity)
        if not decision.allowed:
            logger.warning(
                "rate_limit.exceeded",
                extra={"rate_limit": {"name": name, "client": limiter.digest(identity)[:12],
                                      "limit": decision.limit, "retry_after": decision.retry_after}},
            )
            raise RateLimitExceeded(decision.retry_after)

    dependency.__name__ = f"rate_limit_{name}"
    return dependency


@contextmanager
def provider_slot(settings: Settings) -> Iterator[None]:
    with get_limiter(settings).provider_slot():
        yield


@asynccontextmanager
async def provider_slot_async(settings: Settings) -> AsyncIterator[None]:
    async with get_limiter(settings).provider_slot_async():
        yield
