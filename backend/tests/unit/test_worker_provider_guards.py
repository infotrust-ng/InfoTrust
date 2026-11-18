import os
import pytest

from app.core.config import Settings
from app.workers.assessment_tasks import build_adapter, build_optional_jev_adapter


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


def test_assessment_provider_jev_bypassing_jev_enabled_fails_closed(monkeypatch):
    # When ASSESSMENT_PROVIDER=jev and JEV_ENABLED=false, Settings raises ValueError
    with pytest.raises(ValueError, match="ASSESSMENT_PROVIDER cannot be 'jev' when JEV_ENABLED is false"):
        Settings(
            app_env="development",
            enable_dev_auth=True,
            jwt_dev_secret="secret-dev",
            assessment_provider="jev",
            jev_enabled=False,
        )

    # In worker build_adapter, JEV_ENABLED=false raises RuntimeError
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ASSESSMENT_PROVIDER", "jev")
    monkeypatch.setenv("JEV_ENABLED", "false")
    with pytest.raises(RuntimeError, match="ASSESSMENT_PROVIDER cannot be 'jev' when JEV_ENABLED is false"):
        build_adapter()


def test_jev_optional_adapter_disabled_by_default(monkeypatch):
    monkeypatch.setenv("JEV_ENABLED", "false")
    assert build_optional_jev_adapter() is None
