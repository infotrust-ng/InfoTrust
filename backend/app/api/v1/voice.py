"""Online voice endpoints: status, transcription (transcript only) and speech.

Thin handlers; logic lives in ``app.services.voice``. There is no offline or
browser fallback: provider problems return 503 with a ``VOICE_*`` code and the
message "Voice is unavailable — online service required."
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimitedRoute, provider_slot, provider_slot_async, rate_limit
from app.modules.ai.providers.voice import GeminiVoiceProvider
from app.services import voice as voice_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"], route_class=RateLimitedRoute)
AppConfig = Annotated[Settings, Depends(get_settings)]
Language = Literal["en", "pcm", "ha", "yo", "ig"]


def get_voice_provider(settings: AppConfig) -> GeminiVoiceProvider:
    return voice_service.build_voice_provider(settings)


class SpeakInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: Language
    speech_token: str = Field(min_length=10, max_length=200)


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


@router.post("/transcribe", dependencies=[Depends(rate_limit("voice"))])
async def transcribe(
    request: Request,
    settings: AppConfig,
    language: Annotated[Language | None, Query()] = None,
    duration_ms: Annotated[int | None, Query(ge=1, le=600_000)] = None,
):
    """Audio body in (Content-Type = audio MIME), transcript out. Never answers."""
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
                voice_service.transcribe, provider, audio, request.headers.get("content-type"), duration_ms, language, settings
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
        provider = get_voice_provider(settings)
        with provider_slot(settings):
            wav = voice_service.synthesize(
                provider, body.text, body.language, body.speech_token, settings
            )
    except voice_service.VoiceRequestRejected as error:
        return _rejected(request, error)
    except voice_service.VoiceUnavailable as error:
        return _unavailable(request, error.code)
    return Response(content=wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})
