import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app


def test_qa_ask_unconfigured_returns_503(monkeypatch):
    client = TestClient(app)
    # Ensure no API key and no mock mode
    settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        jwt_jwks_url="https://auth.example.com/.well-known/jwks.json",
        jwt_issuer="https://auth.example.com",
        gemini_api_key="",
        ai_mock_mode=False,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        res = client.post("/api/v1/qa/ask", json={"text": "When do polling units open?"})
        assert res.status_code == 503
        assert "not configured" in res.text
    finally:
        app.dependency_overrides.clear()


def test_qa_ask_with_mock_provider(monkeypatch):
    client = TestClient(app)
    settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        jwt_dev_secret="secret-dev",
        gemini_api_key="",
        ai_mock_mode=True,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        res = client.post("/api/v1/qa/ask", json={"text": "When do polling units open in Lagos?"})
        assert res.status_code == 200
        assert res.json()["request_id"] is not None
        data = res.json()["data"]
        assert "outcome" in data
        assert "schema_version" in data
    finally:
        app.dependency_overrides.clear()
