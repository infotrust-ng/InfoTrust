from datetime import datetime, timezone
from types import SimpleNamespace as Row

import pytest

from scripts import crawl_local


def _source(name, **over):
    return Row(**{"id": name, "name": name, "base_url": f"https://{name.lower()}.example/", "is_enabled": True,
                  "approved_at": datetime.now(timezone.utc), **over})


def test_only_an_exactly_named_approved_and_enabled_source_is_crawled():
    sources = [_source("INEC"), _source("INEC 2027"), _source("Off", is_enabled=False), _source("New", approved_at=None)]
    assert crawl_local.choose(sources, "inec").name == "INEC"
    for wanted in ("INE", "Off", "New"):
        with pytest.raises(SystemExit):
            crawl_local.choose(sources, wanted)


def test_database_url_needs_its_own_variable_and_uses_psycopg(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CRAWL_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://must-not-be-used/x")
    with pytest.raises(SystemExit):
        crawl_local.database_url()
    monkeypatch.setenv("CRAWL_DATABASE_URL", "postgres://h/db")
    assert crawl_local.database_url() == "postgresql+psycopg://h/db"
