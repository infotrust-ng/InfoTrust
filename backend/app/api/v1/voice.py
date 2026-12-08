"""Ephemeral credentials for the browser's Gemini Live voice session."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.services.voice_token import NEW_SESSION_WINDOW, HourlyLimiter, VoiceTokenError, client_ip, mint_live_token

router = APIRouter(prefix="/voice", tags=["voice"])
AppConfig = Annotated[Settings, Depends(get_settings)]

# Stable codes the browser maps to the on-device Talk flow. Messages are never spoken or shown.
_MESSAGES = {
    "VOICE_RATE_LIMITED": "Too many voice sessions from this network. Try again later.",
    "VOICE_QUOTA_EXHAUSTED": "Voice conversation is temporarily unavailable.",
    "VOICE_UNAVAILABLE": "Voice conversation is unavailable.",
}


@lru_cache
def _redis(url: str):
    import redis

    return redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)


def get_voice_limiter(settings: AppConfig) -> HourlyLimiter:
    return HourlyLimiter(_redis(settings.redis_url), settings.voice_token_hourly_limit)


def get_token_minter():
    return mint_live_token


@router.post("/token")
def create_voice_token(
    request: Request,
    settings: AppConfig,
    limiter: Annotated[HourlyLimiter, Depends(get_voice_limiter)],
    mint: Annotated[object, Depends(get_token_minter)],
):
    request_id = request.state.request_id
    no_store = {"Cache-Control": "no-store"}
    try:
        if not settings.gemini_api_key.strip():
            raise VoiceTokenError("VOICE_UNAVAILABLE", 503)
        peer = request.client.host if request.client else None
        limiter.check(client_ip(request.headers.get("x-forwarded-for"), peer, settings.trusted_proxy_hops))
        token = mint(settings.gemini_api_key, settings.gemini_live_model)  # type: ignore[operator]
    except VoiceTokenError as err:
        headers = dict(no_store)
        if err.retry_after:
            headers["Retry-After"] = str(err.retry_after)
        return JSONResponse(
            {"error": {"code": err.code, "message": _MESSAGES[err.code], "details": {"fallback": "talk"}},
             "request_id": request_id},
            status_code=err.status_code, headers=headers,
        )
    return JSONResponse({"data": {
        "token": token.token,
        "model": token.model,
        "expires_at": token.expires_at.isoformat().replace("+00:00", "Z"),
        "new_session_expires_at": token.new_session_expires_at.isoformat().replace("+00:00", "Z"),
        # Relative window, so a phone with a wrong clock still judges the lease correctly.
        "new_session_expires_in": int(NEW_SESSION_WINDOW.total_seconds()),
    }, "request_id": request_id}, headers=no_store)
