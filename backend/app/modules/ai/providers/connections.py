"""One open connection to each AI service, kept between requests.

Every question needs three to six requests. Opening a new encrypted connection for each cost
several trips to the service and back before the question itself was even sent.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

_KEPT_SECONDS = 60.0
_client: httpx.Client | None = None
_lock = threading.Lock()


def _shared() -> httpx.Client:
    global _client
    with _lock:
        if _client is None or _client.is_closed:
            _client = httpx.Client(
                follow_redirects=False, trust_env=False,
                limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=_KEPT_SECONDS),
                # No cookie is ever kept: one person's request must not be linked to the next.
                cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])))
        return _client


@contextmanager
def client_for(transport: httpx.BaseTransport | None, timeout: float) -> Iterator[tuple[httpx.Client, float]]:
    """A client and the time limit to pass with each request. With ``transport``, its own client."""
    if transport is None:
        yield _shared(), timeout
        return
    with httpx.Client(transport=transport, timeout=timeout, follow_redirects=False, trust_env=False) as client:
        yield client, timeout
