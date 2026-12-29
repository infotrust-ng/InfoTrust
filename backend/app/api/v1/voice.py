"""Voice-first endpoints: status, transcription, speech, agent session and RAG tool.

Thin handlers; logic lives in ``app.services.voice`` and the ElevenLabs provider.
There is no offline or browser fallback: provider problems return 503 with a
``VOICE_*`` code and the message "Voice is unavailable — online service required."

The Conversational AI endpoints are optional: ``/agent-session`` mints a signed
WebSocket URL when an agent is configured, and ``/agent/rag`` is the authenticated
webhook tool that gives that agent InfoTrust's grounded answer. Neither endpoint
ever lets the voice provider choose a verdict.
"""

from __future__ import annotations

import hmac
import logging
import uuid
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.v1 import qa as qa_api
from app.api.v1.qa import AskQuestionInput
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimitedRoute, provider_slot, provider_slot_async, rate_limit
from app.modules.ai.providers.elevenlabs_voice import ElevenLabsVoiceProvider
from app.modules.ai.providers.voice import VoiceProviderError
from app.services import voice as voice_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"], route_class=RateLimitedRoute)
AppConfig = Annotated[Settings, Depends(get_settings)]
Database = Annotated[Session, Depends(get_db)]
Language = Literal["en", "pcm", "ha", "yo", "ig"]


def get_voice_provider(settings: AppConfig) -> ElevenLabsVoiceProvider:
    return voice_service.build_voice_provider(settings)


def get_speech_provider(settings: AppConfig, language: str):
    """The provider that speaks ``language``; the usual one unless it cannot."""
    if voice_service.has_own_speaker(settings, language):
        return voice_service.build_voice_provider(settings, language)
    return get_voice_provider(settings)


def get_spitch(settings: AppConfig):
    """Spitch, which hears the languages named in ``SPITCH_HEARS``; None if it is not used."""
    return voice_service.build_spitch(settings)


class SpeakInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: Language
    speech_token: str = Field(min_length=10, max_length=200)


class AgentToolInput(BaseModel):
    """The ElevenLabs agent's webhook-tool request: one citizen question.

    ``query`` is the documented body field; ``question`` is accepted as an alias
    so the tool works whatever the agent's body schema is named.
    """

    query: str = Field(
        min_length=1, max_length=1000, validation_alias=AliasChoices("query", "question")
    )
    language: Language | None = None
    conversation_id: str | None = Field(default=None, max_length=128)


def _speakable(data: dict) -> str:
    binding = data.get("speech") or {}
    if isinstance(binding, dict) and binding.get("text"):
        return str(binding["text"])
    parts: list[str] = []
    for block in data.get("display") or []:
        value = block.get("text") if isinstance(block, dict) else None
        text = value.get("text") if isinstance(value, dict) else value
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return " ".join(parts)


def _tool_answer(answer: str, outcome: str, sources: list[dict], *, available: bool = True) -> dict:
    return {
        "answer": answer,
        "outcome": outcome,
        "available": available,
        "sources": sources[:5],
        "spoken": True,
    }


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


def _unavailable(request: Request, code: str) -> JSONResponse:
    logger.warning("voice.unavailable", extra={"voice": {"code": code}})
    return JSONResponse(
        status_code=503,
        content={
            "error": {"code": code, "message": voice_service.UNAVAILABLE_MESSAGE, "details": None},
            "request_id": _request_id(request),
        },
    )


def _rejected(request: Request, error: voice_service.VoiceRequestRejected) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={
            "error": {"code": error.code, "message": error.message, "details": None},
            "request_id": _request_id(request),
        },
    )


@router.get("/status")
def voice_status(request: Request, settings: AppConfig):
    return {"data": voice_service.voice_status(settings), "request_id": _request_id(request)}


@router.post("/agent-session", dependencies=[Depends(rate_limit("voice"))])
def agent_session(request: Request, settings: AppConfig):
    """Mint a short-lived ElevenLabs Conversational AI session for the browser.

    The API key never leaves the server. The returned signed URL is valid for a
    single real-time session; when the operator has not configured an agent the
    endpoint says so instead of pretending the orb can use one.
    """
    if not voice_service.agent_configured(settings):
        logger.warning("voice.agent.unavailable", extra={"voice": {"code": "VOICE_AGENT_NOT_CONFIGURED"}})
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "VOICE_AGENT_NOT_CONFIGURED",
                    "message": (
                        "The real-time voice agent is not enabled on this deployment. "
                        "The voice orb still works with live transcription and speech."
                    ),
                    "details": None,
                },
                "request_id": _request_id(request),
            },
        )
    try:
        provider = voice_service.build_voice_provider(settings)
        with provider_slot(settings):
            session = provider.agent_signed_url(settings.elevenlabs_agent_id.strip())
    except voice_service.VoiceUnavailable as error:
        return _unavailable(request, error.code)
    except VoiceProviderError as error:
        logger.warning("voice.agent.provider_error", extra={"voice": {"code": error.code}})
        return _unavailable(request, "VOICE_AGENT_UNAVAILABLE")
    except Exception:  # noqa: BLE001 - provider details must not leak to clients
        logger.exception("voice.agent.session_failed")
        return _unavailable(request, "VOICE_AGENT_UNAVAILABLE")
    return {
        "data": {
            **session,
            "provider": "elevenlabs",
            "wake_phrase": settings.voice_wake_phrase,
            "speech_languages": list(settings.voice_speech_languages),
            "experimental_languages": [
                code for code in settings.voice_experimental_languages
                if code in settings.voice_speech_languages
            ],
        },
        "request_id": _request_id(request),
    }


async def _read_capped(request: Request, limit: int) -> bytes | None:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        return None
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            return None
    return bytes(body)


@router.post("/agent/rag")
def agent_rag(
    body: AgentToolInput,
    request: Request,
    db: Database,
    settings: AppConfig,
):
    """Server-side tool for the ElevenLabs agent: citizen question in, grounded answer out.

    The agent never answers from its own knowledge. This endpoint runs the same
    retrieval and evidence gate as ``POST /api/v1/qa/ask`` and gives the agent only
    the validated answer text plus publisher/URL citations, which are displayed,
    not read aloud. It is closed unless ``VOICE_AGENT_TOOL_SECRET`` is configured,
    so the deployment never exposes an unauthenticated model proxy.
    """
    secret = settings.voice_agent_tool_secret.strip()
    if not secret:
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "VOICE_AGENT_TOOL_CLOSED",
                    "message": "The voice agent RAG tool is not enabled on this deployment.",
                    "details": None,
                },
                "request_id": _request_id(request),
            },
        )
    presented = request.headers.get("x-infotrust-agent-secret", "")
    if not hmac.compare_digest(presented, secret):
        logger.warning("voice.agent.rag_unauthorized")
        return JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "VOICE_AGENT_UNAUTHORIZED",
                    "message": "Invalid voice agent tool secret.",
                    "details": None,
                },
                "request_id": _request_id(request),
            },
        )

    text, _phrase = voice_service.strip_wake_phrase(body.query, settings)
    if len(text.strip()) < 3:
        return _tool_answer(
            "I'm listening. What would you like me to check?", "needs_clarification", []
        )
    if not qa_api.qa_available(settings):
        return _tool_answer(
            "I can't check the records right now because grounded answering is not "
            "configured on this deployment.",
            "unavailable",
            [],
            available=False,
        )
    try:
        result = qa_api.answer_for_voice(
            db,
            settings,
            text,
            language=body.language,
            correlation_id=_request_id(request),
        )
    except Exception:  # noqa: BLE001 - a tool failure must never 500 the agent mid-sentence
        logger.exception("voice.agent.rag_failed")
        return _tool_answer(
            "Sorry, I couldn't check the records just now. Please try again.",
            "unavailable",
            [],
            available=False,
        )
    if isinstance(result, JSONResponse):
        return _tool_answer(
            "I can't check the records right now. Please try again in a moment.",
            "unavailable",
            [],
            available=False,
        )
    data = result.get("data", {})
    answer = _speakable(data) or "I don't have an answer to that yet."
    sources = [
        {"publisher": source.get("publisher"), "url": source.get("url")}
        for source in data.get("sources", [])
        if isinstance(source, dict)
    ]
    return _tool_answer(answer, str(data.get("outcome", "unavailable")), sources)


@router.post("/transcribe", dependencies=[Depends(rate_limit("voice"))])
async def transcribe(
    request: Request,
    settings: AppConfig,
    language: Annotated[Language | None, Query()] = None,
    hint: Annotated[Language | None, Query()] = None,
    duration_ms: Annotated[int | None, Query(ge=1, le=600_000)] = None,
):
    """Audio body in (Content-Type = audio MIME), transcript out. Never answers.

    ``hint`` is the language of the conversation so far. It helps the speech service to hear
    the words and nothing else: a sentence in another language is still returned as that
    language. ``language`` settles the language, whatever the words are.
    """
    if not voice_service.voice_configured(settings):
        return _unavailable(request, "VOICE_NOT_CONFIGURED")
    audio = await _read_capped(request, settings.voice_max_upload_bytes)
    if audio is None:
        return _rejected(request, voice_service.VoiceRequestRejected(
            "AUDIO_TOO_LARGE", 413, "The recording is too large."))
    try:
        provider = get_voice_provider(settings)
        async with provider_slot_async(settings):
            result = await run_in_threadpool(
                voice_service.transcribe, provider, audio, request.headers.get("content-type"), duration_ms, language,
                settings, hint=hint, spitch=get_spitch(settings),
            )
    except voice_service.VoiceRequestRejected as error:
        return _rejected(request, error)
    except voice_service.VoiceUnavailable as error:
        return _unavailable(request, error.code)
    return {"data": result.as_dict(), "request_id": _request_id(request)}


@router.post("/speak", dependencies=[Depends(rate_limit("voice"))])
def speak(body: SpeakInput, request: Request, settings: AppConfig):
    """Speak a validated QA answer verbatim. Requires the answer's ``speech_token``."""
    if not voice_service.voice_configured(settings):
        return _unavailable(request, "VOICE_NOT_CONFIGURED")
    try:
        provider = get_speech_provider(settings, body.language)
        # Words already spoken are reused without waiting for the speech service.
        wav = voice_service.cached_speech(
            provider, body.text, body.language, body.speech_token, settings
        )
        reused = wav is not None
        if wav is None:
            with provider_slot(settings):
                wav = voice_service.synthesize(
                    provider, body.text, body.language, body.speech_token, settings
                )
    except voice_service.VoiceRequestRejected as error:
        return _rejected(request, error)
    except voice_service.VoiceUnavailable as error:
        return _unavailable(request, error.code)
    return Response(
        content=wav,
        media_type="audio/wav",
        headers={"Cache-Control": "no-store", "X-Speech-Reused": "true" if reused else "false"},
    )
