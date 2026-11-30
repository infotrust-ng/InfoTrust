"""Safe rendering of network configuration and errors."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlparse

_SENSITIVE_QUERY_KEYS = frozenset({"key", "apikey", "api_key", "token", "secret", "password"})


def redact_url(url: object) -> str:
    if not isinstance(url, str) or not url:
        return "<redacted>"
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "<redacted-host>"
        port = f":{parsed.port}" if parsed.port is not None else ""
    except ValueError:
        return "<redacted>"
    scheme = parsed.scheme or "https"
    path = "/<redacted-path>" if parsed.path and parsed.path != "/" else ""
    query = "?<redacted-query>" if parsed.query else ""
    return f"{scheme}://{host}{port}{path}{query}"


def url_has_embedded_credentials(url: object) -> bool:
    if not isinstance(url, str) or not url:
        return False
    try:
        parsed = urlparse(url)
        if parsed.username or parsed.password:
            return True
        return any(name.lower() in _SENSITIVE_QUERY_KEYS for name, _ in parse_qsl(parsed.query))
    except ValueError:
        return True


def redact_exception(exc: BaseException) -> str:
    return f"{type(exc).__name__} (details redacted)"
