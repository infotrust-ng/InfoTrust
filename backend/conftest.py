"""Test isolation for every backend test path (``tests`` and ``app/modules/ai/tests``).

The test environment is forced, not defaulted: an inherited ``APP_ENV=development``
(for example from a local demo env file) switches the rate limiter to the shared Redis
store and changes the extraction path, which made isolated runs fail. Individual tests
may still override it with ``monkeypatch``.
"""

import os

os.environ["APP_ENV"] = "test"
