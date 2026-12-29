"""Online-only voice service: transcription in, validated-answer speech out.

Architecture (owner decision): microphone -> online transcription -> the
existing grounded QA endpoint -> validated answer -> online speech of that
answer, worded for listening -> browser playback. There is no offline or browser speech
fallback: when the online provider is missing or fails, callers get
``VoiceUnavailable`` and the UI shows "Voice is unavailable".

Speech is bound to validated QA output with an HMAC ``speech_token`` over the
exact answer text and language. ``/voice/speak`` refuses any text without a
valid token, so the TTS endpoint cannot be used to speak arbitrary text.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import logging
import re
import struct
import time
import uuid
import wave
from dataclasses import dataclass
from time import perf_counter

from app.core.config import Settings
from app.modules.ai.local_answer import local_spoken_answer
from app.modules.ai.local_phrases import PHRASES, phrase
from app.modules.ai.providers.elevenlabs_voice import ElevenLabsVoiceProvider
from app.modules.ai.providers.promptly import SLOW_LISTENING, SLOW_SPEAKING, second_chance
from app.modules.ai.providers.spitch_voice import SpitchVoiceProvider
from app.modules.ai.providers.voice import GeminiVoiceProvider, Transcript, VoiceProviderError
from app.modules.ai.qa_schemas import QAResponse
from app.modules.ai.qa_validation import clarification
from app.modules.ai.question_match import match_question
from app.modules.ai.spoken_answer import spoken_answer
from app.modules.ai.spoken_language import language_to_try, makes_sense, read_language
from app.modules.ai.turns import without_repeats
from app.modules.ai.voice_policy import clarification_reasons
from app.modules.ai.voice_schemas import SpeechSynthesisRequest, SpeechTranscription
from app.services.recordings import clip_name, is_recorded, recorded_speech
from app.services.speech_cache import speech_cache, speech_key

logger = logging.getLogger(__name__)

UNAVAILABLE_MESSAGE = "Voice is unavailable — online service required."
# The only things the voice says that are not answers: the greeting that opens a
# conversation, the reply to "thank you", "okay" to a language the person asked for, the
# question again when that was unclear, the list of languages, and asking them to repeat
# something that could not be made out. That last one must not sound like "say it again",
# which is a command: InfoTrust could hear itself give it.
# Only the list may name a language: it is read with the microphone closed. In anything said
# with it open, InfoTrust could hear itself name one and take that for a request.
GREETING_REPLY = "Hi, I'm InfoTrust. Which language would you like to speak?"
THANKS_REPLY = "You're welcome. Ask another question any time."
SWITCHED_REPLY = "Okay. Go ahead."
WHICH_LANGUAGE_REPLY = "Sorry, which language would you like to speak?"
LANGUAGES_REPLY = "You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?"
# With some voices switched off, it must not promise to speak them all.
SOME_WRITTEN_REPLY = "You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. I speak {spoken}, and answer in writing in the others. Which one would you like?"
SAY_AGAIN_REPLY = clarification("say_again").prompt.text
# When that did not help either.
OFFER_TYPING_REPLY = "Sorry, I still can't hear you well. You can type your question instead."
FIXED_REPLIES = {
    "greeting": GREETING_REPLY,
    "thanks": THANKS_REPLY,
    "switched": SWITCHED_REPLY,
    "which_language": WHICH_LANGUAGE_REPLY,
    "languages": LANGUAGES_REPLY,
    "say_again": SAY_AGAIN_REPLY,
    "offer_typing": OFFER_TYPING_REPLY,
}
VOICE_LANGUAGES = ("en", "pcm", "ha", "yo", "ig")
_NAMES = {"en": "English", "pcm": "Pidgin", "ha": "Hausa", "yo": "Yoruba", "ig": "Igbo"}
TOKEN_VERSION = "v1"

# MIME types browsers' MediaRecorder produce, plus plain uploads. Parameters
# such as ";codecs=opus" are stripped before the check.
ALLOWED_AUDIO_MIME = frozenset({
    "audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/wave",
    "audio/flac", "audio/mpeg", "audio/mp4", "audio/aac",
})
_GEMINI_MIME = {"audio/x-wav": "audio/wav", "audio/wave": "audio/wav"}


class VoiceUnavailable(Exception):
    """The online speech service cannot serve this request (HTTP 503)."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class VoiceRequestRejected(Exception):
    """The request itself is not acceptable (4xx). ``code`` is stable for clients."""

    def __init__(self, code: str, status_code: int, message: str):
        self.code = code
        self.status_code = status_code
        self.message = message
        super().__init__(code)


_PROVIDER_CODE_MAP = {
    "CONFIGURATION_ERROR": "VOICE_NOT_CONFIGURED",
    "PROVIDER_TIMEOUT": "VOICE_PROVIDER_TIMEOUT",
    "RATE_LIMIT": "VOICE_RATE_LIMITED",
    # 402/403 from ElevenLabs: the key works but the configured voice or feature
    # is not allowed on this plan (free-tier library voices do this).
    "PROVIDER_VOICE_FORBIDDEN": "VOICE_FORBIDDEN",
}


def _unavailable(error: VoiceProviderError) -> VoiceUnavailable:
    return VoiceUnavailable(_PROVIDER_CODE_MAP.get(error.code, "VOICE_PROVIDER_ERROR"))


# --- configuration ---------------------------------------------------------


def voice_configured(settings: Settings) -> bool:
    return bool(settings.voice_enabled and voice_provider_name(settings))


def voice_provider_name(settings: Settings) -> str | None:
    """Who supplies the voice. ElevenLabs wins when both keys are present."""
    if settings.elevenlabs_api_key.strip():
        return "elevenlabs"
    if settings.gemini_api_key.strip():
        return "gemini"
    return None


# What each service's own language list covers (checked 2026-12-27): ElevenLabs v3 has
# Hausa and Yoruba, though it cannot be told that a text is Yoruba; Gemini 3.8 TTS has Hausa and Igbo. Neither lists Pidgin, which is
# read by the usual English voice.
_SPOKEN_BY = {"ha": ("elevenlabs", "gemini"), "yo": ("elevenlabs", "gemini"), "ig": ("gemini", "elevenlabs")}


def speech_provider_name(settings: Settings, language: str) -> str | None:
    """Who speaks this language, best documented first, among the keys that are set."""
    if settings.uses_spitch(language, to="speak"):
        return "spitch"
    keys = {"elevenlabs": settings.elevenlabs_api_key, "gemini": settings.gemini_api_key}
    choices = _SPOKEN_BY.get(language, ("elevenlabs", "gemini"))
    return next((name for name in choices if keys[name].strip()), None)


def has_own_speaker(settings: Settings, language: str) -> bool:
    """Whether this language is spoken by another service or model than English is."""
    name = speech_provider_name(settings, language)
    return name != voice_provider_name(settings) or (name == "elevenlabs" and language in _SPOKEN_BY)


def build_spitch(settings: Settings, language: str | None = None, backup=None) -> SpitchVoiceProvider | None:
    """Spitch, to listen or with ``language`` to speak; None if it is not used."""
    if not settings.spitch_api_key.strip() or not (settings.spitch_hears.strip() or settings.spitch_speaks.strip()):
        return None
    voices = dict(pair.split("=") for pair in settings.spitch_voices.split(",") if pair)
    return SpitchVoiceProvider(api_key=settings.spitch_api_key, voice=voices.get(language or "", ""),
                               pidgin_code=settings.spitch_pidgin_code, backup=backup)


def build_voice_provider(
    settings: Settings, language: str | None = None
) -> GeminiVoiceProvider | ElevenLabsVoiceProvider | SpitchVoiceProvider:
    """The provider for transcription, or with ``language`` the one that speaks it.

    Spitch never listens alone: ``transcribe`` gets it as ``spitch``, beside this one.
    """
    provider = speech_provider_name(settings, language) if language else voice_provider_name(settings)
    if provider is None:
        raise VoiceUnavailable("VOICE_NOT_CONFIGURED")
    if provider == "spitch":
        usual = settings.model_copy(update={"spitch_speaks": ""})
        return build_spitch(settings, language, backup=build_voice_provider(usual, language))
    if provider == "elevenlabs":
        return ElevenLabsVoiceProvider(
            api_key=settings.elevenlabs_api_key.strip(),
            base_url=settings.elevenlabs_base_url,
            voice_id=settings.elevenlabs_voice_id,
            tts_model=(settings.elevenlabs_nigerian_tts_model if language in _SPOKEN_BY
                       else settings.elevenlabs_tts_model),
            stt_model=settings.elevenlabs_stt_model,
            timeout_seconds=settings.voice_timeout_seconds,
            zero_retention=settings.elevenlabs_zero_retention,
        )
    return GeminiVoiceProvider(
        api_key=settings.gemini_api_key.strip(),
        transcribe_model=settings.gemini_transcribe_model,
        tts_model=settings.gemini_tts_model,
        tts_voice=settings.gemini_tts_voice,
        timeout_seconds=settings.voice_timeout_seconds,
    )


def agent_configured(settings: Settings) -> bool:
    """A browser-side ElevenLabs ConvAI session can only exist with key + agent."""
    return bool(
        settings.voice_enabled
        and settings.elevenlabs_api_key.strip()
        and settings.elevenlabs_agent_id.strip()
    )


def voice_status(settings: Settings) -> dict:
    available = voice_configured(settings)
    provider = voice_provider_name(settings)
    if provider == "elevenlabs":
        tts_model, stt_model = settings.elevenlabs_tts_model, settings.elevenlabs_stt_model
    elif provider == "gemini":
        tts_model, stt_model = settings.gemini_tts_model, settings.gemini_transcribe_model
    else:
        tts_model = stt_model = None
    agent_available = agent_configured(settings)
    return {
        "available": available,
        "mode": "online_only",
        "provider": provider,
        "code": None if available else "VOICE_NOT_CONFIGURED",
        "message": None if available else UNAVAILABLE_MESSAGE,
        "speech_languages": list(settings.voice_speech_languages) if available else [],
        "experimental_languages": [
            code for code in settings.voice_experimental_languages if code in settings.voice_speech_languages
        ] if available else [],
        "max_upload_bytes": settings.voice_max_upload_bytes,
        "max_duration_ms": settings.voice_max_duration_ms,
        # Voice-first UI contract: the orb, its wake phrase and the optional
        # ElevenLabs Conversational AI session. Additive fields; older clients
        # only read `available`, `mode`, `code` and `message`.
        "wake_phrase": settings.voice_wake_phrase,
        "agent": {
            "available": agent_available,
            "id": settings.elevenlabs_agent_id.strip() or None,
            "wake_phrase": settings.voice_wake_phrase,
            "session_endpoint": "/api/v1/voice/agent-session" if agent_available else None,
        },
        # Fixed wording, signed here like any answer, so /speak still refuses free text.
        "replies": {
            **{key: _fixed_reply(key, "en", settings) for key in FIXED_REPLIES},
            "by_language": {code: {key: _fixed_reply(key, code, settings) for key in FIXED_REPLIES} for code in PHRASES},
            # The same in writing, for a language that cannot say them.
            "written": {code: {key: phrase(code, key) for key in FIXED_REPLIES} for code in PHRASES},
        },
        "tts": {"available": available, "provider": provider, "model": tts_model},
        "stt": {"available": available, "provider": provider, "model": stt_model},
    }


def _fixed_reply(key: str, language: str, settings: Settings) -> dict | None:
    if key != "languages" or language != "en" or len(settings.voice_computer_speaks) == len(VOICE_LANGUAGES):
        return _binding(FIXED_REPLIES[key] if language == "en" else phrase(language, key), language, settings)
    names = [_NAMES[code] for code in settings.voice_computer_speaks]
    spoken = " and ".join(filter(None, (", ".join(names[:-1]), names[-1]))) if names else ""
    return _binding(SOME_WRITTEN_REPLY.format(spoken=spoken), "en", settings)


# --- speech token binding ----------------------------------------------------


def _token_key(settings: Settings) -> bytes | None:
    secret = settings.voice_token_secret.strip()
    if secret:
        return hashlib.sha256(b"infotrust-voice-token|" + secret.encode()).digest()
    for api_key in (settings.elevenlabs_api_key.strip(), settings.gemini_api_key.strip()):
        if api_key:
            # Derived one-way from the server-only provider key: never leaves the server.
            return hmac.new(api_key.encode(), b"infotrust-voice-token-v1", hashlib.sha256).digest()
    return None


def _signature(key: bytes, text: str, language: str, expires: int) -> str:
    message = f"{TOKEN_VERSION}\n{expires}\n{language}\n{text}".encode()
    digest = hmac.new(key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def mint_speech_token(
    text: str, language: str, settings: Settings, *, now: float | None = None
) -> str | None:
    key = _token_key(settings)
    if key is None:
        return None
    expires = int((now if now is not None else time.time()) + settings.voice_token_ttl_seconds)
    return f"{TOKEN_VERSION}.{expires}.{_signature(key, text, language, expires)}"


def verify_speech_token(
    text: str, language: str, token: str, settings: Settings, *, now: float | None = None
) -> bool:
    key = _token_key(settings)
    if key is None or not isinstance(token, str):
        return False
    version, _, rest = token.partition(".")
    expires_raw, _, signature = rest.partition(".")
    if version != TOKEN_VERSION or not expires_raw.isdigit() or not signature:
        return False
    expires = int(expires_raw)
    if expires < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(signature, _signature(key, text, language, expires))


def can_be_spoken(text: str, language: str, settings: Settings) -> bool:
    """Whether InfoTrust may say these words aloud. If not, they are shown in writing.

    The prepared texts in Pidgin, Hausa, Yoruba and Igbo are said only by the recording, or the
    approved clip, that was made of them. Other answers need a computer voice that native speakers
    have passed for that language.
    """
    if language not in settings.voice_speech_languages:
        return False
    if clip_name(text, language) is not None:
        return is_recorded(text, language, settings)
    return language in settings.voice_computer_speaks


def _binding(text: str, language: str, settings: Settings) -> dict | None:
    if not voice_configured(settings) or not can_be_spoken(text, language, settings):
        return None
    if not text.strip() or len(text) > settings.voice_max_speech_chars:
        return None
    token = mint_speech_token(text, language, settings)
    return {"text": text, "language": language, "speech_token": token} if token else None


def bind_speech(text: str, language: str, settings: Settings) -> dict | None:
    """Sign wording built by code from an answer that was already checked."""
    return _binding(text, language, settings)


def speech_binding(response: QAResponse, settings: Settings, *, conversation: bool = False) -> dict | None:
    """The validated text to speak, with its token; None if not speakable.

    A spoken question gets the short script. "Listen" on a typed answer reads everything
    that is shown, for people who cannot see it.
    """
    if not voice_configured(settings):
        return None
    # Someone who asked in Hausa hears Hausa. Without a complete, checked translation the
    # English answer is spoken instead of a mixed or shortened one.
    local = local_spoken_answer(response)
    if local is not None:
        spoken = _binding(local, response.original_language, settings)
        # What may not be said in their language is written in it, not said in English.
        if spoken is not None or not can_be_spoken(local, response.original_language, settings):
            return spoken
    text = spoken_answer(response) if conversation else response.display_text
    return _binding(text, response.display[0].text.lang, settings)


# --- audio validation --------------------------------------------------------


def normalize_mime(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _wav_duration_ms(audio: bytes) -> int | None:
    try:
        with wave.open(io.BytesIO(audio)) as reader:
            rate = reader.getframerate()
            return int(reader.getnframes() * 1000 / rate) if rate else None
    except (wave.Error, EOFError, struct.error):
        return None


def validate_audio(
    audio: bytes, content_type: str | None, declared_duration_ms: int | None, settings: Settings
) -> str:
    """Returns the provider MIME type, or raises ``VoiceRequestRejected``."""
    mime = normalize_mime(content_type)
    if mime not in ALLOWED_AUDIO_MIME:
        raise VoiceRequestRejected("UNSUPPORTED_AUDIO_TYPE", 415, "Unsupported audio format.")
    if len(audio) > settings.voice_max_upload_bytes:
        raise VoiceRequestRejected("AUDIO_TOO_LARGE", 413, "The recording is too large.")
    if len(audio) < 64:
        raise VoiceRequestRejected("AUDIO_EMPTY", 400, "The recording is empty.")
    mime = _GEMINI_MIME.get(mime, mime)
    duration = _wav_duration_ms(audio) if mime == "audio/wav" else None
    if mime == "audio/wav" and duration is None:
        raise VoiceRequestRejected("AUDIO_INVALID", 400, "The recording could not be read.")
    if duration is None:
        duration = declared_duration_ms
    if duration is None:
        raise VoiceRequestRejected(
            "AUDIO_DURATION_REQUIRED", 400, "The recording duration is required."
        )
    if duration > settings.voice_max_duration_ms:
        raise VoiceRequestRejected("AUDIO_TOO_LONG", 413, "The recording is too long.")
    return mime


# --- operations --------------------------------------------------------------


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    language: str | None
    # Whether the words are clear enough to move a conversation to that language.
    language_clear: bool
    clarification_reasons: list[str]
    model: str
    # False when even listening again gave something that is none of the five languages. It
    # must not be answered: the person has to be asked to repeat it.
    understood: bool = True

    def as_dict(self) -> dict:
        # Transcript only. This service never answers; the client must show the
        # transcript, let the user confirm it, then call the QA endpoint.
        return {
            "transcript": self.transcript,
            "language": self.language,
            "language_clear": self.language_clear,
            "understood": self.understood,
            "clarification_reasons": self.clarification_reasons,
            "requires_confirmation": True,
            "model": self.model,
        }


def _sense_in(result: Transcript, expected: str | None) -> bool:
    if match_question(result.text, expected) or match_question(result.text, None):
        return True  # like enough to one of the prepared questions to ask whether it was meant
    # A service that was told which language to expect names that one whatever it hears.
    return makes_sense(result.text, foreign=result.foreign,
                       unsure=result.unsure or (expected is not None and result.language == expected))


def _listen(
    provider: GeminiVoiceProvider | ElevenLabsVoiceProvider, audio: bytes, mime: str, hint: str | None
) -> tuple[Transcript, bool]:
    """What was said, and whether it makes sense in one of the five languages.

    ``hint`` is the language to expect. The others are always allowed with it, so that
    somebody can change to one of them. If the words make no sense, the recording is listened
    to once more with a better hint, and never a third time.
    """
    def expecting(language: str | None) -> Transcript:
        others = tuple(code for code in VOICE_LANGUAGES if code != language) if language else ()
        return second_chance(lambda: provider.transcribe(audio, mime, language, others),
                             slow_after=SLOW_LISTENING, after_failure=False)

    first = expecting(hint)
    if not first.text.strip() or _sense_in(first, hint):
        return first, True
    better = language_to_try(first.text, first.language, hint)
    try:
        second = expecting(better)
    except VoiceProviderError as error:
        logger.warning("voice.listen_again.failed", extra={"voice": {"code": error.code}})
        return first, False
    clear = bool(second.text.strip()) and _sense_in(second, better)
    logger.info("voice.listen_again", extra={"voice": {"expected": hint, "then": better, "understood": clear}})
    return (second, True) if clear else (first, False)


def _spitch_hears(spitch, audio: bytes, mime: str, language: str | None, settings: Settings) -> Transcript | None:
    """What Spitch heard in this language; None if the usual service has to say what it was.

    It writes everything down as the language that it is told. So its words count only if they are clearly in
    that language. Somebody who changes the language, a short reply and "speak English" go to the usual service.
    """
    if spitch is None or not settings.uses_spitch(language, to="hear"):
        return None
    try:
        heard = spitch.transcribe(audio, mime, language)
    except VoiceProviderError as error:
        logger.warning("voice.spitch.failed", extra={"voice": {"code": error.code, "language": language}})
        return None
    return heard if match_question(heard.text, language) or read_language(heard.text) == (language, True) else None


def _hear(provider, spitch, audio: bytes, mime: str, language: str | None, hint: str | None,
          settings: Settings) -> tuple[Transcript, bool, str]:
    """What was said, whether it makes sense, and which service heard it."""
    if (heard := _spitch_hears(spitch, audio, mime, language or hint, settings)) is not None:
        return heard, True, spitch.provider
    if language:
        return second_chance(lambda: provider.transcribe(audio, mime, language), slow_after=SLOW_LISTENING,
                             after_failure=False), True, provider.provider
    heard, understood = _listen(provider, audio, mime, hint)
    if hint is None and understood and match_question(heard.text, None) is None:
        # The usual service has found out which language it is. Now Spitch can be told.
        found, clear = read_language(heard.text, heard.language)
        if clear and (again := _spitch_hears(spitch, audio, mime, found, settings)) is not None:
            return again, True, spitch.provider
    return heard, understood, provider.provider


def transcribe(
    provider: GeminiVoiceProvider,
    audio: bytes,
    content_type: str | None,
    declared_duration_ms: int | None,
    language: str | None,
    settings: Settings,
    *,
    hint: str | None = None,
    spitch: SpitchVoiceProvider | None = None,
) -> TranscriptionResult:
    """``language`` is final: the words are taken to be in it. ``hint`` only helps to hear them.

    With a hint, or with neither, the words themselves say which language they are in. A
    language whose voice is switched off is listened to as well: it is answered in writing.
    """
    mime = validate_audio(audio, content_type, declared_duration_ms, settings)
    started = perf_counter()
    try:
        result, understood, heard_by = _hear(provider, spitch, audio, mime, language, hint, settings)
    except VoiceProviderError as error:
        raise _unavailable(error) from None
    text = without_repeats(" ".join(result.text.split()))[: settings.voice_max_transcript_chars]
    heard, clear = (language, True) if language else read_language(text, result.language)
    clear = clear and understood
    if not language and (known := match_question(text, None)):
        # One of the prepared questions, letter for letter. No two languages share one.
        heard, clear = known.language, True
    resolved_language = heard or "und"
    record = SpeechTranscription(
        request_id=uuid.uuid4(),
        text=text,
        language=resolved_language,
        language_source="user_selected" if language else "provider_detected",
        provider=heard_by,
        model=result.model,
        mock=False,
        elapsed_ms=(perf_counter() - started) * 1000,
    )
    return TranscriptionResult(
        transcript=record.text,
        language=record.language if record.language != "und" else None,
        language_clear=clear,
        clarification_reasons=list(clarification_reasons(record, selected_language=language)),
        model=result.model,
        understood=understood,
    )


_GREETINGS = frozenset({"hey", "hi", "hello", "ok", "okay"})


def wake_pattern(phrase: str) -> re.Pattern[str] | None:
    """The wake phrase as people say it and transcription writes it.

    Any greeting or none ("Hey, InfoTrust", "Okay InfoTrust", "InfoTrust"), the name
    with or without a space ("Info Trust"), and any punctuation around it. Kept in
    step with ``wakePattern`` in ``frontend/src/services/voiceSession.ts``.
    """
    name = "".join(word for word in phrase.lower().split() if word not in _GREETINGS)
    if not re.fullmatch(r"[a-z0-9]+", name):
        return None
    spelled = r"[\s.-]?".join(re.escape(char) for char in name)
    return re.compile(
        rf"^(?:(?:hey|hi|hello|ok|okay)\b[\s,.!-]*)?{spelled}(?![a-z0-9])[\s,.:;!?—–-]*",
        re.IGNORECASE,
    )


def strip_wake_phrase(text: str, settings: Settings) -> tuple[str, bool]:
    """Remove a leading wake phrase ("Hey InfoTrust, …") from a spoken turn.

    Returns ``(remaining_text, phrase_was_present)``. Only a leading phrase is
    removed; an occurrence later in the sentence is left alone because it is
    part of the question ("did InfoTrust say …").
    """
    normalized = " ".join(text.split())
    pattern = wake_pattern(settings.voice_wake_phrase)
    match = pattern.match(normalized) if pattern else None
    if not match:
        return normalized, False
    return normalized[match.end():].strip(), True


def pcm_to_wav(pcm: bytes, sample_rate_hz: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate_hz)
        writer.writeframes(pcm)
    return buffer.getvalue()


def synthesize(provider, text: str, language: str, speech_token: str, settings: Settings) -> bytes:
    """Speak exactly ``text`` if it carries a valid token from the QA endpoint.

    When a service that has a ``backup`` fails, that one speaks, after the same checks. Its sound is
    kept under its own name.
    """
    try:
        return _synthesize(provider, text, language, speech_token, settings)
    except VoiceUnavailable as error:
        backup = getattr(provider, "backup", None)
        if backup is None:
            raise
        logger.warning("voice.speak.backup", extra={"voice": {"code": error.code, "language": language}})
        return _synthesize(backup, text, language, speech_token, settings)


def _synthesize(provider, text: str, language: str, speech_token: str, settings: Settings) -> bytes:
    cached = cached_speech(provider, text, language, speech_token, settings)  # checks the token too
    if cached is not None:
        return cached
    if clip_name(text, language) is not None:
        raise VoiceUnavailable("VOICE_RECORDING_MISSING")  # never replaced by a computer's voice
    # Audit contract: the synthesis request is for exactly the validated text.
    SpeechSynthesisRequest(
        request_id=uuid.uuid4(),
        text=text,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        language=language,
        provider=provider.provider,
        model=provider.tts_model,
        voice=provider.tts_voice,
        output_mime="audio/wav",
        sample_rate_hz=24000,
    )
    try:
        audio = second_chance(lambda: provider.synthesize(text, language), slow_after=SLOW_SPEAKING, after_failure=False)
    except VoiceProviderError as error:
        raise _unavailable(error) from None
    if not plausible_speech_duration(text, len(audio.pcm) / 2 / audio.sample_rate_hz):
        # Much longer than the text warrants: the model likely spoke extra words
        # (e.g. its own instruction). Never play unverified speech.
        raise VoiceUnavailable("VOICE_OUTPUT_UNVERIFIED")
    wav = pcm_to_wav(audio.pcm, audio.sample_rate_hz)
    cache = speech_cache(settings)
    if cache is not None:
        cache.put(_speech_key(provider, text, language), wav)
    return wav


def _check_speech_request(text: str, language: str, speech_token: str, settings: Settings) -> None:
    if len(text) > settings.voice_max_speech_chars:
        raise VoiceRequestRejected("SPEECH_TEXT_TOO_LONG", 413, "The answer is too long to speak.")
    if not verify_speech_token(text, language, speech_token, settings):
        raise VoiceRequestRejected(
            "SPEECH_TOKEN_INVALID", 403, "Only validated InfoTrust answers can be spoken."
        )
    if not can_be_spoken(text, language, settings):
        raise VoiceRequestRejected(
            "SPEECH_LANGUAGE_UNSUPPORTED", 422, "Speech is not available in this language."
        )


def _speech_key(provider: GeminiVoiceProvider | ElevenLabsVoiceProvider, text: str, language: str) -> str:
    return speech_key(provider.provider, provider.tts_model, provider.tts_voice, language, text)


def cached_speech(
    provider: GeminiVoiceProvider | ElevenLabsVoiceProvider,
    text: str,
    language: str,
    speech_token: str,
    settings: Settings,
) -> bytes | None:
    """Audio already made for exactly this text, after the same checks as ``synthesize``."""
    _check_speech_request(text, language, speech_token, settings)
    if (recorded := recorded_speech(text, language, settings)) is not None:
        return recorded
    cache = speech_cache(settings)
    return cache.get(_speech_key(provider, text, language)) if cache is not None else None


def plausible_speech_duration(text: str, seconds: float) -> bool:
    """Speech slower than ~7 characters/second (+3 s slack) is treated as padded."""
    return seconds <= len(text) / 7 + 3
