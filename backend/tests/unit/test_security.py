from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.core.security import Role, create_dev_token, decode_access_token


def settings() -> Settings:
    return Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="test-secret-with-at-least-thirty-two-bytes")


def test_dev_token_round_trip_and_role():
    token = create_dev_token("user-123", Role.REVIEWER, settings())
    assert decode_access_token(token, settings()).role == Role.REVIEWER


def test_rejects_expired_and_wrong_audience():
    claims = {"sub": "user", "role": "admin", "aud": "wrong", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    token = jwt.encode(claims, settings().jwt_dev_secret, algorithm="HS256")
    with pytest.raises(HTTPException) as error:
        decode_access_token(token, settings())
    assert error.value.status_code == 401
    claims["aud"] = settings().jwt_audience
    claims["exp"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(HTTPException):
        decode_access_token(jwt.encode(claims, settings().jwt_dev_secret, algorithm="HS256"), settings())


def test_rejects_unknown_role_and_unsigned_token():
    token = jwt.encode({"sub": "user", "role": "owner", "aud": "election-api", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, settings().jwt_dev_secret, algorithm="HS256")
    with pytest.raises(HTTPException):
        decode_access_token(token, settings())
    with pytest.raises(HTTPException):
        decode_access_token("not-a-jwt", settings())


def test_production_rejects_dev_auth():
    with pytest.raises(ValueError):
        Settings(app_env="production", enable_dev_auth=True, jwt_dev_secret="test-secret-with-at-least-thirty-two-bytes")
