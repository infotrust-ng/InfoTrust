"""Test isolation for every backend test path (``tests`` and ``app/modules/ai/tests``).

The test environment is forced, not defaulted: an inherited ``APP_ENV=development``
(for example from a local demo env file) switches the rate limiter to the shared Redis
store and changes the extraction path, which made isolated runs fail. Individual tests
may still override it with ``monkeypatch``.

Tests never read ``backend/.env`` and never leave this computer. With real keys in that
file, a test of "voice is not configured" sent its recording to the paid speech service.
"""

import os
import socket

os.environ["APP_ENV"] = "test"
for _name in ("GEMINI_API_KEY", "ELEVENLABS_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(_name, None)

import pytest  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.modules.ai import kept_translations  # noqa: E402

Settings.model_config["env_file"] = None

_HERE = ("localhost", "127.0.0.1", "::1", "0.0.0.0", "")
_look_up, _connect = socket.getaddrinfo, socket.socket.connect


class OutsideNetwork(AssertionError):
    """A test tried to reach another computer. Give it a stand-in for that service."""


def _local(host) -> bool:
    name = host.decode() if isinstance(host, bytes) else host
    return name is None or name in _HERE or name.startswith("127.")


def _look_up_here(host, *args, **kwargs):
    if not _local(host):
        raise OutsideNetwork(f"a test tried to reach {host}")
    return _look_up(host, *args, **kwargs)


def _connect_here(self, address):
    if self.family != socket.AF_UNIX and not _local(address[0]):
        raise OutsideNetwork(f"a test tried to reach {address[0]}")
    return _connect(self, address)


socket.getaddrinfo, socket.socket.connect = _look_up_here, _connect_here


@pytest.fixture(autouse=True)
def _no_kept_translations():
    """What one test had translated is not known to the next."""
    kept_translations.clear()
