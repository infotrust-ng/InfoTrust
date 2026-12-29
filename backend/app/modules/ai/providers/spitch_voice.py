"""Spitch (spitch.app): hearing and speaking Pidgin, Hausa, Yoruba and Igbo.

Read on 2026-12-29: https://developers.spitch.app/docs (speech, transcription, voices, files, limits) and its
``openapi.json`` 0.1.53. What matters here:

- It must be told the language. Without one it uses "automatic language handling", which is not explained,
  so this class refuses to listen then. Another service, or the person, has to say which language it is.
- It asks for ISO 639 codes and names four Pidgin voices, but no page says which code Pidgin has, or that it
  hears Pidgin at all. ISO 639 has "pcm" for Nigerian Pidgin. ``SPITCH_PIDGIN_CODE`` changes it. NOT YET TRIED.
- ``special_words`` are names and terms to listen for, separated by commas.
- ``X-Data-Retention: false`` asks it to keep no generated speech. It keeps a log of requests for 30 days. How
  long a recording that was sent to be written down is kept is not stated.

One attempt with a short time limit, and a fixed code for each failure: the usual service then takes over
(``app.services.voice``). Nothing a person said, and no key, is ever logged.
"""

from __future__ import annotations

import json
import logging

import httpx

from .connections import client_for
from .elevenlabs_voice import _MIME_EXTENSIONS, CallObserver
from .voice import SynthesizedAudio, Transcript, VoiceProviderError

logger = logging.getLogger(__name__)

LANGUAGES = ("pcm", "ha", "yo", "ig")
# The usual service is waiting to take over, so nobody should wait long for this one. Not yet measured.
PATIENCE_SECONDS = 8.0
PCM_SAMPLE_RATE_HZ = 24_000  # the only one that it makes
_CODES = {"pcm": "pcm", "ha": "ha", "yo": "yo", "ig": "ig"}

_EVERYWHERE = ("InfoTrust", "INEC", "PVC", "BVAS", "IReV")
# No word for "not" is in here: one that nobody said must never be suggested. Each is spelt as in
# ``prepared_texts`` and ``local_phrases`` (see the tests). NOT YET NATIVE-REVIEWED.
SPECIAL_WORDS: dict[str, tuple[str, ...]] = {
    "pcm": (*_EVERYWHERE, "polling unit", "presidential election", "governorship election", "voting", "fingerprint"),
    "ha": (*_EVERYWHERE, "zaɓe", "zaɓen shugaban ƙasa", "zaɓen gwamna", "ƙuri'a", "rumfunan zaɓe"),
    "yo": (*_EVERYWHERE, "ìdìbò", "ìdìbò ààrẹ", "ìdìbò gómìnà", "ibùdó ìdìbò", "ìka ọwọ́"),
    "ig": (*_EVERYWHERE, "ntuli aka", "onyeisi ala", "gọvanọ", "ịtụ vootu", "ebe ịtụ vootu"),
}


class SpitchVoiceProvider:
    provider = "spitch"
    # Its documentation says not to choose a model. This is what the records say was used.
    stt_model = tts_model = "spitch-default"

    def __init__(
        self,
        *,
        api_key: str,
        voice: str = "",
        pidgin_code: str = "pcm",
        base_url: str = "https://api.spitch.app/v1",
        timeout_seconds: float = PATIENCE_SECONDS,
        max_response_bytes: int = 8 * 1024 * 1024,
        transport: httpx.BaseTransport | None = None,
        observer: CallObserver | None = None,
        backup=None,
    ) -> None:
        self._api_key = api_key.strip()
        self._codes = _CODES | {"pcm": pidgin_code}
        self._base_url = base_url.rstrip("/")
        self.tts_voice = voice
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.transport = transport
        self.observer = observer
        self.backup = backup  # who speaks when this one fails

    def transcribe(self, audio: bytes, mime_type: str, language: str | None = None,
                   others: tuple[str, ...] = ()) -> Transcript:  # noqa: ARG002 - it takes one language only
        if language not in LANGUAGES:
            raise VoiceProviderError("LANGUAGE_UNKNOWN")
        raw = self._post(
            "/transcriptions", "transcribe",
            files={"content": (f"recording.{_MIME_EXTENSIONS.get(mime_type, 'webm')}", audio, mime_type)},
            data={"language": self._codes[language], "special_words": ",".join(SPECIAL_WORDS[language])})
        try:
            body = json.loads(raw)
        except ValueError:
            raise VoiceProviderError("MALFORMED_RESPONSE") from None
        text = body.get("text") if isinstance(body, dict) else None
        if not isinstance(text, str):
            raise VoiceProviderError("MALFORMED_RESPONSE")
        # It writes everything down as the language that it was told, so it is no witness to which one it was.
        return Transcript(text=text.strip(), model=self.stt_model, language=None, unsure=True)

    def synthesize(self, text: str, language: str) -> SynthesizedAudio:
        if language not in LANGUAGES or not self.tts_voice:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        audio = self._post("/speech", "speak", json_body={
            "text": text, "language": self._codes[language], "voice": self.tts_voice, "format": "pcm_s16le"})
        if len(audio) % 2:
            raise VoiceProviderError("MALFORMED_RESPONSE")  # raw 16-bit sound has an even length
        return SynthesizedAudio(pcm=audio, sample_rate_hz=PCM_SAMPLE_RATE_HZ, model=self.tts_model)

    def _post(self, path: str, purpose: str, *, json_body: dict | None = None, files: dict | None = None,
              data: dict | None = None) -> bytes:
        if not self._api_key:
            raise VoiceProviderError("CONFIGURATION_ERROR")
        status: int | str = "error"
        try:
            with client_for(self.transport, self.timeout_seconds) as (client, seconds):
                with client.stream(
                        "POST", self._base_url + path, json=json_body, files=files, data=data, timeout=seconds,
                        headers={"Authorization": f"Bearer {self._api_key}", "X-Data-Retention": "false"}) as response:
                    status = response.status_code
                    if status == 401:
                        raise VoiceProviderError("CONFIGURATION_ERROR")
                    if status in (402, 403):  # no credit left, or a key without this right
                        raise VoiceProviderError("PROVIDER_VOICE_FORBIDDEN")
                    if status == 429:  # at first: 3 requests at once and 180 seconds of sound a minute
                        raise VoiceProviderError("RATE_LIMIT", True)
                    if status == 408:
                        raise VoiceProviderError("PROVIDER_TIMEOUT", True)
                    if status >= 500:
                        raise VoiceProviderError("PROVIDER_UNAVAILABLE", True)
                    if status != 200:
                        raise VoiceProviderError("PROVIDER_REJECTED")
                    payload = bytearray()
                    for chunk in response.iter_bytes():
                        if len(payload) + len(chunk) > self.max_response_bytes:
                            raise VoiceProviderError("RESPONSE_TOO_LARGE")
                        payload.extend(chunk)
        except httpx.TimeoutException:
            status = "timeout"
            raise VoiceProviderError("PROVIDER_TIMEOUT", True) from None
        except httpx.HTTPError:  # also when the sound stops halfway
            status = "network_error"
            raise VoiceProviderError("PROVIDER_UNAVAILABLE", True) from None
        finally:
            if status != 200:
                logger.warning("voice.provider.rejected", extra={"voice": {
                    "provider": self.provider, "purpose": purpose, "http_status": status}})
            if self.observer is not None:
                self.observer(self.stt_model, purpose, status)
        if not payload:
            raise VoiceProviderError("EMPTY_RESPONSE")
        return bytes(payload)
