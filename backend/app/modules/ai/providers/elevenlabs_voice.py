"""ElevenLabs speech transport and Conversational AI session broker.

ElevenLabs provides the **voice**: speech-to-text in, text-to-speech out, and an
optional real-time Conversational AI agent. It never provides the answer or a
verdict: the browser and the server ask InfoTrust's grounded QA pipeline, and
only its validated answer text is spoken (bound by the ``speech_token`` in
``app.services.voice``).

Bounded, single-attempt HTTP calls with sanitised failures. No retries and no
fallback to on-device recognition or browser synthesis: a failure is a
``VoiceProviderError`` with a fixed code, and callers surface "voice
unavailable" instead of speaking something unvalidated.

Audio contract:
- transcription accepts the browser's MediaRecorder output (WebM/Opus, OGG,
  MP4, WAV) and sends it to Scribe unchanged;
- synthesis requests raw 16-bit little-endian PCM at 24 kHz (``pcm_24000``) so
  the service can check the spoken duration against the validated text before
  anything is played.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from .connections import client_for
from .voice import SynthesizedAudio, Transcript, VoiceProviderError

# Told which language to speak, v3 pronounces it as that language. Only what the live service
# has accepted is listed: its documentation also names Yoruba, but on 2026-12-27 it refused
# "yo" with HTTP 400 (unsupported_language), and then nothing is spoken at all. Igbo is on
# neither list, and eleven_multilingual_v2 does not accept the setting for these languages.
_SPOKEN_AS = {"eleven_v3": frozenset({"ha"})}
# Never spoken by ElevenLabs, whatever the settings say (owner, 2026-12-29): Igbo is on none of its lists, and
# its voices only guess at it.
_NEVER_SPOKEN = frozenset({"ig"})
# Scribe has no Pidgin of its own and writes it down as English.
_LISTENED_FOR_AS = {"pcm": "en"}
# Only these models can be told about more than one language.
_SEVERAL_LANGUAGES = frozenset({"scribe_v3"})
# A guess that the service itself thinks is more likely wrong than right is no guess.
_SURE = 0.5
# Scribe reports ISO 639-3-ish codes; the voice contract uses the app's codes.
_LANGUAGE_ALIASES = {
    "eng": "en", "en": "en",
    "hau": "ha", "ha": "ha",
    "yor": "yo", "yo": "yo",
    "ibo": "ig", "ig": "ig",
    "pcm": "pcm",
}

_MIME_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/flac": "flac",
    "audio/mpeg": "mp3",
    "audio/mp4": "mp4",
    "audio/aac": "aac",
}

PCM_SAMPLE_RATE_HZ = 24000
DEFAULT_TTS_OUTPUT_FORMAT = "pcm_24000"
CallObserver = Callable[[str, str, int | str], None]

logger = logging.getLogger(__name__)
# ElevenLabs error bodies carry a short machine code in ``detail.status``. Only
# a value of this shape is logged; free text (which could echo input) never is.
_PROVIDER_STATUS = re.compile(r"[a-z0-9_]{1,64}")
_ERROR_BODY_LIMIT = 4096


class ElevenLabsVoiceProvider:
    provider = "elevenlabs"

    def __init__(
        self,
        *,
        api_key: str,
        voice_id: str = "EXAVITQu4vr4xnSDxMaL",
        tts_model: str = "eleven_multilingual_v2",
        stt_model: str = "scribe_v3",
        base_url: str = "https://api.elevenlabs.io/v1",
        timeout_seconds: float = 30.0,
        max_response_bytes: int = 8 * 1024 * 1024,
        zero_retention: bool = False,
        key_terms: tuple[str, ...] = (),
        transport: httpx.BaseTransport | None = None,
        observer: CallObserver | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self.voice_id = voice_id
        # Same attribute name as the Gemini provider so the service can audit
        # which voice spoke without branching on provider type.
        self.tts_voice = voice_id
        self.tts_model = tts_model
        self.stt_model = stt_model
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.zero_retention = zero_retention
        # Words to listen for, at an extra price. Only scripts/voice_hearing.py tries them; InfoTrust sends none.
        self.key_terms = key_terms
        self.transport = transport
        # Hook (model, purpose, status) for call accounting; never sees content.
        self.observer = observer

    # --- public ---------------------------------------------------------

    def transcribe(self, audio: bytes, mime_type: str, language: str | None = None,
                   others: tuple[str, ...] = ()) -> Transcript:
        """What was said. ``language`` is the one to expect; ``others`` may be spoken as well.

        ``others`` is what lets somebody change the language in the middle of a conversation.
        A model that takes only one language is not told any when there are others, because
        it would then write everything down as that one.
        """
        if not self._api_key:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        extension = _MIME_EXTENSIONS.get(mime_type, "webm")
        files = {"file": (f"recording.{extension}", audio, mime_type)}
        data = {"model_id": self.stt_model, "tag_audio_events": "false"}
        if language and (not others or self.stt_model in _SEVERAL_LANGUAGES):
            expected = _LISTENED_FOR_AS.get(language, language)
            data["language_code"] = expected
            also = dict.fromkeys(_LISTENED_FOR_AS.get(code, code) for code in others)
            if also := [code for code in also if code != expected]:
                data["secondary_language_codes"] = also  # sent as one form field each
        if self.key_terms:
            data["keyterms"] = list(self.key_terms)
        body = self._request_json(
            "POST",
            "/speech-to-text",
            purpose="transcribe",
            params=self._privacy_params(),
            files=files,
            data=data,
        )
        text = body.get("text")
        if not isinstance(text, str):
            raise VoiceProviderError("MALFORMED_RESPONSE")
        detected = body.get("language_code")
        known = _LANGUAGE_ALIASES.get(str(detected).lower()) if detected else None
        odds = body.get("language_probability")
        sure = not isinstance(odds, int | float) or odds >= _SURE
        return Transcript(
            text=text.strip(),
            model=self.stt_model,
            language=known if sure else None,
            foreign=bool(detected) and known is None,
            unsure=not sure,
        )

    def synthesize(self, text: str, language: str) -> SynthesizedAudio:
        if not self._api_key:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        if language in _NEVER_SPOKEN:
            raise VoiceProviderError("SPEECH_LANGUAGE_UNSUPPORTED")
        payload = {"text": text, "model_id": self.tts_model}
        if language in _SPOKEN_AS.get(self.tts_model, ()):
            payload["language_code"] = language
        audio = self._request_bytes(
            "POST",
            f"/text-to-speech/{self.voice_id}",
            purpose="speak",
            params={"output_format": DEFAULT_TTS_OUTPUT_FORMAT, **self._privacy_params()},
            json_body=payload,
        )
        if not audio:
            raise VoiceProviderError("EMPTY_RESPONSE")
        # Raw PCM has no header, so an odd length cannot be valid 16-bit audio.
        if len(audio) % 2:
            raise VoiceProviderError("MALFORMED_RESPONSE")
        return SynthesizedAudio(pcm=audio, sample_rate_hz=PCM_SAMPLE_RATE_HZ, model=self.tts_model)

    def _privacy_params(self) -> dict[str, str]:
        """``enable_logging=false`` requests Zero Retention Mode (enterprise only).

        Without it ElevenLabs applies the account's default history retention.
        It is sent only when the deployment opts in, because an ordinary account
        is not entitled to it.
        """
        return {"enable_logging": "false"} if self.zero_retention else {}

    def agent_signed_url(self, agent_id: str) -> dict:
        """A short-lived signed WebSocket URL for the browser's ConvAI session."""
        if not self._api_key:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        if not agent_id:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        body = self._request_json(
            "GET",
            "/convai/conversation/get-signed-url",
            purpose="agent_session",
            params={"agent_id": agent_id},
        )
        signed_url = body.get("signed_url") or body.get("url")
        if not isinstance(signed_url, str) or not signed_url.startswith("wss://"):
            raise VoiceProviderError("MALFORMED_RESPONSE")
        return {"signed_url": signed_url, "agent_id": agent_id}

    # --- transport ------------------------------------------------------

    def _log_rejection(self, purpose: str, response: httpx.Response) -> None:
        """Record why the provider refused, without content or credentials.

        Logged: purpose, HTTP status, ElevenLabs' ``detail.status`` code and
        whether zero retention was requested. Never the response text, the
        request (audio, text, transcript) or the key.
        """
        logger.warning(
            "voice.provider.rejected",
            extra={
                "voice": {
                    "provider": self.provider,
                    "purpose": purpose,
                    "http_status": response.status_code,
                    "provider_status": _provider_status(response),
                    "zero_retention": self.zero_retention,
                }
            },
        )

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        purpose: str,
        params: dict | None = None,
        json_body: dict | None = None,
        files: dict | None = None,
        data: dict | None = None,
    ) -> dict:
        raw = self._request(
            method,
            path,
            purpose=purpose,
            params=params,
            json_body=json_body,
            files=files,
            data=data,
        )
        try:
            body = json.loads(raw)
        except ValueError:
            raise VoiceProviderError("MALFORMED_RESPONSE") from None
        if not isinstance(body, dict):
            raise VoiceProviderError("MALFORMED_RESPONSE")
        return body

    def _request_bytes(
        self,
        method: str,
        path: str,
        *,
        purpose: str,
        params: dict | None = None,
        json_body: dict | None = None,
    ) -> bytes:
        return self._request(
            method, path, purpose=purpose, params=params, json_body=json_body
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        purpose: str,
        params: dict | None = None,
        json_body: dict | None = None,
        files: dict | None = None,
        data: dict | None = None,
    ) -> bytes:
        if not self._api_key:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        status: int | str = "error"
        try:
            with client_for(self.transport, self.timeout_seconds) as (client, seconds):
                request = client.build_request(
                    method,
                    f"{self._base_url}{path}",
                    headers={"xi-api-key": self._api_key},
                    params=params,
                    json=json_body,
                    files=files,
                    data=data,
                    timeout=seconds,
                )
                response = client.send(request, stream=True)
                try:
                    status = response.status_code
                    if not 200 <= response.status_code < 300:
                        self._log_rejection(purpose, response)
                    if response.status_code == 401:
                        raise VoiceProviderError("CONFIGURATION_ERROR")
                    if response.status_code in (402, 403):
                        # The key is valid but the voice/feature is not on this plan,
                        # or the key lacks the scope. Never retried.
                        raise VoiceProviderError("PROVIDER_VOICE_FORBIDDEN")
                    if response.status_code == 429:
                        raise VoiceProviderError("RATE_LIMIT", True)
                    if response.status_code == 408:
                        raise VoiceProviderError("PROVIDER_TIMEOUT", True)
                    if response.status_code >= 500:
                        raise VoiceProviderError("PROVIDER_UNAVAILABLE", True)
                    if not 200 <= response.status_code < 300:
                        raise VoiceProviderError("PROVIDER_REJECTED")
                    payload = bytearray()
                    for chunk in response.iter_bytes():
                        if len(payload) + len(chunk) > self.max_response_bytes:
                            raise VoiceProviderError("RESPONSE_TOO_LARGE")
                        payload.extend(chunk)
                finally:
                    response.close()
        except httpx.TimeoutException:
            status = "timeout"
            raise VoiceProviderError("PROVIDER_TIMEOUT", True) from None
        except httpx.HTTPError:
            status = "network_error"
            raise VoiceProviderError("PROVIDER_UNAVAILABLE", True) from None
        finally:
            if self.observer is not None:
                model = {
                    "transcribe": self.stt_model,
                    "speak": self.tts_model,
                }.get(purpose, "elevenlabs")
                self.observer(model, purpose, status)
        if not payload:
            raise VoiceProviderError("EMPTY_RESPONSE")
        return bytes(payload)


def _provider_status(response: httpx.Response) -> str:
    """ElevenLabs' short error code from a non-2xx body, or a fixed placeholder."""
    raw = bytearray()
    try:
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw) > _ERROR_BODY_LIMIT:
                return "unreadable"
        body = json.loads(bytes(raw))
    except (httpx.HTTPError, ValueError):
        return "unreadable"
    detail = body.get("detail") if isinstance(body, dict) else None
    status = detail.get("status") if isinstance(detail, dict) else None
    if isinstance(status, str) and _PROVIDER_STATUS.fullmatch(status):
        return status
    return "unrecognised"
