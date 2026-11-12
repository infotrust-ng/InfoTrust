import socket

import pytest

from app.services import fetcher
from app.schemas.sources import SourceCreate


def dns(*addresses):
    def resolve(host, port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port)) for address in addresses]

    return resolve


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "http://127.0.0.1/", "http://[::1]/",
    "http://user:pass@example.org/", "https://example.org:444/",
    "https://example.org\\@internal.local/", "https://example.org/press/%2e%2e/private",
    "https://@example.org/",
])
def test_rejects_non_public_or_malformed_urls(url):
    with pytest.raises(fetcher.FetchError):
        fetcher.canonicalize_url(url)


def test_canonicalization_and_exact_domain_allowlist():
    assert fetcher.canonicalize_url("HTTPS://News.Example.org/a?z=1&a=2#frag") == "https://news.example.org/a?a=2&z=1"
    with pytest.raises(fetcher.FetchError, match="approved source domains"):
        fetcher.validate_destination("https://news.example.org.attacker.invalid/", ["news.example.org"], resolver=dns("8.8.8.8"))
    with pytest.raises(fetcher.FetchError, match="path is not approved"):
        fetcher.validate_destination("https://news.example.org/press-evil", ["news.example.org"], ["/press"], resolver=dns("8.8.8.8"))


@pytest.mark.parametrize("addresses", [("127.0.0.1",), ("8.8.8.8", "10.0.0.1"), ("169.254.169.254",), ("::1",)])
def test_rejects_any_non_public_dns_answer(addresses):
    with pytest.raises(fetcher.FetchError, match="non-public"):
        fetcher.validate_destination("https://news.example.org/", ["news.example.org"], resolver=dns(*addresses))


def test_rejects_redirect_to_unapproved_host(monkeypatch):
    class Response:
        status = 302

        def getheader(self, name):
            return "https://attacker.invalid/private" if name == "Location" else None

    class Connection:
        def __init__(self, *args):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(fetcher, "_PinnedHTTPSConnection", Connection)
    with pytest.raises(fetcher.FetchError, match="approved source domains"):
        fetcher.fetch_url("https://news.example.org/", allowed_domains=["news.example.org"], resolver=dns("8.8.8.8"))


def test_source_requires_review_before_enable():
    payload = {
        "name": "Example", "base_url": "https://news.example.org/press",
        "publisher": "Example", "source_type": "official",
        "allowed_domains": ["news.example.org"], "is_enabled": True,
    }
    with pytest.raises(ValueError, match="robots policy and terms review"):
        SourceCreate(**payload)
