from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.workers import extraction_tasks


def settings(**overrides):
    return Settings(_env_file=None, enable_dev_auth=True, jwt_dev_secret="unit-test-only",
                    gemini_api_key="fake-provider-key", **overrides)


@pytest.mark.parametrize(("enabled", "mode", "live_opt_in", "mock", "expect_provider"), [
    (False, "development", False, False, False),
    (True, "development", False, False, True),
    (True, "test", False, False, False),
    (True, "test", True, False, True),
    (True, "test", True, True, False),
])
def test_worker_extraction_switch(monkeypatch, enabled, mode, live_opt_in, mock, expect_provider):
    config = settings(app_env=mode, ai_claim_extraction_enabled=enabled,
                      allow_live_claim_extraction_tests=live_opt_in, ai_mock_mode=mock)
    monkeypatch.setattr(extraction_tasks, "get_settings", lambda: config)
    provider = Mock()
    monkeypatch.setattr(extraction_tasks, "GeminiMediaProvider", provider)
    for build in (extraction_tasks._text_extractor, extraction_tasks._media_extractor):
        assert callable(build()) == expect_provider
    assert provider.call_count == (2 if expect_provider else 0)


def test_extraction_disabled_by_default(monkeypatch):
    monkeypatch.delenv("AI_CLAIM_EXTRACTION_ENABLED", raising=False)
    assert settings().ai_claim_extraction_enabled is False


def test_enabled_extraction_validates_key_at_startup():
    with pytest.raises(ValidationError, match="GEMINI_API_KEY is required when AI claim extraction"):
        Settings(_env_file=None, enable_dev_auth=True, jwt_dev_secret="unit-test-only",
                 ai_claim_extraction_enabled=True, ai_mock_mode=False, gemini_api_key=" ")
