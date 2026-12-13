from dataclasses import dataclass
from enum import StrEnum
import threading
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


# A PyJWKClient holds the JWKS cache. Building one per request (as before) meant
# every authenticated call re-fetched the identity provider's keys, so a slow or
# unavailable JWKS endpoint became an availability risk for the whole API.
# One process-wide client per URL keeps the cache and bounds refreshes to the
# configured lifespan.
_JWKS_CLIENTS: dict[str, PyJWKClient] = {}
_JWKS_LOCK = threading.Lock()


def _jwks_client(url: str) -> PyJWKClient:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("JWKS URL must use HTTPS")
    with _JWKS_LOCK:
        client = _JWKS_CLIENTS.get(url)
        if client is None:
            client = PyJWKClient(url, cache_jwk_set=True, lifespan=300, timeout=3)
            _JWKS_CLIENTS[url] = client
        return client


def clear_jwks_cache() -> None:
    """Test seam: forget cached clients (e.g. between settings overrides)."""
    with _JWKS_LOCK:
        _JWKS_CLIENTS.clear()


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
        # ``app_role`` is an explicit application role claim (for example a
        # Supabase custom claim set by a server-side hook). It takes precedence
        # over the provider's database role, which for Supabase is literally
        # "authenticated" and carries no InfoTrust meaning.
        # With an external identity provider, a provider "role"/"database role" claim
        # is not an InfoTrust role. Only the explicit namespaced ``app_role`` maps to
        # reviewer/admin; Supabase's ordinary ``authenticated`` role stays public_user.
        # This prevents an IdP that allows custom ``role`` claims from granting
        # reviewer/admin by accident.
        if settings.jwt_jwks_url:
            claim_role = claims.get("app_role", Role.PUBLIC_USER.value)
        else:
            claim_role = claims.get("app_role", claims.get("role", Role.PUBLIC_USER.value))
        if isinstance(claim_role, str) and claim_role == "authenticated":
            claim_role = Role.PUBLIC_USER.value
        return Principal(subject=subject, role=Role(claim_role))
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
