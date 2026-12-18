"""Bounded HTTP fetches with DNS and connection destination validation.

The connection dials a validated IP directly, while Host and TLS SNI retain the
validated hostname. Redirects are followed only after a fresh validation.
"""

import hashlib
import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit


MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 3
USER_AGENT = "ElectionVerificationCrawler/0.1 (+contact project administrator)"
ALLOWED_CONTENT_TYPES = ("text/", "application/rss+xml", "application/atom+xml", "application/xml", "application/json")


class FetchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def canonicalize_url(url: str) -> str:
    try:
        if any(ord(ch) < 32 or ch == "\\" for ch in url):
            raise ValueError("control character or backslash")
        parts = urlsplit(url.strip())
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            raise ValueError("unsupported URL")
        if "@" in parts.netloc or len(parts.fragment) > 2048:
            raise ValueError("credentials or invalid fragment")
        host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("IP literals are not approved source hostnames")
        if not host or len(host) > 253:
            raise ValueError("invalid hostname")
        port = parts.port
        if port not in (None, 80, 443):
            raise ValueError("nonstandard port")
        scheme = parts.scheme.lower()
        netloc = host if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443) else f"{host}:{port}"
        path = parts.path or "/"
        decoded_path = unquote(path)
        if "\\" in decoded_path or any(segment in (".", "..") for segment in decoded_path.split("/")):
            raise ValueError("ambiguous path")
        query = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)), doseq=True)
        return urlunsplit((scheme, netloc, path, query, ""))
    except (ValueError, UnicodeError) as exc:
        raise FetchError("INVALID_URL", "URL must be a public HTTP(S) URL") from exc


def _public_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value)
    return ip.is_global and not ip.is_private and not ip.is_loopback and not ip.is_link_local and not ip.is_multicast and not ip.is_reserved


def path_is_allowed(path: str, allowed_paths: list[str] | None) -> bool:
    return not allowed_paths or any(path == prefix.rstrip("/") or path.startswith(prefix.rstrip("/") + "/") for prefix in allowed_paths)


def validate_destination(url: str, allowed_domains: list[str], allowed_paths: list[str] | None = None, resolver=None) -> tuple[str, str]:
    canonical = canonicalize_url(url)
    parts = urlsplit(canonical)
    host = parts.hostname or ""
    allowed = {d.encode("idna").decode("ascii").lower().rstrip(".") for d in allowed_domains}
    if not allowed or host not in allowed:
        raise FetchError("DOMAIN_DENIED", "Destination is outside the approved source domains")
    if not path_is_allowed(parts.path, allowed_paths):
        raise FetchError("PATH_DENIED", "Destination path is not approved")
    try:
        addresses = resolver(host, parts.port or (443 if parts.scheme == "https" else 80)) if resolver else socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
        ips = sorted({entry[4][0] for entry in addresses})
    except (OSError, ValueError) as exc:
        raise FetchError("DNS_FAILURE", "Destination could not be resolved") from exc
    if not ips or not all(_public_ip(ip) for ip in ips):
        raise FetchError("UNSAFE_DESTINATION", "Destination resolves to a non-public address")
    return canonical, ips[0]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port=port, timeout=timeout)
        self._pinned_ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port=port, timeout=timeout, context=ssl.create_default_context())
        self._pinned_ip = ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


@dataclass(frozen=True)
class FetchResult:
    requested_url: str
    final_url: str
    status: int
    content_type: str | None
    etag: str | None
    last_modified: str | None
    body: bytes
    content_hash: str | None
    duration_ms: int


def fetch_source_url(url: str, **kwargs) -> "FetchResult":
    """Fetch for approved sources, which may publish notices as PDF."""
    return fetch_url(url, accept_pdf=True, **kwargs)


def fetch_url(
    url: str, *, allowed_domains: list[str], allowed_paths: list[str] | None = None,
    etag: str | None = None, last_modified: str | None = None,
    resolver=None, timeout: float = 8, max_bytes: int = MAX_RESPONSE_BYTES, accept_pdf: bool = False,
) -> FetchResult:
    """Fetch one validated URL. PDFs are refused unless the caller opts in."""
    requested = canonicalize_url(url)
    current = requested
    started = time.monotonic()
    for _ in range(MAX_REDIRECTS + 1):
        current, ip = validate_destination(current, allowed_domains, allowed_paths, resolver)
        parts = urlsplit(current)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        connection = (_PinnedHTTPSConnection if parts.scheme == "https" else _PinnedHTTPConnection)(parts.hostname or "", ip, port, timeout)
        headers = {"Host": parts.netloc, "User-Agent": USER_AGENT, "Accept": "text/html,text/plain,application/xml,application/rss+xml,application/atom+xml,application/json" + (",application/pdf" if accept_pdf else ""), "Accept-Encoding": "identity"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        try:
            connection.request("GET", urlunsplit(("", "", parts.path, parts.query, "")), headers=headers)
            response = connection.getresponse()
            status = response.status
            if status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FetchError("INVALID_REDIRECT", "Redirect has no location")
                current = urljoin(current, location)
                continue
            content_type = response.getheader("Content-Type")
            mime = (content_type or "").split(";", 1)[0].strip().lower()
            is_pdf = accept_pdf and mime == "application/pdf"
            if status != 304 and not is_pdf and not any(mime.startswith(prefix) for prefix in ALLOWED_CONTENT_TYPES):
                raise FetchError("UNSUPPORTED_CONTENT", "Source returned an unsupported content type")
            limit = max(max_bytes, MAX_PDF_BYTES) if is_pdf else max_bytes
            body = response.read(limit + 1) if status != 304 else b""
            if len(body) > limit:
                raise FetchError("TOO_LARGE", "Source response exceeds size limit")
            return FetchResult(requested, current, status, content_type, response.getheader("ETag"), response.getheader("Last-Modified"), body, hashlib.sha256(body).hexdigest() if status == 200 else None, int((time.monotonic() - started) * 1000))
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            raise FetchError("FETCH_FAILURE", "Source could not be fetched") from exc
        finally:
            connection.close()
    raise FetchError("TOO_MANY_REDIRECTS", "Source redirected too many times")
