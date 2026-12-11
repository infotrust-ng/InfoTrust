"""The container command must listen on the platform-assigned port.

Runs the Dockerfile's real CMD with stub ``uvicorn`` and ``alembic`` executables
on PATH, so no Docker daemon, database or network is needed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"


def _cmd() -> list[str]:
    match = re.search(r"^CMD (\[.*\])\s*$", DOCKERFILE.read_text(), re.M)
    assert match, "Dockerfile must use an exec-form CMD"
    return json.loads(match.group(1))


def _stub(directory: Path, name: str, exit_code: int = 0) -> None:
    path = directory / name
    path.write_text(f'#!/bin/sh\necho "{name} $*" >> "$STUB_LOG"\nexit {exit_code}\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _run(tmp_path: Path, env: dict[str, str], alembic_exit: int = 0) -> tuple[int, list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _stub(bin_dir, "uvicorn")
    _stub(bin_dir, "alembic", alembic_exit)
    log = tmp_path / "calls.log"
    log.unlink(missing_ok=True)
    base = {"PATH": f"{bin_dir}:/usr/bin:/bin", "STUB_LOG": str(log)}
    completed = subprocess.run(_cmd(), env={**base, **env}, timeout=20)
    calls = log.read_text().splitlines() if log.exists() else []
    return completed.returncode, calls


pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="requires a POSIX shell")


def test_listens_on_platform_assigned_port(tmp_path: Path) -> None:
    code, calls = _run(tmp_path, {"PORT": "4321"})
    assert code == 0
    assert calls == ["uvicorn app.main:app --host 0.0.0.0 --port 4321"]


def test_defaults_to_port_8000_without_port(tmp_path: Path) -> None:
    code, calls = _run(tmp_path, {})
    assert code == 0
    assert calls == ["uvicorn app.main:app --host 0.0.0.0 --port 8000"]


def test_migrations_run_only_when_opted_in(tmp_path: Path) -> None:
    _, calls = _run(tmp_path, {"PORT": "4321"})
    assert not any(call.startswith("alembic") for call in calls)
    _, calls = _run(tmp_path, {"PORT": "4321", "RUN_DB_MIGRATIONS": "true"})
    assert calls == ["alembic upgrade head", "uvicorn app.main:app --host 0.0.0.0 --port 4321"]


def test_failed_migration_stops_startup(tmp_path: Path) -> None:
    code, calls = _run(tmp_path, {"RUN_DB_MIGRATIONS": "true"}, alembic_exit=1)
    assert code == 1
    assert calls == ["alembic upgrade head"]


def test_port_value_cannot_inject_shell_commands(tmp_path: Path) -> None:
    code, calls = _run(tmp_path, {"PORT": "8000; touch pwned"})
    assert calls == ["uvicorn app.main:app --host 0.0.0.0 --port 8000; touch pwned"]
    assert not (Path(os.getcwd()) / "pwned").exists()
