"""Authentication hardening: JWKS caching, role claims, auth rate limits, account status."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import review as review_api
from app.core import rate_limit as rl
from app.core import security
from app.core.config import Settings, get_settings
from app.core.security import (
    Principal,
    Role,
    _jwks_client,
    clear_jwks_cache,
    decode_access_token,
)
from app.db.base import Base
from app.db.models import User
from app.main import app
from app.services.accounts import AccountInactive, ensure_active
from app.services.source_registry import _actor
from app.services.submission_gateway import _ensure_user


def _settings(**overrides) -> Settings:
    values = dict(
        app_env="test",
        enable_dev_auth=True,
        jwt_dev_secret="auth-hardening-test-secret-0123456789abcdef",
        ai_mock_mode=True,
    )
    values.update(overrides)
    return Settings(**values)


# --- JWKS cache ---------------------------------------------------------------


def test_jwks_client_is_cached_per_url(monkeypatch):
    created: list[str] = []

    class FakeClient:
        def __init__(self, url: str, **_kwargs) -> None:
            created.append(url)

    monkeypatch.setattr(security, "PyJWKClient", FakeClient)
    clear_jwks_cache()
    try:
        first = _jwks_client("https://idp.example/.well-known/jwks.json")
        second = _jwks_client("https://idp.example/.well-known/jwks.json")
        other = _jwks_client("https://other.example/jwks")
    finally:
        clear_jwks_cache()
    assert first is second
    assert other is not first
    assert created == ["https://idp.example/.well-known/jwks.json", "https://other.example/jwks"]


def test_jwks_url_must_be_https():
    with pytest.raises(ValueError):
        _jwks_client("http://idp.example/jwks")


# --- role claims --------------------------------------------------------------


def test_app_role_claim_overrides_provider_database_role():
    settings = _settings()
    token = jwt.encode(
        {
            "sub": "user-1",
            "role": "authenticated",
            "app_role": "reviewer",
            "aud": settings.jwt_audience,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        settings.jwt_dev_secret,
        algorithm="HS256",
    )
    assert decode_access_token(token, settings).role == Role.REVIEWER


def test_unknown_app_role_is_rejected():
    settings = _settings()
    token = jwt.encode(
        {
            "sub": "user-1",
            "app_role": "owner",
            "aud": settings.jwt_audience,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        settings.jwt_dev_secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as raised:
        decode_access_token(token, settings)
    assert raised.value.status_code == 401


def test_supabase_authenticated_role_maps_to_public_user(monkeypatch):
    settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        jwt_jwks_url="https://project.supabase.co/auth/v1/.well-known/jwks.json",
        jwt_issuer="https://project.supabase.co/auth/v1",
        jwt_audience="authenticated",
    )

    class FakeJwks:
        def get_signing_key_from_jwt(self, _token):
            return SimpleNamespace(key="public-key")

    claims = {
        "sub": "supabase-user",
        "role": "authenticated",
        "aud": "authenticated",
        "iss": settings.jwt_issuer,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
    }
    monkeypatch.setattr(security, "_jwks_client", lambda _url: FakeJwks())
    monkeypatch.setattr(security.jwt, "decode", lambda *_a, **_k: claims)

    assert decode_access_token("token", settings).role == Role.PUBLIC_USER

    claims["app_role"] = "admin"
    assert decode_access_token("token", settings).role == Role.ADMIN


# --- auth rate limit ----------------------------------------------------------


def test_auth_endpoints_are_rate_limited():
    settings = _settings(rate_limit_auth_per_minute=2)
    app.dependency_overrides[get_settings] = lambda: settings
    rl.reset_limiters()
    try:
        client = TestClient(app)
        first = client.post("/api/v1/auth/dev-token", json={"subject": "citizen-1"})
        second = client.post("/api/v1/auth/dev-token", json={"subject": "citizen-2"})
        third = client.post("/api/v1/auth/dev-token", json={"subject": "citizen-3"})
    finally:
        app.dependency_overrides.clear()
        rl.reset_limiters()
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "RATE_LIMITED"


# --- inactive accounts --------------------------------------------------------


def _db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[User.__table__])
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_inactive_account_cannot_submit_or_administer_sources():
    db = _db()
    principal = Principal(subject="disabled-user", role=Role.ADMIN)
    db.add(User(external_subject="disabled-user", role="admin", status="disabled"))
    db.commit()

    with pytest.raises(AccountInactive):
        _ensure_user(db, principal)
    with pytest.raises(AccountInactive):
        _actor(db, principal)


def test_ensure_active_allows_missing_and_active_rows():
    db = _db()
    ensure_active(None)
    ensure_active(User(external_subject="active", status="active"))
    with pytest.raises(AccountInactive):
        ensure_active(User(external_subject="off", status="suspended"))


def test_inactive_reviewer_is_forbidden_by_the_dependency():
    db = _db()
    db.add(User(external_subject="disabled-reviewer", role="reviewer", status="disabled"))
    db.commit()
    with pytest.raises(HTTPException) as raised:
        review_api.active_reviewer(
            Principal(subject="disabled-reviewer", role=Role.REVIEWER), db
        )
    assert raised.value.status_code == 403


def test_missing_reviewer_row_is_allowed_until_first_write():
    db = _db()
    principal = Principal(subject="new-reviewer", role=Role.REVIEWER)
    assert review_api.active_reviewer(principal, db) is principal


def test_provider_role_claim_does_not_grant_privileges_with_external_jwks(monkeypatch):
    """An IdP `role: reviewer` without an explicit app_role stays public_user."""
    settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        jwt_jwks_url="https://idp.example/.well-known/jwks.json",
        jwt_issuer="https://idp.example",
        jwt_audience="election-api",
    )

    class FakeJwks:
        def get_signing_key_from_jwt(self, _token):
            return SimpleNamespace(key="public-key")

    claims = {
        "sub": "idp-user",
        "role": "reviewer",
        "aud": settings.jwt_audience,
        "iss": settings.jwt_issuer,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
    }
    monkeypatch.setattr(security, "_jwks_client", lambda _url: FakeJwks())
    monkeypatch.setattr(security.jwt, "decode", lambda *_a, **_k: claims)

    assert decode_access_token("token", settings).role == Role.PUBLIC_USER

    claims["app_role"] = "reviewer"
    assert decode_access_token("token", settings).role == Role.REVIEWER
