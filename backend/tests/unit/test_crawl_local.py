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


def test_chosen_pages_are_the_only_ones_fetched_and_people_lists_are_refused(monkeypatch):
    source, fetched, waits = _source("INEC", rate_limit_per_minute=6), [], []

    def record(db, src, url, *, fetch, before_fetch):
        fetched.append(url)
        return Row(result_status="succeeded" if len(fetched) == 1 else "failed"), object() if len(fetched) == 1 else None, None

    monkeypatch.setattr(crawl_local.source_registry, "fetch_and_record", record)
    pages = ["https://inec.example/voters/education", "https://inec.example/elections/calendar"]
    result = crawl_local.fetch_pages(None, source, pages, pace=waits.append)
    assert fetched == pages and waits == [10]
    assert result == {"fetched": 2, "changed": 1, "status": "succeeded"}
    with pytest.raises(SystemExit):
        crawl_local.fetch_pages(None, source, ["https://inec.example/final-list.pdf"])


def test_only_the_named_governorship_notice_is_excepted_from_the_people_list_rule():
    may = crawl_local.source_registry._may_list_people
    notice = "https://www.inecnigeria.org/press/updated-final-list-of-candidates-for-2027-governorship-election"
    assert not may(notice) and not may(notice + "/") and not may(notice + "?ref=home")
    for url in (
        # The per-state candidate PDFs the notice links to stay refused.
        "https://www.inecnigeria.org/documents/uploads/2026/10/6ee29a2b-final-list-abia-governorship.pdf",
        # Same path on another host, a lookalike path, and the other candidate notices.
        "https://inecnigeria.example/press/updated-final-list-of-candidates-for-2027-governorship-election",
        "https://www.inecnigeria.org/press/updated-final-list-of-candidates-for-2027-governorship-election-2",
        "https://www.inecnigeria.org/press/final-list-of-candidates-for-2027-state-houses-of-assembly-elections",
        "https://www.inecnigeria.org/press/updated-list-of-candidates-for-2027-presidential-election",
    ):
        assert may(url), url
