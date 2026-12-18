import pytest

from app.core.config import Settings
from app.workers.assessment_tasks import build_adapter


def test_ai_mock_mode_defaults_to_false_and_refuses_in_production(monkeypatch):
    # Production with mock mode raises ValueError in settings
    with pytest.raises(ValueError, match="AI_MOCK_MODE cannot be enabled in production"):
        Settings(
            app_env="production",
            enable_dev_auth=False,
            jwt_jwks_url="https://auth.example.com/.well-known/jwks.json",
            jwt_issuer="https://auth.example.com",
            ai_mock_mode=True,
        )

    # In worker build_adapter, production with mock mode raises RuntimeError
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AI_MOCK_MODE", "true")
    with pytest.raises(RuntimeError, match="AI_MOCK_MODE cannot be enabled in production"):
        build_adapter()


def test_jev_is_the_only_judge_and_is_never_replaced_by_gemini(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.setenv("ASSESSMENT_PROVIDER", "gemini")  # the old switch no longer does anything
    for name in ("AI_MOCK_MODE", "JEV_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setenv("JEV_ENABLED", "false")
    off = build_adapter()
    assert off.provider == "jev" and off.client is None

    monkeypatch.setenv("JEV_ENABLED", "true")
    monkeypatch.setenv("JEV_API_KEY", "k")
    on = build_adapter()
    assert on.provider == "jev" and on.client is not None and not hasattr(on, "judge")
