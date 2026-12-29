"""ElevenLabs transport and voice-first endpoint contracts.

The provider is exercised with httpx.MockTransport: no network and no key. The
endpoints are exercised with the real FastAPI app and overridden settings.
"""

from __future__ import annotations

import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db
from app.api.v1 import qa as qa_api
from app.api.v1 import voice as voice_api
from app.core.config import Settings, get_settings
from app.core.logging import JSONFormatter, ProviderSafeFormatter, provider_secrets
from app.main import app
from app.modules.ai.providers.elevenlabs_voice import ElevenLabsVoiceProvider
from app.modules.ai.providers.voice import VoiceProviderError
from app.services import voice as voice_service


def _settings(**overrides) -> Settings:
    base = dict(
        app_env="test",
        enable_dev_auth=True,
        jwt_dev_secret="test-secret",
        elevenlabs_api_key="xi-test-key",
        elevenlabs_agent_id="",
        elevenlabs_voice_id="EXAVITQu4vr4xnSDxMaL",
        # The tool endpoint checks grounded-answer availability before answering.
        gemini_api_key="gemini-test-key",
    )
    base.update(overrides)
    return Settings(**base)


def _provider(handler, **kwargs) -> tuple[ElevenLabsVoiceProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    provider = ElevenLabsVoiceProvider(
        api_key="xi-test-key",
        **kwargs,
        transport=httpx.MockTransport(record),
    )
    return provider, seen


# --- transport ---------------------------------------------------------------


def test_tts_requests_pcm_24k_by_default():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\x00\x00" * 1200)

    provider, seen = _provider(handler)
    audio = provider.synthesize("Polls open at 8:30 am.", "en")

    assert audio.sample_rate_hz == 24000
    assert audio.model == "eleven_multilingual_v2"
    assert len(audio.pcm) == 2400
    request = seen[0]
    assert request.method == "POST"
    assert request.url.path.endswith("/v1/text-to-speech/EXAVITQu4vr4xnSDxMaL")
    assert request.url.params["output_format"] == "pcm_24000"
    # Zero Retention Mode is enterprise-only: an ordinary key must not be asked
    # for it, or ElevenLabs rejects the call with 403.
    assert "enable_logging" not in request.url.params
    assert request.headers["xi-api-key"] == "xi-test-key"
    body = json.loads(request.content)
    assert body == {"text": "Polls open at 8:30 am.", "model_id": "eleven_multilingual_v2"}


def test_stt_sends_multipart_and_maps_language_codes():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "  When do polls open?  ", "language_code": "eng"})

    provider, seen = _provider(handler)
    transcript = provider.transcribe(b"\x1aE\xdf\xa3webm", "audio/webm")

    assert transcript.text == "When do polls open?"
    assert transcript.language == "en"
    assert transcript.model == "scribe_v3"
    request = seen[0]
    assert request.method == "POST"
    assert request.url.path.endswith("/v1/speech-to-text")
    assert "enable_logging" not in request.url.params
    body = request.content
    assert b'name="model_id"' in body and b"scribe_v3" in body
    assert b'name="file"; filename="recording.webm"' in body
    assert b'name="tag_audio_events"' in body


def test_zero_retention_is_opt_in_for_enterprise_keys():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/speech-to-text"):
            return httpx.Response(200, json={"text": "hello", "language_code": "en"})
        return httpx.Response(200, content=b"\x00\x00" * 100)

    provider, seen = _provider(handler, zero_retention=True)
    provider.synthesize("hello", "en")
    provider.transcribe(b"x" * 64, "audio/webm")

    assert seen[0].url.params["enable_logging"] == "false"
    assert seen[1].url.params["enable_logging"] == "false"


def test_stt_forwards_explicit_language():
    seen_language = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content
        seen_language["has"] = b'name="language_code"' in body and b"\r\n\r\nen\r\n" in body
        return httpx.Response(200, json={"text": "hello", "language_code": "en"})

    provider, _ = _provider(handler)
    assert provider.transcribe(b"x" * 64, "audio/ogg", "en").text == "hello"
    assert seen_language["has"] is True


def _field(request: httpx.Request, name: str) -> list[str]:
    """Every value of one form field, as the service receives them."""
    parts = request.content.split(b"--" + request.headers["content-type"].split("boundary=")[1].encode())
    return [part.split(b"\r\n\r\n", 1)[1].strip().decode() for part in parts if f'name="{name}"\r\n'.encode() in part]


@pytest.mark.parametrize(("expected", "code", "also"), [
    ("ha", "ha", ["en", "yo", "ig"]),
    ("yo", "yo", ["en", "ha", "ig"]),
    ("en", "en", ["ha", "yo", "ig"]),
    ("pcm", "en", ["ha", "yo", "ig"]),  # Scribe has no Pidgin: it writes it down as English
])
def test_stt_is_told_what_to_expect_and_what_else_may_be_spoken(expected, code, also):
    provider, seen = _provider(lambda _request: httpx.Response(200, json={"text": "x", "language_code": "hau"}))
    provider.transcribe(b"x" * 64, "audio/webm", expected, tuple(c for c in voice_service.VOICE_LANGUAGES if c != expected))
    assert _field(seen[0], "language_code") == [code]
    assert _field(seen[0], "secondary_language_codes") == also


def test_an_stt_model_for_one_language_is_not_tied_to_it_in_a_conversation():
    provider, seen = _provider(lambda _request: httpx.Response(200, json={"text": "x"}), stt_model="scribe_v2")
    provider.transcribe(b"x" * 64, "audio/webm", "ha", ("en", "yo"))
    provider.transcribe(b"x" * 64, "audio/webm", "ha")  # chosen by the person, for good
    assert [_field(request, "language_code") for request in seen] == [[], ["ha"]]
    assert _field(seen[0], "secondary_language_codes") == []


@pytest.mark.parametrize(("reported", "odds", "language", "foreign", "unsure"), [
    ("hau", 0.97, "ha", False, False),
    ("eng", 0.23, None, False, True),  # Igbo, in the trial
    ("nld", 0.99, None, True, False),  # Yoruba, in the trial
    ("spa", 0.38, None, True, True),   # Hausa, in the trial
    ("yor", None, "yo", False, False),
    (None, None, None, False, False),
])
def test_stt_says_how_much_its_guess_is_worth(reported, odds, language, foreign, unsure):
    provider, _ = _provider(lambda _request: httpx.Response(
        200, json={"text": "x", "language_code": reported, "language_probability": odds}))
    heard = provider.transcribe(b"x" * 64, "audio/webm")
    assert (heard.language, heard.foreign, heard.unsure) == (language, foreign, unsure)


@pytest.mark.parametrize(("model", "language", "sent"), [
    ("eleven_v3", "ha", "ha"),
    ("eleven_v3", "yo", None),  # refused by the live service, whatever its documentation says
    ("eleven_v3", "en", None),
    ("eleven_multilingual_v2", "ha", None),  # does not support the setting
    ("eleven_multilingual_v2", "yo", None),
    ("eleven_multilingual_v2", "en", None),
])
def test_tts_is_told_the_language_only_where_the_model_supports_it(model, language, sent):
    provider, seen = _provider(lambda _request: httpx.Response(200, content=b"\x00\x00" * 100), tts_model=model)
    provider.synthesize("Sannu.", language)
    assert json.loads(seen[0].content).get("language_code") == sent


@pytest.mark.parametrize("model", ["eleven_v3", "eleven_multilingual_v2", "eleven_v4"])
def test_it_never_speaks_igbo(model):
    provider, seen = _provider(lambda _request: httpx.Response(200, content=b"\x00\x00" * 100), tts_model=model)
    with pytest.raises(VoiceProviderError) as raised:
        provider.synthesize("Nnọọ.", "ig")
    assert raised.value.code == "SPEECH_LANGUAGE_UNSUPPORTED" and not seen  # nothing was sent, so nothing is paid


def test_key_terms_are_sent_only_when_they_are_asked_for():
    provider, seen = _provider(lambda _request: httpx.Response(200, json={"text": "x"}))
    provider.transcribe(b"x" * 64, "audio/ogg", "ha")
    provider.key_terms = ("INEC", "zaɓen gwamna")
    provider.transcribe(b"x" * 64, "audio/ogg", "ha")
    without, with_terms = (request.content for request in seen)
    assert b"keyterms" not in without and with_terms.count(b'name="keyterms"') == 2 and "zaɓen gwamna".encode() in with_terms
    assert voice_service.build_voice_provider(_settings()).key_terms == ()  # InfoTrust never pays for them


@pytest.mark.parametrize("language", ["en", "pcm", "ha", "yo"])
def test_the_configured_voices_get_the_right_language_setting(language):
    provider = voice_service.build_voice_provider(_settings(gemini_api_key=""), language)
    seen = []
    provider.transport = httpx.MockTransport(
        lambda request: seen.append(json.loads(request.content)) or httpx.Response(200, content=b"\x00\x00" * 100))
    provider.synthesize("Sannu.", language)
    assert (seen[0]["model_id"], seen[0].get("language_code")) == {
        "en": ("eleven_multilingual_v2", None), "pcm": ("eleven_multilingual_v2", None),
        "ha": ("eleven_v3", "ha"), "yo": ("eleven_v3", None)}[language]


@pytest.mark.parametrize(
    "status,code",
    [
        (401, "CONFIGURATION_ERROR"),
        (402, "PROVIDER_VOICE_FORBIDDEN"),
        (403, "PROVIDER_VOICE_FORBIDDEN"),
        (429, "RATE_LIMIT"),
        (500, "PROVIDER_UNAVAILABLE"),
        (422, "PROVIDER_REJECTED"),
    ],
)
def test_error_statuses_map_to_fixed_codes(status, code):
    provider, _ = _provider(lambda _r: httpx.Response(status, json={"detail": {"code": "x"}}))
    with pytest.raises(VoiceProviderError) as raised:
        provider.synthesize("hello", "en")
    assert raised.value.code == code


def test_odd_length_pcm_is_rejected():
    provider, _ = _provider(lambda _r: httpx.Response(200, content=b"\x00\x00\x01"))
    with pytest.raises(VoiceProviderError) as raised:
        provider.synthesize("hello", "en")
    assert raised.value.code == "MALFORMED_RESPONSE"


def test_agent_signed_url_requires_wss():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"signed_url": "https://api.elevenlabs.io/not-a-socket"})

    provider, seen = _provider(handler)
    with pytest.raises(VoiceProviderError):
        provider.agent_signed_url("agent_123")


def test_agent_signed_url_returns_the_session():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"signed_url": "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=agent_123&token=t"},
        )

    provider, seen = _provider(handler)
    session = provider.agent_signed_url("agent_123")
    assert session["agent_id"] == "agent_123"
    assert session["signed_url"].startswith("wss://")
    request = seen[0]
    assert request.url.path.endswith("/v1/convai/conversation/get-signed-url")
    assert request.url.params["agent_id"] == "agent_123"
    assert request.headers["xi-api-key"] == "xi-test-key"


# --- service -----------------------------------------------------------------


def test_wake_phrase_is_stripped_only_at_the_start():
    settings = _settings()
    assert voice_service.strip_wake_phrase("Hey InfoTrust, when do polls open?", settings) == (
        "when do polls open?",
        True,
    )
    assert voice_service.strip_wake_phrase("when do polls open?", settings) == (
        "when do polls open?",
        False,
    )
    assert voice_service.strip_wake_phrase("Hey InfoTrust", settings) == ("", True)


def test_status_reports_elevenlabs_and_the_agent_contract():
    status = voice_service.voice_status(_settings(elevenlabs_agent_id="agent_123"))
    assert status["available"] is True
    assert status["provider"] == "elevenlabs"
    assert status["agent"]["available"] is True
    assert status["agent"]["id"] == "agent_123"
    assert status["agent"]["session_endpoint"] == "/api/v1/voice/agent-session"
    assert status["wake_phrase"] == "hey infotrust"
    assert status["tts"]["model"] == "eleven_multilingual_v2"
    assert status["stt"]["model"] == "scribe_v3"
    # Existing fields stay for older clients.
    assert status["mode"] == "online_only"
    assert status["code"] is None


def test_status_without_agent_still_enables_the_voice_pipeline():
    status = voice_service.voice_status(_settings())
    assert status["available"] is True
    assert status["agent"]["available"] is False
    assert status["agent"]["session_endpoint"] is None


# --- HTTP endpoints ----------------------------------------------------------


@pytest.fixture
def client():
    settings = _settings(elevenlabs_agent_id="agent_123", voice_agent_tool_secret="tool-secret")
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: None
    yield TestClient(app), settings
    app.dependency_overrides.clear()


def test_agent_session_endpoint_returns_a_signed_url(client, monkeypatch):
    http, _settings_ = client

    class _Provider:
        def agent_signed_url(self, agent_id):
            return {"signed_url": "wss://api.elevenlabs.io/v1/convai/conversation?token=t", "agent_id": agent_id}

    monkeypatch.setattr(voice_service, "build_voice_provider", lambda _settings: _Provider())
    response = http.post("/api/v1/voice/agent-session")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["agent_id"] == "agent_123"
    assert data["signed_url"].startswith("wss://")
    assert data["wake_phrase"] == "hey infotrust"


def test_agent_session_is_refused_when_no_agent_is_configured():
    settings = _settings()
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        response = TestClient(app).post("/api/v1/voice/agent-session")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "VOICE_AGENT_NOT_CONFIGURED"


def test_agent_tool_is_closed_without_a_secret():
    settings = _settings(voice_agent_tool_secret="")
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: None
    try:
        response = TestClient(app).post("/api/v1/voice/agent/rag", json={"query": "polls open?"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "VOICE_AGENT_TOOL_CLOSED"


def test_agent_tool_requires_the_shared_secret(client):
    http, _ = client
    response = http.post("/api/v1/voice/agent/rag", json={"query": "polls open?"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "VOICE_AGENT_UNAUTHORIZED"


def test_agent_tool_returns_the_grounded_answer(client, monkeypatch):
    http, _ = client

    def fake_answer_for_voice(db, settings, text, *, language=None, correlation_id=None):
        assert text == "when do polls open?"
        return {
            "data": {
                "outcome": "answered",
                "display": [{"role": "statement", "text": {"lang": "en", "text": "Polls open at 8:30 am."}}],
                "speech": {"text": "Polls open at 8:30 am.", "language": "en"},
                "sources": [{"publisher": "INEC", "url": "https://inec.gov.ng/faq"}],
            }
        }

    monkeypatch.setattr(qa_api, "answer_for_voice", fake_answer_for_voice)
    response = http.post(
        "/api/v1/voice/agent/rag",
        json={"query": "Hey InfoTrust, when do polls open?"},
        headers={"x-infotrust-agent-secret": "tool-secret"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Polls open at 8:30 am."
    assert body["outcome"] == "answered"
    assert body["sources"] == [{"publisher": "INEC", "url": "https://inec.gov.ng/faq"}]


def test_agent_tool_accepts_question_alias(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(
        qa_api,
        "answer_for_voice",
        lambda *a, **k: {"data": {"outcome": "insufficient_evidence", "display": [], "speech": None}},
    )
    response = http.post(
        "/api/v1/voice/agent/rag",
        json={"question": "polls open?"},
        headers={"x-infotrust-agent-secret": "tool-secret"},
    )
    assert response.status_code == 200
    assert response.json()["answer"] == "I don't have an answer to that yet."


def test_qa_status_explains_an_unconfigured_deployment():
    settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        jwt_jwks_url="https://auth.example.com/.well-known/jwks.json",
        jwt_issuer="https://auth.example.com",
        gemini_api_key="",
        ai_mock_mode=False,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        data = TestClient(app).get("/api/v1/qa/status").json()["data"]
    finally:
        app.dependency_overrides.clear()
    assert data["available"] is False
    assert data["code"] == "QA_NOT_CONFIGURED"
    assert "not configured" in data["message"]


def test_auth_config_hides_demo_personas_in_production():
    settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        jwt_jwks_url="https://auth.example.com/.well-known/jwks.json",
        jwt_issuer="https://auth.example.com",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        data = TestClient(app).get("/api/v1/auth/config").json()["data"]
    finally:
        app.dependency_overrides.clear()
    assert data["dev_auth_enabled"] is False
    assert data["reviewer_token_required"] is True
    assert data["external_auth_ready"] is False
    assert "disabled" in data["message"]


def test_auth_config_reports_when_supabase_accounts_are_ready():
    settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        jwt_jwks_url="https://project.supabase.co/auth/v1/.well-known/jwks.json",
        jwt_issuer="https://project.supabase.co/auth/v1",
        jwt_audience="authenticated",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        data = TestClient(app).get("/api/v1/auth/config").json()["data"]
    finally:
        app.dependency_overrides.clear()
    assert data["jwks_configured"] is True
    assert data["external_auth_ready"] is True


# --- provider rejection diagnostics (PR #52) ------------------------------------


def _rejection_records(caplog, status_code: int, body: bytes, **kwargs):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, content=body)

    provider, _ = _provider(handler, **kwargs)
    with caplog.at_level(logging.WARNING, logger="app.modules.ai.providers.elevenlabs_voice"):
        with pytest.raises(VoiceProviderError) as raised:
            provider.transcribe(b"RIFF-secret-audio" * 8, "audio/wav")
    records = [r for r in caplog.records if r.getMessage() == "voice.provider.rejected"]
    assert len(records) == 1
    return raised.value, records[0]


def test_403_records_the_provider_code_without_text_audio_or_key(caplog):
    body = json.dumps({"detail": {"status": "missing_permissions",
                                  "message": "Transcript 'polls close at 6' denied for xi-test-key"}}).encode()
    error, record = _rejection_records(caplog, 403, body)

    assert error.code == "PROVIDER_VOICE_FORBIDDEN"
    assert record.voice == {
        "provider": "elevenlabs",
        "purpose": "transcribe",
        "http_status": 403,
        "provider_status": "missing_permissions",
        "zero_retention": False,
    }
    rendered = JSONFormatter().format(record)
    assert json.loads(rendered)["voice"]["provider_status"] == "missing_permissions"
    for leaked in ("polls close", "xi-test-key", "secret-audio", "denied"):
        assert leaked not in rendered


def test_free_text_status_is_never_logged(caplog):
    body = json.dumps({"detail": {"status": "Please read: my vote went to X", "message": "x"}}).encode()
    _, record = _rejection_records(caplog, 403, body)
    assert record.voice["provider_status"] == "unrecognised"


def test_non_json_or_oversized_error_bodies_are_unreadable(caplog):
    _, record = _rejection_records(caplog, 500, b"<html>gateway</html>")
    assert record.voice["provider_status"] == "unreadable"
    caplog.clear()
    _, record = _rejection_records(caplog, 403, b'{"detail":{"status":"x"},"pad":"' + b"a" * 5000 + b'"}')
    assert record.voice["provider_status"] == "unreadable"


def test_rejection_log_says_whether_zero_retention_was_requested(caplog):
    body = json.dumps({"detail": {"status": "zero_retention_not_allowed"}}).encode()
    _, record = _rejection_records(caplog, 403, body, zero_retention=True)
    assert record.voice["zero_retention"] is True
    assert record.voice["provider_status"] == "zero_retention_not_allowed"


def test_success_logs_nothing(caplog):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "hello", "language_code": "en"})

    provider, _ = _provider(handler)
    with caplog.at_level(logging.WARNING, logger="app.modules.ai.providers.elevenlabs_voice"):
        provider.transcribe(b"x" * 64, "audio/webm")
    assert not [r for r in caplog.records if r.getMessage() == "voice.provider.rejected"]


def test_formatter_keeps_only_whitelisted_scalar_voice_fields():
    record = logging.LogRecord("app.api.v1.voice", logging.WARNING, __file__, 1, "voice.unavailable", None, None)
    record.voice = {"code": "VOICE_FORBIDDEN", "transcript": "my words", "audio": b"\x00", "purpose": ["x"]}
    payload = json.loads(JSONFormatter().format(record))
    assert payload["voice"] == {"code": "VOICE_FORBIDDEN"}

    other = logging.LogRecord("app.elsewhere", logging.WARNING, __file__, 1, "x", None, None)
    other.voice = {"code": "VOICE_FORBIDDEN"}
    assert "voice" not in json.loads(JSONFormatter().format(other))


def test_elevenlabs_and_voice_secrets_are_redacted_from_logs():
    settings = _settings(voice_agent_tool_secret="agent-tool-secret-123456", voice_token_secret="speech-token-secret-1234")
    formatter = ProviderSafeFormatter(JSONFormatter(), provider_secrets(settings))
    record = logging.LogRecord(
        "app.anything", logging.ERROR, __file__, 1,
        "failed with xi-test-key agent-tool-secret-123456 speech-token-secret-1234", None, None,
    )
    rendered = formatter.format(record)
    for secret in ("xi-test-key", "agent-tool-secret-123456", "speech-token-secret-1234"):
        assert secret not in rendered
    assert rendered.count("[REDACTED]") == 3


def test_zero_retention_setting_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_ZERO_RETENTION", "true")
    assert _settings().elevenlabs_zero_retention is True
    monkeypatch.setenv("ELEVENLABS_ZERO_RETENTION", "false")
    assert _settings().elevenlabs_zero_retention is False
    from app.services.voice import build_voice_provider

    monkeypatch.setenv("ELEVENLABS_ZERO_RETENTION", "true")
    assert build_voice_provider(_settings()).zero_retention is True


# Kept identical to WAKE_CASES in frontend/tests/voice_session.test.mjs.
WAKE_CASES = [
    ("Hey InfoTrust, when do polls open?", "when do polls open?", True),
    ("Hey, InfoTrust. When do polls open?", "When do polls open?", True),
    ("hey infotrust", "", True),
    ("Hey, InfoTrust.", "", True),
    ("InfoTrust", "", True),
    ("InfoTrust, who won?", "who won?", True),
    ("Info Trust, who won?", "who won?", True),
    ("Okay InfoTrust what is a PVC?", "what is a PVC?", True),
    ("Hi, Info-Trust!", "", True),
    ("did InfoTrust say the date?", "did InfoTrust say the date?", False),
    ("Hey, when do polls open?", "Hey, when do polls open?", False),
    ("Information about voting", "Information about voting", False),
    ("InfoTrustworthy sources", "InfoTrustworthy sources", False),
]


@pytest.mark.parametrize(("said", "rest", "present"), WAKE_CASES)
def test_the_wake_phrase_is_recognised_however_it_is_said(said, rest, present):
    settings = Settings(app_env="test", voice_wake_phrase="hey infotrust")
    assert voice_service.strip_wake_phrase(said, settings) == (rest, present)
