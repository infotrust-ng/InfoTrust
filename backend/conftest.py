"""Test isolation for every backend test path (``tests`` and ``app/modules/ai/tests``).

The test environment is forced, not defaulted: an inherited ``APP_ENV=development``
(for example from a local demo env file) switches the rate limiter to the shared Redis
store and changes the extraction path, which made isolated runs fail. Individual tests
may still override it with ``monkeypatch``.
"""

import os

os.environ["APP_ENV"] = "test"

import pytest  # noqa: E402

from app.modules.ai import kept_translations  # noqa: E402


@pytest.fixture(autouse=True)
def _no_kept_translations():
    """What one test had translated is not known to the next."""
    kept_translations.clear()
