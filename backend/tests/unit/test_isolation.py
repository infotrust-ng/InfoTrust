"""The tests themselves must not use this computer's keys or leave this computer."""

import socket

import httpx
import pytest

from app.core.config import Settings


def test_settings_do_not_come_from_the_key_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("ELEVENLABS_API_KEY=real\nGEMINI_API_KEY=real\n")
    monkeypatch.chdir(tmp_path)
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x")
    assert (settings.elevenlabs_api_key, settings.gemini_api_key) == ("", "")


def test_no_test_can_reach_another_computer():
    with pytest.raises(AssertionError, match="tried to reach api.elevenlabs.io"):
        httpx.get("https://api.elevenlabs.io/v1/models", trust_env=False)
    with socket.socket() as line, pytest.raises(AssertionError, match="tried to reach"):
        line.connect(("192.0.2.1", 443))
