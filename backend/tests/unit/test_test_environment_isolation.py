"""The suite always runs in the test environment, whatever the caller exported."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def test_app_env_is_forced_to_test():
    assert os.environ["APP_ENV"] == "test"


def test_inherited_development_env_does_not_leak_into_tests():
    """Run the check above in a fresh pytest process that inherits APP_ENV=development."""
    env = {**os.environ, "APP_ENV": "development"}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "tests/unit/test_test_environment_isolation.py::test_app_env_is_forced_to_test"],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
