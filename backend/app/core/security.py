from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient

from app.core.config import Settings


class Role(StrEnum):
    PUBLIC_USER = "public_user"
    REVIEWER = "reviewer"
    ADMIN = "admin"


@dataclass(frozen=True)
class Principal:
    subject: str
    role: Role


def _jwks_client(url: str) -> PyJWKClient:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("JWKS URL must use HTTPS")
    return PyJWKClient(url, cache_jwk_set=True, lifespan=300, timeout=3)


def decode_access_token(token: str, settings: Settings) -> Principal:
    try:
        if settings.jwt_jwks_url:
            key = _jwks_client(settings.jwt_jwks_url).get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=["RS256", "ES256"],
                audience=settings.jwt_audience, issuer=settings.jwt_issuer,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        elif settings.enable_dev_auth and settings.app_env != "production":
            claims = jwt.decode(
                token, settings.jwt_dev_secret, algorithms=["HS256"],
                audience=settings.jwt_audience,
                options={"require": ["exp", "sub", "aud"]},
            )
        else:
            raise ValueError("authentication is not configured")
        subject = claims["sub"]
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("invalid subject")
        role = claims.get("role", Role.PUBLIC_USER)
        if settings.jwt_jwks_url and settings.jwt_audience == "authenticated" and role == "authenticated":
            # Supabase's authenticated database role grants ordinary InfoTrust access only.
            role = Role.PUBLIC_USER
        return Principal(subject=subject, role=Role(role))
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def create_dev_token(subject: str, role: Role, settings: Settings) -> str:
    if not settings.enable_dev_auth or settings.app_env == "production":
        raise ValueError("development authentication is disabled")
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": subject, "role": role.value, "aud": settings.jwt_audience,
         "iat": now, "exp": now + timedelta(hours=1)},
        settings.jwt_dev_secret, algorithm="HS256",
    )
