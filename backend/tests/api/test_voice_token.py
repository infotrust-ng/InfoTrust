import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import voice
from app.core.config import Settings, get_settings
from app.main import app
from app.services import voice_token
from app.services.voice_token import HourlyLimiter, client_ip, live_session_config, mint_live_token

SECRET = "AIza-test-secret-never-leaks"
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)


class FakeRedis:
    def __init__(self, fail=False):
        self.values, self.ttls, self.fail = {}, {}, fail

    def incr(self, key):
        if self.fail:
            raise ConnectionError("redis down")
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    def expire(self, key, seconds, nx=False):
        self.ttls[key] = seconds
        return True

    def ttl(self, key):
        return self.ttls.get(key, -1)


class FakeGoogle:
    """Stands in for google.genai.Client; records the auth_tokens.create config."""

    def __init__(self, error=None):
        self.calls, self.keys, self.error = [], [], error
        self.auth_tokens = SimpleNamespace(create=self.create)

    def factory(self, key):
        self.keys.append(key)
        return self

    def create(self, *, config):
        self.calls.append(config)
        if self.error:
            raise self.error
        return SimpleNamespace(name="auth_tokens/ephemeral-123")


class ProviderError(Exception):
    def __init__(self, code):
        super().__init__(f"provider said no for key {SECRET}")
        self.code = code


@pytest.fixture
def harness():
    store, google = FakeRedis(), FakeGoogle()
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", gemini_api_key=SECRET,
                        voice_token_hourly_limit=10, trusted_proxy_hops=1)
    state = SimpleNamespace(store=store, google=google, settings=settings)
    app.dependency_overrides[get_settings] = lambda: state.settings
    app.dependency_overrides[voice.get_voice_limiter] = lambda: HourlyLimiter(state.store, state.settings.voice_token_hourly_limit)
    app.dependency_overrides[voice.get_token_minter] = lambda: (
        lambda key, model: mint_live_token(key, model, now=lambda: NOW, client_factory=state.google.factory))
    state.client = TestClient(app)
    yield state
    app.dependency_overrides.clear()


def post(h, ip="203.0.113.9"):
    return h.client.post("/api/v1/voice/token", headers={"X-Forwarded-For": f"10.0.0.1, {ip}"})


def test_mints_single_use_short_lived_token_locked_to_model_and_config(harness):
    res = post(harness)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    assert res.json()["data"] == {
        "token": "auth_tokens/ephemeral-123", "model": "gemini-3.8-live",
        "expires_at": "2026-12-08T09:30:00Z", "new_session_expires_at": "2026-12-08T09:01:00Z",
        "new_session_expires_in": 60,
    }
    [config] = harness.google.calls
    assert harness.google.keys == [SECRET]
    assert config["uses"] == 1
    assert config["new_session_expire_time"] - NOW == timedelta(minutes=1)
    assert config["expire_time"] - NOW == timedelta(minutes=30)
    assert config["lock_additional_fields"] == []
    constraints = config["live_connect_constraints"]
    assert constraints["model"] == "gemini-3.8-live"
    assert constraints["config"] == live_session_config()["config"]
    assert "sessionResumption" not in constraints["config"]
    tool = constraints["config"]["tools"][0]["functionDeclarations"][0]
    assert (tool["name"], tool["behavior"]) == ("ask_infotrust", "NON_BLOCKING")


def test_locked_config_is_accepted_by_the_real_sdk_and_serialises_a_field_mask():
    """Runs google-genai's own request builder with the HTTP call stubbed: no network."""
    from unittest import mock

    from google import genai
    from google.genai import types

    sent = {}

    def fake_request(method, path, body, http_options=None):
        sent.update(path=path, body=body)
        return SimpleNamespace(body=json.dumps({"name": "auth_tokens/x"}), headers={})

    def factory(key):
        client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1alpha"))
        mock.patch.object(client._api_client, "request", side_effect=fake_request).start()
        return client

    try:
        token = mint_live_token(SECRET, "gemini-3.8-live", now=lambda: NOW, client_factory=factory)
    finally:
        mock.patch.stopall()
    assert token.token == "auth_tokens/x"
    body = sent["body"]
    assert sent["path"] == "auth_tokens"
    assert body["uses"] == 1
    setup = body["bidiGenerateContentSetup"]
    assert setup["model"] == "models/gemini-3.8-live"
    assert setup["tools"][0]["functionDeclarations"][0]["name"] == "ask_infotrust"
    mask = body["fieldMask"].split(",")
    for field in ("model", "generationConfig.responseModalities", "generationConfig.speechConfig", "tools"):
        assert field in mask
    assert not any(f.startswith("sessionResumption") for f in mask)
    assert SECRET not in json.dumps(body, default=str)


def test_rate_limit_is_per_client_ip_ten_per_hour(harness):
    for _ in range(10):
        assert post(harness).status_code == 200
    blocked = post(harness)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "VOICE_RATE_LIMITED"
    assert blocked.json()["error"]["details"] == {"fallback": "talk"}
    assert blocked.headers["retry-after"] == "3600"
    assert len(harness.google.calls) == 10
    assert post(harness, ip="198.51.100.7").status_code == 200
    assert not any("203.0.113.9" in key for key in harness.store.values)


def test_spoofed_forwarded_entries_do_not_reset_the_limit(harness):
    for i in range(11):
        res = harness.client.post("/api/v1/voice/token", headers={"X-Forwarded-For": f"1.1.1.{i}, 203.0.113.9"})
    assert res.status_code == 429


def test_missing_key_returns_fallback_without_calling_google(harness):
    harness.settings = harness.settings.model_copy(update={"gemini_api_key": "  "})
    res = post(harness)
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "VOICE_UNAVAILABLE"
    assert harness.google.calls == []


def test_google_quota_and_failures_are_clean_errors_that_never_echo_the_key(harness, caplog):
    caplog.set_level(logging.DEBUG)
    for error, status, code in [
        (ProviderError(429), 503, "VOICE_QUOTA_EXHAUSTED"),
        (ProviderError(403), 503, "VOICE_UNAVAILABLE"),
        (ProviderError(500), 502, "VOICE_UNAVAILABLE"),
        (TimeoutError("slow"), 502, "VOICE_UNAVAILABLE"),
    ]:
        harness.google.error = error
        res = post(harness)
        assert (res.status_code, res.json()["error"]["code"]) == (status, code)
        assert SECRET not in res.text
    assert SECRET not in caplog.text
    assert "provider said no" not in caplog.text


def test_redis_outage_fails_closed(harness):
    harness.store = FakeRedis(fail=True)
    res = post(harness)
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "VOICE_UNAVAILABLE"
    assert harness.google.calls == []


def test_success_response_and_logs_never_contain_the_key(harness, caplog):
    caplog.set_level(logging.DEBUG)
    res = post(harness)
    assert SECRET not in res.text
    assert SECRET not in caplog.text


def test_client_ip_uses_trusted_hops_only():
    assert client_ip("6.6.6.6, 203.0.113.9", "10.0.0.2", 1) == "203.0.113.9"
    assert client_ip("6.6.6.6, 203.0.113.9", "10.0.0.2", 0) == "10.0.0.2"
    assert client_ip(None, "10.0.0.2", 1) == "10.0.0.2"
    assert client_ip("203.0.113.9", None, 3) == "203.0.113.9"


def test_lost_expiry_does_not_block_forever():
    store = FakeRedis()
    limiter = HourlyLimiter(store, 1)
    limiter.check("a")
    store.ttls.clear()
    with pytest.raises(voice_token.VoiceTokenError) as err:
        limiter.check("a")
    assert err.value.retry_after == 3600
    assert list(store.ttls.values()) == [3600]
