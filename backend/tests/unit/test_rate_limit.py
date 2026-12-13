"""Rate limiting: per-client fixed windows, Redis fallback and provider concurrency."""

from __future__ import annotations

import logging
import threading
import time

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import qa as qa_api
from app.core import rate_limit as rl
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimitedRoute, rate_limit
from app.main import app


def _settings(**values) -> Settings:
    values.setdefault("app_env", "test")
    values.setdefault("enable_dev_auth", True)
    values.setdefault("jwt_dev_secret", "rate-limit-test-secret")
    values.setdefault("ai_mock_mode", True)
    values.setdefault("gemini_api_key", "")
    return Settings(**values)


class Clock:
    def __init__(self, now: float = 999_980.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeRedis:
    """Minimal MULTI/INCR/EXPIRE double that records keys and TTLs."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.ttls: dict[str, int] = {}
        self.down = False

    def pipeline(self, transaction: bool = True):
        assert transaction is True
        return _FakePipe(self)


class _FakePipe:
    def __init__(self, redis: FakeRedis) -> None:
        self.redis, self.ops = redis, []

    def incr(self, key):
        self.ops.append(("incr", key))

    def expire(self, key, ttl):
        self.ops.append(("expire", key, ttl))

    def execute(self):
        if self.redis.down:
            raise ConnectionError("redis down")
        out = []
        for op in self.ops:
            if op[0] == "incr":
                self.redis.values[op[1]] = self.redis.values.get(op[1], 0) + 1
                out.append(self.redis.values[op[1]])
            else:
                self.redis.ttls[op[1]] = op[2]
                out.append(True)
        return out


@pytest.fixture(autouse=True)
def _clean():
    rl.reset_limiters()
    yield
    app.dependency_overrides.clear()
    rl.reset_limiters()


# --- limiter unit tests --------------------------------------------------------


def test_under_and_over_limit_with_retry_after():
    clock = Clock(999_980.0)  # 20 s into a 60 s window
    limiter = rl.RateLimiter(_settings(rate_limit_qa_per_minute=3), clock=clock)
    decisions = [limiter.check("qa", "ip:203.0.113.9") for _ in range(4)]
    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert decisions[-1].retry_after == 40


def test_identities_are_isolated():
    limiter = rl.RateLimiter(_settings(rate_limit_voice_per_minute=1), clock=Clock())
    assert limiter.check("voice", "ip:203.0.113.1").allowed
    assert not limiter.check("voice", "ip:203.0.113.1").allowed
    assert limiter.check("voice", "ip:203.0.113.2").allowed
    assert limiter.check("voice", "sub:user-1").allowed
    # Separate named limits do not share a counter.
    assert limiter.check("qa", "ip:203.0.113.1").allowed


def test_window_resets():
    clock = Clock(999_980.0)
    limiter = rl.RateLimiter(_settings(rate_limit_qa_per_minute=1), clock=clock)
    assert limiter.check("qa", "ip:1.2.3.4").allowed
    assert not limiter.check("qa", "ip:1.2.3.4").allowed
    clock.now += 40  # next minute window
    assert limiter.check("qa", "ip:1.2.3.4").allowed


def test_submissions_window_is_hourly():
    clock = Clock(3600 * 500 + 600.0)
    limiter = rl.RateLimiter(_settings(rate_limit_submissions_per_hour=1), clock=clock)
    assert limiter.check("submissions", "sub:a").allowed
    over = limiter.check("submissions", "sub:a")
    assert not over.allowed and over.retry_after == 3000


def test_redis_path_uses_hashed_keys_and_expiry():
    redis = FakeRedis()
    limiter = rl.RateLimiter(
        _settings(rate_limit_qa_per_minute=2), redis_store=rl.RedisWindowStore(redis), clock=Clock()
    )
    for _ in range(3):
        last = limiter.check("qa", "ip:198.51.100.77")
    assert not last.allowed
    assert len(redis.values) == 1 and len(limiter.memory_store) == 0
    (key,) = redis.values
    assert key.startswith("infotrust:rl:qa:")
    assert "198.51.100.77" not in key
    assert redis.ttls[key] == 61


def test_redis_down_falls_back_to_bounded_in_process_limiter(caplog):
    redis = FakeRedis()
    redis.down = True
    clock = Clock()
    limiter = rl.RateLimiter(
        _settings(rate_limit_qa_per_minute=2), redis_store=rl.RedisWindowStore(redis), clock=clock
    )
    with caplog.at_level(logging.WARNING, logger="app.core.rate_limit"):
        results = [limiter.check("qa", "ip:192.0.2.5").allowed for _ in range(3)]
    assert results == [True, True, False]  # never fails open
    warnings = [r for r in caplog.records if r.getMessage() == "rate_limit.redis_unavailable_fallback_in_process"]
    assert len(warnings) == 1  # logged once per outage
    assert all("192.0.2.5" not in k for k in limiter.memory_store.keys())
    # Redis comes back after the back-off: counting resumes there.
    redis.down = False
    clock.now += rl.REDIS_RETRY_AFTER_SECONDS + 1
    limiter.check("qa", "ip:192.0.2.5")
    assert redis.values


def test_memory_store_is_lru_capped():
    store = rl.MemoryWindowStore(max_keys=3)
    for i in range(10):
        store.hit(f"k{i}", 60)
    assert len(store) == 3 and store.keys() == ["k7", "k8", "k9"]


def test_unknown_limit_name_rejected():
    with pytest.raises(ValueError):
        rate_limit("nope")


def test_unreachable_real_redis_falls_back_quickly():
    """A real redis client pointed at a closed port must not block or raise."""
    settings = _settings(app_env="development", redis_url="redis://127.0.0.1:1/0", rate_limit_qa_per_minute=1)
    limiter = rl._build_limiter(settings)
    assert limiter.redis_store is not None
    started = time.monotonic()
    assert limiter.check("qa", "ip:192.0.2.9").allowed
    assert not limiter.check("qa", "ip:192.0.2.9").allowed
    assert time.monotonic() - started < 2.0


# --- provider concurrency -----------------------------------------------------


def test_provider_slot_saturation_raises_busy():
    limiter = rl.RateLimiter(_settings(rate_limit_provider_concurrency=1))
    with limiter.provider_slot():
        with pytest.raises(rl.ProviderBusy) as error:
            with limiter.provider_slot(wait_seconds=0.05):
                pass
    assert error.value.status_code == 503 and error.value.headers["Retry-After"] == "5"
    with limiter.provider_slot(wait_seconds=0.05):  # released again
        pass


@pytest.mark.anyio
async def test_async_provider_slot_saturation_raises_busy():
    limiter = rl.RateLimiter(_settings(rate_limit_provider_concurrency=1))
    async with limiter.provider_slot_async():
        with pytest.raises(rl.ProviderBusy):
            async with limiter.provider_slot_async(wait_seconds=0.05):
                pass
    async with limiter.provider_slot_async(wait_seconds=0.05):
        pass


@pytest.fixture
def anyio_backend():
    return "asyncio"


# --- HTTP behaviour on the real routes ----------------------------------------


def _error(res):
    return res.json()["error"]["code"]


def test_qa_ask_returns_429_envelope_with_retry_after():
    settings = _settings(rate_limit_qa_per_minute=2)
    app.dependency_overrides[get_settings] = lambda: settings
    calls = []
    app.dependency_overrides[qa_api.get_db] = lambda: None
    original = qa_api._answer_question
    qa_api._answer_question = lambda *a, **k: calls.append(1) or {"data": {}, "request_id": "x"}
    try:
        client = TestClient(app)
        codes = [client.post("/api/v1/qa/ask", json={"text": "When do polls open?"}).status_code for _ in range(2)]
        over = client.post("/api/v1/qa/ask", json={"text": "When do polls open?"})
    finally:
        qa_api._answer_question = original
    assert codes == [200, 200]
    assert over.status_code == 429
    assert _error(over) == "RATE_LIMITED"
    assert int(over.headers["Retry-After"]) >= 1
    assert over.json()["request_id"] == over.headers["X-Request-ID"]
    assert len(calls) == 2  # the limited request never reached the pipeline


def test_authenticated_identity_isolated(monkeypatch):
    settings = _settings(rate_limit_qa_per_minute=1)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[qa_api.get_db] = lambda: None
    monkeypatch.setattr(qa_api, "_answer_question", lambda *a, **k: {"data": {}, "request_id": "x"})
    import jwt

    def bearer(sub):
        claims = {"sub": sub, "aud": settings.jwt_audience, "exp": int(time.time()) + 600}
        return {"Authorization": "Bearer " + jwt.encode(claims, settings.jwt_dev_secret, algorithm="HS256")}

    client = TestClient(app)
    body = {"text": "When do polls open?"}
    assert client.post("/api/v1/qa/ask", json=body).status_code == 200
    assert client.post("/api/v1/qa/ask", json=body).status_code == 429  # anonymous IP bucket spent
    assert client.post("/api/v1/qa/ask", json=body, headers=bearer("alice")).status_code == 200
    assert client.post("/api/v1/qa/ask", json=body, headers=bearer("bob")).status_code == 200
    assert client.post("/api/v1/qa/ask", json=body, headers=bearer("alice")).status_code == 429
    # An invalid token cannot mint a fresh bucket: it falls back to the IP bucket.
    assert client.post("/api/v1/qa/ask", json=body,
                       headers={"Authorization": "Bearer not-a-jwt"}).status_code == 429


def test_disabled_flag_turns_off_request_limits(monkeypatch):
    settings = _settings(rate_limit_enabled=False, rate_limit_qa_per_minute=1)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[qa_api.get_db] = lambda: None
    monkeypatch.setattr(qa_api, "_answer_question", lambda *a, **k: {"data": {}, "request_id": "x"})
    client = TestClient(app)
    assert all(
        client.post("/api/v1/qa/ask", json={"text": "When do polls open?"}).status_code == 200 for _ in range(5)
    )


def test_voice_limit_is_shared_by_transcribe_and_speak(monkeypatch):
    settings = _settings(rate_limit_voice_per_minute=2, voice_enabled=False)
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    first = client.post("/api/v1/voice/transcribe", content=b"RIFF", headers={"content-type": "audio/wav"})
    second = client.post("/api/v1/voice/speak", json={"text": "Hi.", "language": "en", "speech_token": "v1.1.abcdefghij"})
    third = client.post("/api/v1/voice/transcribe", content=b"RIFF", headers={"content-type": "audio/wav"})
    assert first.status_code == 503 and second.status_code == 503  # not configured, but counted
    assert third.status_code == 429 and _error(third) == "RATE_LIMITED"
    assert "Retry-After" in third.headers


def test_qa_provider_saturation_returns_503_provider_busy(monkeypatch):
    settings = _settings(rate_limit_provider_concurrency=1)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[qa_api.get_db] = lambda: None
    monkeypatch.setattr(rl, "PROVIDER_SLOT_WAIT_SECONDS", 0.05)
    entered, release = threading.Event(), threading.Event()

    def slow(*_a, **_k):
        entered.set()
        release.wait(5)
        return {"data": {}, "request_id": "x"}

    monkeypatch.setattr(qa_api, "_answer_question", slow)
    client = TestClient(app)
    results = {}
    worker = threading.Thread(
        target=lambda: results.setdefault("first", client.post("/api/v1/qa/ask", json={"text": "When do polls open?"}))
    )
    worker.start()
    assert entered.wait(5)
    try:
        busy = client.post("/api/v1/qa/ask", json={"text": "When do polls open?"})
    finally:
        release.set()
        worker.join(5)
    assert busy.status_code == 503 and _error(busy) == "PROVIDER_BUSY"
    assert busy.headers["Retry-After"] == "5"
    assert results["first"].status_code == 200


def test_route_class_renders_envelope_for_new_routers():
    """BE-MEDIA contract: ``Depends(rate_limit("submissions"))`` on any router."""
    from fastapi import APIRouter

    settings = _settings(rate_limit_submissions_per_hour=1)
    plain = APIRouter()
    routed = APIRouter(route_class=RateLimitedRoute)

    @plain.post("/plain", dependencies=[Depends(rate_limit("submissions"))])
    def plain_ep():
        return {"ok": True}

    @routed.post("/routed", dependencies=[Depends(rate_limit("submissions"))])
    def routed_ep():
        return {"ok": True}

    local = FastAPI()
    local.include_router(plain)
    local.include_router(routed)
    local.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(local)
    assert client.post("/plain").status_code == 200
    blocked = client.post("/plain")
    # Without RateLimitedRoute it is still a 429 HTTPException carrying Retry-After.
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    rl.reset_limiters()
    assert client.post("/routed").status_code == 200
    routed_blocked = client.post("/routed")
    assert routed_blocked.status_code == 429 and _error(routed_blocked) == "RATE_LIMITED"


def _request(peer: str, forwarded: str | None = None):
    from starlette.requests import Request

    headers = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode("latin-1")))
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers,
                    "client": (peer, 12345), "server": ("testserver", 80), "scheme": "http"})


def test_x_forwarded_for_is_ignored_when_no_proxy_is_trusted():
    settings = _settings(trusted_proxy_ips="")
    identity = rl.client_identity(_request("127.0.0.1", "203.0.113.9"), settings)
    assert identity == "ip:127.0.0.1"


def test_trusted_proxy_uses_first_untrusted_forwarded_hop():
    settings = _settings(trusted_proxy_ips="127.0.0.1,10.0.0.0/8")
    identity = rl.client_identity(
        _request("127.0.0.1", "203.0.113.9, 10.1.2.3"), settings
    )
    assert identity == "ip:203.0.113.9"


def test_untrusted_peer_cannot_spoof_forwarded_for():
    settings = _settings(trusted_proxy_ips="10.0.0.0/8")
    identity = rl.client_identity(_request("198.51.100.7", "203.0.113.9"), settings)
    assert identity == "ip:198.51.100.7"


def test_trusted_proxy_ignores_malformed_hops():
    settings = _settings(trusted_proxy_ips="127.0.0.1")
    identity = rl.client_identity(_request("127.0.0.1", "not-an-ip, 203.0.113.9"), settings)
    assert identity == "ip:203.0.113.9"
