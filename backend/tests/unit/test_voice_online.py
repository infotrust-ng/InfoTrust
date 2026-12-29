"""Online-only voice: token binding, limits, unavailable state, no answers in transcribe."""

from __future__ import annotations

import base64
import io
import json
import uuid
import wave
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1 import voice as voice_api
from app.core.config import Settings, get_settings
from app.main import app
from app.modules.ai.prepared_texts import PREPARED
from app.modules.ai.providers.qa import MockQAProvider
from app.modules.ai.providers.voice import GeminiVoiceProvider, speak_prompt
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import QuestionInput
from app.modules.ai.question_match import match_question
from app.modules.ai.spoken_answer import spoken_answer
from app.modules.ai.spoken_language import words_of
from app.services import voice as voice_service
from app.services.speech_cache import SpeechCache, speech_key


ENGLISH_ONLY = {f"voice_speak_{name}": False for name in ("pidgin", "hausa", "yoruba", "igbo")}


def _settings(**overrides) -> Settings:
    values = dict.fromkeys(ENGLISH_ONLY, True) | dict(
        app_env="test",
        enable_dev_auth=True,
        jwt_dev_secret="test-secret",
        elevenlabs_api_key="test-key-not-real",
        voice_token_secret="voice-test-secret",
        voice_computer_languages="en,pcm,ha,yo",
    )
    values.update(overrides)
    return Settings(**values)


def _wav(seconds: float, rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(b"\x00\x01" * int(seconds * rate))
    return buffer.getvalue()


class _Recorder:
    def __init__(self, handler):
        self.requests: list[dict] = []
        self.handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        return self.handler(request)


def _text_reply(text: str):
    return lambda _request: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}
    )


def _audio_reply(_request):
    pcm = b"\x00\x00" * 2400
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {
        "mimeType": "audio/L16;codec=pcm;rate=24000",
        "data": base64.b64encode(pcm).decode(),
    }}]}, "finishReason": "STOP"}]})


@pytest.fixture
def client_with(monkeypatch):
    def make(handler=None, **settings_overrides):
        settings = _settings(**settings_overrides)
        recorder = _Recorder(handler or _text_reply("hello"))
        # Any service will do: these tests are about what InfoTrust does with its words and its sound.
        provider = GeminiVoiceProvider(
            api_key="test-key-not-real",
            transcribe_model=settings.gemini_transcribe_model,
            tts_model=settings.gemini_tts_model,
            transport=httpx.MockTransport(recorder),
        )
        app.dependency_overrides[get_settings] = lambda: settings
        monkeypatch.setattr(voice_api, "get_voice_provider", lambda _settings: provider)
        return TestClient(app), settings, recorder

    yield make
    app.dependency_overrides.clear()


# --- token binding -------------------------------------------------------------


def test_token_round_trip_and_tamper_rejection():
    settings = _settings()
    token = voice_service.mint_speech_token("Polls open at 8:30 am.", "en", settings)
    assert voice_service.verify_speech_token("Polls open at 8:30 am.", "en", token, settings)
    assert not voice_service.verify_speech_token("Polls open at 9:30 am.", "en", token, settings)
    assert not voice_service.verify_speech_token("Polls open at 8:30 am.", "ha", token, settings)
    assert not voice_service.verify_speech_token("Polls open at 8:30 am.", "en", token + "x", settings)
    assert not voice_service.verify_speech_token("Polls open at 8:30 am.", "en", "v1.9999999999.abc", settings)
    other = _settings(voice_token_secret="another-secret")
    assert not voice_service.verify_speech_token("Polls open at 8:30 am.", "en", token, other)


def test_token_expires():
    settings = _settings(voice_token_ttl_seconds=60)
    token = voice_service.mint_speech_token("Text.", "en", settings, now=1000)
    assert voice_service.verify_speech_token("Text.", "en", token, settings, now=1059)
    assert not voice_service.verify_speech_token("Text.", "en", token, settings, now=1061)


def test_token_derived_from_provider_key_when_no_dedicated_secret():
    settings = _settings(voice_token_secret="")
    token = voice_service.mint_speech_token("Text.", "en", settings)
    assert token and voice_service.verify_speech_token("Text.", "en", token, settings)
    assert voice_service.mint_speech_token("Text.", "en", _settings(voice_token_secret="", elevenlabs_api_key="", gemini_api_key="g")) is None


def _mock_answer():
    pipeline = QuestionAnsweringPipeline(MockQAProvider(), allow_mock=True)
    question = QuestionInput(
        question_id=uuid.uuid4(), text="When do polling units open in Lagos?",
        selected_language="en", entered_by="voice", transcript_confirmed=True,
        asked_at=datetime.now(UTC), correlation_id=str(uuid.uuid4()),
    )
    return pipeline.answer(pipeline.prepare(question), [])


def test_speech_binding_covers_exact_display_text():
    response = _mock_answer()
    settings = _settings()
    binding = voice_service.speech_binding(response, settings)
    assert binding["text"] == response.display_text
    assert voice_service.verify_speech_token(
        binding["text"], binding["language"], binding["speech_token"], settings
    )
    # A spoken question gets the short script, signed in the same way.
    short = voice_service.speech_binding(response, settings, conversation=True)
    assert short["text"] == spoken_answer(response) != response.display_text
    assert voice_service.verify_speech_token(short["text"], short["language"], short["speech_token"], settings)
    assert voice_service.speech_binding(response, _settings(elevenlabs_api_key="")) is None
    assert voice_service.speech_binding(response, _settings(voice_speak_english=False)) is None


def test_qa_endpoint_returns_no_speech_binding_when_voice_unconfigured():
    settings = _settings(elevenlabs_api_key="", ai_mock_mode=True)
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        res = TestClient(app).post("/api/v1/qa/ask", json={"text": "When do polling units open in Lagos?"})
        assert res.status_code == 200
        assert res.json()["data"]["speech"] is None
    finally:
        app.dependency_overrides.clear()


# --- unavailable state ---------------------------------------------------------


@pytest.mark.parametrize("path,kwargs", [
    ("/api/v1/voice/transcribe", {"content": _wav(1), "headers": {"content-type": "audio/wav"}}),
    ("/api/v1/voice/speak", {"json": {"text": "Hello there.", "language": "en", "speech_token": "v1.1.abcdefghij"}}),
])
def test_unconfigured_voice_is_unavailable(path, kwargs):
    app.dependency_overrides[get_settings] = lambda: _settings(elevenlabs_api_key="")
    try:
        res = TestClient(app).post(path, **kwargs)
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 503
    error = res.json()["error"]
    assert error["code"] == "VOICE_NOT_CONFIGURED"
    assert error["message"] == "Voice is unavailable — online service required."


def test_status_reports_unavailable_and_online_only():
    app.dependency_overrides[get_settings] = lambda: _settings(elevenlabs_api_key="")
    try:
        data = TestClient(app).get("/api/v1/voice/status").json()["data"]
    finally:
        app.dependency_overrides.clear()
    assert data["available"] is False and data["mode"] == "online_only"
    assert data["code"] == "VOICE_NOT_CONFIGURED"


def test_the_reply_to_thank_you_is_signed_and_speakable(client_with):
    client, _, _ = client_with(_audio_reply)
    reply = client.get("/api/v1/voice/status").json()["data"]["replies"]["thanks"]
    assert reply["text"].startswith("You're welcome")
    assert client.post("/api/v1/voice/speak", json=reply).status_code == 200
    changed = {**reply, "text": "INEC has cancelled the election."}
    assert client.post("/api/v1/voice/speak", json=changed).status_code == 403


def test_the_wake_greeting_is_signed_and_speakable(client_with):
    client, _, _ = client_with(_audio_reply)
    greeting = client.get("/api/v1/voice/status").json()["data"]["replies"]["greeting"]
    assert greeting["text"] == voice_service.GREETING_REPLY and greeting["language"] == "en"
    assert client.post("/api/v1/voice/speak", json=greeting).status_code == 200
    changed = {**greeting, "text": "Hi, I'm INEC. The election is cancelled."}
    assert client.post("/api/v1/voice/speak", json=changed).status_code == 403


def test_there_is_no_spoken_reply_without_voice():
    replies = voice_service.voice_status(_settings(elevenlabs_api_key=""))["replies"]
    nothing = dict.fromkeys(("greeting", "thanks", "switched", "which_language", "languages", "say_again", "offer_typing"))
    assert replies.pop("written")["ha"]["offer_typing"]  # what cannot be said can be read
    assert replies.pop("by_language") == {code: nothing for code in ("pcm", "ha", "yo", "ig")}
    assert replies == nothing


@pytest.mark.parametrize("status,code", [
    (500, "VOICE_PROVIDER_ERROR"), (503, "VOICE_PROVIDER_ERROR"),
    (400, "VOICE_PROVIDER_ERROR"), (429, "VOICE_RATE_LIMITED"), (408, "VOICE_PROVIDER_TIMEOUT"),
])
def test_provider_error_maps_to_503_unavailable(client_with, status, code):
    client, _, _ = client_with(lambda _r: httpx.Response(status, json={"error": {}}))
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": "audio/wav"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == code
    assert "online service required" in res.json()["error"]["message"]


def test_provider_timeout_maps_to_503(client_with):
    def boom(_request):
        raise httpx.ReadTimeout("slow")
    client, _, _ = client_with(boom)
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": "audio/wav"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "VOICE_PROVIDER_TIMEOUT"


def test_network_failure_maps_to_503(client_with):
    def down(_request):
        raise httpx.ConnectError("offline")
    client, _, _ = client_with(down)
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": "audio/wav"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "VOICE_PROVIDER_ERROR"


# --- transcription limits and transcript-only --------------------------------------


def test_upload_size_cap(client_with):
    client, _, recorder = client_with(voice_max_upload_bytes=10_000)
    res = client.post("/api/v1/voice/transcribe", content=b"\x00" * 10_001,
                      headers={"content-type": "audio/webm"}, params={"duration_ms": 1000})
    assert res.status_code == 413 and res.json()["error"]["code"] == "AUDIO_TOO_LARGE"
    assert recorder.requests == []


def test_duration_cap_from_wav_header(client_with):
    client, _, recorder = client_with(voice_max_duration_ms=2000)
    res = client.post("/api/v1/voice/transcribe", content=_wav(3), headers={"content-type": "audio/wav"},
                      params={"duration_ms": 100})  # a lying client header does not help
    assert res.status_code == 413 and res.json()["error"]["code"] == "AUDIO_TOO_LONG"
    assert recorder.requests == []


def test_duration_required_and_capped_for_compressed_audio(client_with):
    client, _, recorder = client_with(voice_max_duration_ms=2000)
    body = b"\x1a\x45\xdf\xa3" + b"\x00" * 500
    missing = client.post("/api/v1/voice/transcribe", content=body, headers={"content-type": "audio/webm"})
    assert missing.status_code == 400 and missing.json()["error"]["code"] == "AUDIO_DURATION_REQUIRED"
    too_long = client.post("/api/v1/voice/transcribe", content=body,
                           headers={"content-type": "audio/webm;codecs=opus"}, params={"duration_ms": 2500})
    assert too_long.status_code == 413 and too_long.json()["error"]["code"] == "AUDIO_TOO_LONG"
    assert recorder.requests == []


@pytest.mark.parametrize("mime", ["text/plain", "application/json", "video/mp4", "image/png", ""])
def test_mime_validation(client_with, mime):
    client, _, recorder = client_with()
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": mime})
    assert res.status_code in (415, 422)
    if res.status_code == 415:
        assert res.json()["error"]["code"] == "UNSUPPORTED_AUDIO_TYPE"
    assert recorder.requests == []


def test_transcribe_returns_transcript_only_and_never_answers(client_with, monkeypatch):
    from app.api.v1 import qa as qa_api

    def no_answers(*_args, **_kwargs):
        raise AssertionError("transcription must never run question answering")

    monkeypatch.setattr(qa_api, "get_qa_pipeline", no_answers)
    client, _, recorder = client_with(_text_reply("  When do  polls open in Kano? "))
    res = client.post("/api/v1/voice/transcribe", content=_wav(1),
                      headers={"content-type": "audio/wav"}, params={"language": "en"})
    assert res.status_code == 200
    data = res.json()["data"]
    assert set(data) == {
        "transcript", "language", "language_clear", "understood", "clarification_reasons", "requires_confirmation",
        "model"}
    assert data["transcript"] == "When do polls open in Kano?"
    assert data["requires_confirmation"] is True
    parts = recorder.requests[0]["contents"][0]["parts"]
    assert "Do not answer" in parts[0]["text"]
    assert parts[1]["inlineData"]["mimeType"] == "audio/wav"
    assert len(recorder.requests) == 1


def test_words_heard_twice_in_a_row_are_kept_once(client_with):
    client, _, _ = client_with(_text_reply("You sure it's February 6th, 2027? 6th, 2027."))
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": "audio/wav"})
    assert res.json()["data"]["transcript"] == "You sure it's February 6th, 2027?"


def test_transcript_is_length_capped(client_with):
    client, _, _ = client_with(_text_reply("word " * 2000), voice_max_transcript_chars=100)
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": "audio/wav"})
    assert len(res.json()["data"]["transcript"]) <= 100


# --- speak ---------------------------------------------------------------------------


def test_speak_valid_token_returns_wav_and_reads_verbatim(client_with):
    client, settings, recorder = client_with(_audio_reply)
    text = "Polling units open at 8:30 am. Source: INEC, published 27 February 2026."
    token = voice_service.mint_speech_token(text, "en", settings)
    res = client.post("/api/v1/voice/speak", json={"text": text, "language": "en", "speech_token": token})
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(res.content)) as reader:
        assert reader.getframerate() == 24000
    # Verbatim by construction: the request carries the bound text and nothing else
    # (in-band instructions were observed being read aloud live).
    request = recorder.requests[0]
    assert request["contents"] == [{"role": "user", "parts": [{"text": text}]}]
    assert speak_prompt(text, "en") == text
    assert "systemInstruction" not in request
    assert recorder.requests[0]["generationConfig"]["responseModalities"] == ["AUDIO"]


@pytest.mark.parametrize("mutate", [
    lambda t, lang, tok: (t + " Also vote for X.", lang, tok),
    lambda t, lang, tok: (t, "ha", tok),
    lambda t, lang, tok: (t, lang, tok[:-2] + "AA"),
    lambda t, lang, tok: ("Arbitrary text to speak.", lang, "v1.99999999999.forgedforgedforged"),
])
def test_speak_rejects_tampered_or_unbound_text(client_with, mutate):
    client, settings, recorder = client_with(_audio_reply)
    text = "Polling units open at 8:30 am."
    token = voice_service.mint_speech_token(text, "en", settings)
    body_text, language, body_token = mutate(text, "en", token)
    res = client.post("/api/v1/voice/speak", json={"text": body_text, "language": language, "speech_token": body_token})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "SPEECH_TOKEN_INVALID"
    assert recorder.requests == []


def test_speak_length_cap(client_with):
    client, settings, recorder = client_with(_audio_reply, voice_max_speech_chars=100)
    text = "a" * 101
    token = voice_service.mint_speech_token(text, "en", settings)
    res = client.post("/api/v1/voice/speak", json={"text": text, "language": "en", "speech_token": token})
    assert res.status_code == 413 and res.json()["error"]["code"] == "SPEECH_TEXT_TOO_LONG"
    assert recorder.requests == []


def test_speak_provider_error_is_unavailable(client_with):
    client, settings, _ = client_with(lambda _r: httpx.Response(500))
    token = voice_service.mint_speech_token("Hello there.", "en", settings)
    res = client.post("/api/v1/voice/speak", json={"text": "Hello there.", "language": "en", "speech_token": token})
    assert res.status_code == 503 and res.json()["error"]["code"] == "VOICE_PROVIDER_ERROR"


def test_speak_disabled_language_rejected(client_with):
    client, settings, recorder = client_with(_audio_reply, **ENGLISH_ONLY)
    token = voice_service.mint_speech_token("Sannu.", "ha", settings)
    res = client.post("/api/v1/voice/speak", json={"text": "Sannu.", "language": "ha", "speech_token": token})
    assert res.status_code == 422 and res.json()["error"]["code"] == "SPEECH_LANGUAGE_UNSUPPORTED"
    assert recorder.requests == []


def test_speak_rejects_implausibly_long_audio(client_with):
    def padded(_request):
        pcm = b"\x00\x00" * 24000 * 20  # 20 s of audio for a 30-character answer
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode(),
        }}]}}]})

    client, settings, _ = client_with(padded)
    text = "Polling units open at 8:30 am."
    token = voice_service.mint_speech_token(text, "en", settings)
    res = client.post("/api/v1/voice/speak", json={"text": text, "language": "en", "speech_token": token})
    assert res.status_code == 503 and res.json()["error"]["code"] == "VOICE_OUTPUT_UNVERIFIED"


def test_plausible_duration_bounds():
    assert voice_service.plausible_speech_duration("x" * 60, 3.3)
    assert voice_service.plausible_speech_duration("x" * 95, 8.74)
    assert not voice_service.plausible_speech_duration("x" * 60, 13.8)
    assert not voice_service.plausible_speech_duration("x" * 95, 22.5)


# --- owner language policy (2026-12-11) -------------------------------------


def test_only_english_is_spoken_unless_a_language_is_switched_on():
    """Owner, 2026-12-28: no native speaker has passed the others."""
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="x")
    assert settings.voice_speech_languages == ["en"]
    status = voice_service.voice_status(settings)
    assert (status["speech_languages"], status["experimental_languages"]) == (["en"], [])
    assert all(binding is None for replies in status["replies"]["by_language"].values() for binding in replies.values())


@pytest.mark.parametrize("name,code", [("pidgin", "pcm"), ("hausa", "ha"), ("yoruba", "yo"), ("igbo", "ig")])
def test_each_voice_has_its_own_switch_and_stays_experimental(monkeypatch, name, code):
    monkeypatch.setenv(f"VOICE_SPEAK_{name.upper()}", "true")
    status = voice_service.voice_status(Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="x"))
    assert (status["speech_languages"], status["experimental_languages"]) == (["en", code], [code])


@pytest.fixture
def all_recorded(monkeypatch):
    """As if a native speaker had recorded every sentence there is to record."""
    monkeypatch.setattr(voice_service, "is_recorded", lambda *_: True)


def test_the_list_of_languages_does_not_promise_a_voice_that_is_off(all_recorded):
    def said(**switches):
        replies = voice_service.voice_status(_settings(**switches))["replies"]
        return replies["languages"]["text"], [code for code, own in replies["by_language"].items() if own["languages"]]

    # Igbo has recordings here, but no computer's voice for any other answer.
    text, own = said()
    assert "I speak English, Pidgin, Hausa and Yoruba, and answer in writing in the others." in text and own == ["pcm", "ha", "yo", "ig"]
    text, own = said(**ENGLISH_ONLY)
    assert "I speak English, and answer in writing in the others." in text and own == []
    text, own = said(**ENGLISH_ONLY | {"voice_speak_hausa": True, "voice_speak_pidgin": True})
    # In their own words the list promises no voice at all, so it may be said.
    assert "I speak English, Pidgin and Hausa, and answer" in text and own == ["pcm", "ha"]
    text, own = said(**ENGLISH_ONLY | {"voice_speak_hausa": True, "voice_computer_languages": "en"})
    assert "I speak English, and answer in writing in the others." in text and own == ["ha"]


def test_a_language_whose_voice_is_off_is_still_listened_to(client_with):
    client, _, recorder = client_with(_text_reply("Yaushe ne zaɓen gwamna?"), **ENGLISH_ONLY)
    res = client.post("/api/v1/voice/transcribe?language=ha", content=_wav(1), headers={"content-type": "audio/wav"})
    assert res.status_code == 200 and res.json()["data"]["language"] == "ha" and len(recorder.requests) == 1


@pytest.mark.parametrize(("language", "model"), [
    ("en", "eleven_multilingual_v2"), ("pcm", "eleven_multilingual_v2"), ("ha", "eleven_v3"), ("yo", "eleven_v3")])
def test_elevenlabs_alone_hears_and_speaks_whatever_other_keys_there_are(language, model):
    both = _settings(gemini_api_key="g", spitch_api_key="s")
    listener, speaker = voice_api.get_voice_provider(both), voice_api.get_speech_provider(both, language)
    assert (listener.provider, listener.stt_model) == ("elevenlabs", "scribe_v3")
    assert (speaker.provider, speaker.tts_model, getattr(speaker, "backup", None)) == ("elevenlabs", model, None)


def test_google_never_takes_the_place_of_the_voice_service():
    google_only = _settings(elevenlabs_api_key="", gemini_api_key="g")
    assert not voice_service.voice_configured(google_only)
    status = voice_service.voice_status(google_only)
    assert (status["available"], status["provider"], status["code"]) == (False, None, "VOICE_NOT_CONFIGURED")
    for language in (None, "en", "pcm", "ha", "yo", "ig"):
        with pytest.raises(voice_service.VoiceUnavailable):
            voice_service.build_voice_provider(google_only, language)


def test_when_hearing_fails_nobody_else_is_asked(client_with):
    client, _, recorder = client_with(lambda _request: httpx.Response(503), gemini_api_key="g", spitch_api_key="s")
    res = client.post("/api/v1/voice/transcribe?hint=ha", content=_wav(1), headers={"content-type": "audio/wav"})
    assert res.status_code == 503 and res.json()["error"]["code"] == "VOICE_PROVIDER_ERROR"
    assert 1 <= len(recorder.requests) <= 2


# --- Igbo -----------------------------------------------------------------------


@pytest.mark.parametrize("named", ["ig", "en,ig", "en, pcm, ha, yo, ig"])
def test_no_setting_can_let_a_computer_speak_igbo(named):
    with pytest.raises(ValidationError):
        _settings(voice_computer_languages=named)


def test_an_igbo_answer_is_only_ever_shown_unless_somebody_recorded_it(client_with, monkeypatch):
    client, settings, recorder = client_with(_audio_reply)
    text = "Ntuli aka ga-adị n'abalị 16 nke Jenụwarị 2027."
    assert settings.voice_speak_igbo and voice_service.bind_speech(text, "ig", settings) is None
    # Not even with a signature that was made some other way.
    token = voice_service.mint_speech_token(text, "ig", settings)
    asked = {"text": text, "language": "ig", "speech_token": token}
    assert client.post("/api/v1/voice/speak", json=asked).status_code == 422 and not recorder.requests
    recorded = PREPARED["president"].say["ig"]
    monkeypatch.setattr(voice_service, "is_recorded", lambda *_: True)
    monkeypatch.setattr(voice_service, "recorded_speech", lambda *_: b"a person")
    binding = voice_service.bind_speech(recorded, "ig", settings)
    assert client.post("/api/v1/voice/speak", json=binding).content == b"a person" and not recorder.requests


# --- the five questions to tap ----------------------------------------------------


def test_the_status_lists_the_five_questions_in_each_language():
    prepared = voice_service.voice_status(_settings())["prepared"]
    assert list(prepared) == ["en", "pcm", "ha", "yo", "ig"]
    for language, offered in prepared.items():
        assert offered["questions"] == [question.ask[language][0] for question in PREPARED.values()] and len(offered["questions"]) == 5
        assert offered["yes"] and offered["no"] and offered["yes"] != offered["no"]
        if language != "en":  # a tap asks exactly the prepared question, so nothing is asked back
            assert all(match_question(question, language).exact for question in offered["questions"])


@pytest.mark.parametrize("words,language,clear", [
    ("When is the governorship election?", "en", True),
    ("Lagos", None, False),  # this service reported no language, and a place name says nothing
])
def test_a_transcript_says_whether_its_language_is_clear(client_with, words, language, clear):
    client, _, _ = client_with(_text_reply(words))
    res = client.post("/api/v1/voice/transcribe", content=_wav(1), headers={"content-type": "audio/wav"})
    assert (res.json()["data"]["language"], res.json()["data"]["language_clear"]) == (language, clear)


def test_fixed_replies_are_signed_in_every_language(all_recorded):
    settings = _settings()
    replies = voice_service.voice_status(settings)["replies"]
    assert replies["switched"]["text"] == voice_service.SWITCHED_REPLY
    replies = replies["by_language"]
    assert set(replies) == {"pcm", "ha", "yo", "ig"}
    for code, pair in replies.items():
        assert set(pair) == {"greeting", "thanks", "switched", "which_language", "languages", "say_again", "offer_typing"}
        # Nobody is asked to record a greeting: it is said in English, before the language is known.
        assert [key for key, binding in pair.items() if binding is None] == (["greeting"] if code == "ig" else [])
        for binding in filter(None, pair.values()):
            assert binding["language"] == code
            assert voice_service.verify_speech_token(binding["text"], code, binding["speech_token"], settings)


def test_only_the_list_names_a_language(all_recorded):
    """InfoTrust may hear itself. What it says with the microphone open must not sound like a request."""
    replies = voice_service.voice_status(_settings())["replies"]
    replies.pop("written")
    versions = [*replies.pop("by_language").values(), replies]
    names = {"english", "turanci", "bekee", "oyinbo", "geesi", "pidgin", "hausa", "yoruba", "yarbanci", "igbo"}
    for version in versions:
        for key, binding in version.items():
            if binding is None:  # the Igbo greeting, which is never said
                continue
            named = names & set(words_of(binding["text"]))
            assert len(named) == 5 if key == "languages" else not named, binding["text"]
    assert replies["greeting"]["text"] == "Hi, I'm InfoTrust. Which language would you like to speak?"


# --- reusing spoken audio ------------------------------------------------------------


def _speak(client, settings, text="Polling units open at 8:30 am.", language="en", token=None):
    token = token or voice_service.mint_speech_token(text, language, settings)
    return client.post("/api/v1/voice/speak", json={"text": text, "language": language, "speech_token": token})


def test_the_same_words_are_spoken_once_and_reused(client_with, monkeypatch):
    client, settings, recorder = client_with(_audio_reply)
    first = _speak(client, settings)
    assert first.status_code == 200 and first.headers["x-speech-reused"] == "false"

    # A reused copy needs no speech service at all, so it never waits for a slot.
    def no_slot(_settings):
        raise AssertionError("a reused answer must not take a provider slot")

    monkeypatch.setattr(voice_api, "provider_slot", no_slot)
    second = _speak(client, settings)
    assert second.status_code == 200 and second.headers["x-speech-reused"] == "true"
    assert second.content == first.content
    assert len(recorder.requests) == 1


def test_reused_audio_still_needs_a_valid_token(client_with):
    client, settings, recorder = client_with(_audio_reply)
    assert _speak(client, settings).status_code == 200
    token = voice_service.mint_speech_token("Polling units open at 8:30 am.", "en", settings)
    res = _speak(client, settings, token=token[:-2] + "AA")
    assert res.status_code == 403 and res.json()["error"]["code"] == "SPEECH_TOKEN_INVALID"
    assert len(recorder.requests) == 1


def test_different_words_or_language_are_spoken_afresh(client_with):
    client, settings, recorder = client_with(_audio_reply)
    assert _speak(client, settings).status_code == 200
    assert _speak(client, settings, text="Polling units open at 8:30 am!").status_code == 200
    assert _speak(client, settings, language="pcm").status_code == 200
    assert len(recorder.requests) == 3


def test_audio_that_failed_its_check_is_never_kept(client_with):
    def padded(_request):
        pcm = b"\x00\x00" * 24000 * 20
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode(),
        }}]}}]})

    client, settings, recorder = client_with(padded)
    assert _speak(client, settings).status_code == 503
    assert _speak(client, settings).status_code == 503
    assert len(recorder.requests) == 2


def test_reuse_can_be_turned_off(client_with):
    client, settings, recorder = client_with(_audio_reply, voice_audio_cache_mb=0)
    assert _speak(client, settings).headers["x-speech-reused"] == "false"
    assert _speak(client, settings).headers["x-speech-reused"] == "false"
    assert len(recorder.requests) == 2


def test_a_new_voice_or_model_never_reuses_old_audio():
    base = speech_key("elevenlabs", "eleven_multilingual_v2", "voice-a", "en", "Hello.")
    assert base == speech_key("elevenlabs", "eleven_multilingual_v2", "voice-a", "en", "Hello.")
    assert base != speech_key("elevenlabs", "eleven_multilingual_v2", "voice-b", "en", "Hello.")
    assert base != speech_key("elevenlabs", "eleven_flash_v2_5", "voice-a", "en", "Hello.")
    assert base != speech_key("gemini", "eleven_multilingual_v2", "voice-a", "en", "Hello.")
    assert base != speech_key("elevenlabs", "eleven_multilingual_v2", "voice-a", "pcm", "Hello.")


def test_the_cache_keeps_to_its_size_and_age():
    now = [0.0]
    cache = SpeechCache(max_bytes=100, max_age_seconds=60, clock=lambda: now[0])
    cache.put("a", b"x" * 20)
    cache.put("b", b"x" * 20)
    cache.get("a")  # used recently, so "b" goes first
    for key in "cdef":
        cache.put(key, b"x" * 20)
    assert cache.get("b") is None and cache.get("a") is not None
    assert len(cache) == 5

    cache.put("huge", b"x" * 26)  # over a quarter of the cache: not kept
    assert cache.get("huge") is None

    now[0] = 61
    assert cache.get("a") is None
