"""Private object storage adapter for S3-compatible stores (AWS S3, MinIO).

The adapter implements AWS Signature Version 4 query-string signing directly so
that private object storage and presigned URLs work without adding a vendor SDK
to the runtime dependency set.

Only the operations the MVP needs are exposed: store, read, head, delete and
presign. Objects are private by default; a signed URL is the only way to reach
one. Signed URLs are short lived (300 seconds by default) so that a leaked link
cannot be used as a permanent public URL.

The signer is deliberately kept independent of the HTTP client so that the
signature can be unit tested without a live endpoint.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import mimetypes
import os
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import httpx

if TYPE_CHECKING:
    from app.core.config import Settings

ALGORITHM = "AWS4-HMAC-SHA256"
SERVICE = "s3"
UNSIGNED_PAYLOAD = "UNSIGNED-PAYLOAD"
DEFAULT_EXPIRY_SECONDS = 300
DEFAULT_REGION = "us-east-1"
DEFAULT_TIMEOUT_SECONDS = 15.0


class StorageError(RuntimeError):
    """Raised when the object store rejects a request or cannot serve one."""


class ObjectNotFound(StorageError):
    """Raised when the requested key does not exist in the bucket."""


@dataclass(frozen=True)
class StorageSettings:
    """Connection settings for an S3-compatible bucket."""

    endpoint_url: str
    bucket: str
    access_key: str
    secret_key: str
    region: str = DEFAULT_REGION


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def derive_signing_key(secret_key: str, date_stamp: str, region: str, service: str = SERVICE) -> bytes:
    """Derive the SigV4 signing key for a date/region/service scope."""
    key_date = _hmac(f"AWS4{secret_key}".encode(), date_stamp)
    key_region = _hmac(key_date, region)
    key_service = _hmac(key_region, service)
    return _hmac(key_service, "aws4_request")


def _uri_encode(value: str, encode_slash: bool = True) -> str:
    """RFC 3986 percent-encoding as required by SigV4."""
    safe = "-_.~"
    if not encode_slash:
        safe += "/"
    return urllib.parse.quote(value, safe=safe)


def canonical_query_string(pairs: list[tuple[str, str]]) -> str:
    """Build the canonical query string: sorted and percent-encoded."""
    return "&".join(f"{_uri_encode(key)}={_uri_encode(value)}" for key, value in sorted(pairs))


def encode_object_key(key: str) -> str:
    """Encode an object key as a URL path, keeping ``/`` as a separator."""
    return "/".join(_uri_encode(segment, encode_slash=False) for segment in key.split("/"))


def _canonical_request(
    method: str,
    canonical_uri: str,
    query: str,
    headers: dict[str, str],
    signed_headers: list[str],
    payload_hash: str,
) -> str:
    canonical_header_block = "".join(f"{name}:{headers[name]}\n" for name in signed_headers)
    return "\n".join(
        [
            method.upper(),
            canonical_uri,
            query,
            canonical_header_block,
            ";".join(signed_headers),
            payload_hash,
        ]
    )


def presign(
    settings: StorageSettings,
    key: str,
    method: str = "GET",
    expires_seconds: int = DEFAULT_EXPIRY_SECONDS,
    now: dt.datetime | None = None,
    extra_headers: dict[str, str] | None = None,
) -> str:
    """Return a presigned URL that authorises a single request for ``key``.

    ``extra_headers`` are signed as well, so a client using the URL must send
    exactly the same header values.
    """
    if not key:
        raise ValueError("object key is required")
    if expires_seconds <= 0:
        raise ValueError("expires_seconds must be positive")

    moment = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    amz_date = moment.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = moment.strftime("%Y%m%d")
    scope = f"{date_stamp}/{settings.region}/{SERVICE}/aws4_request"

    endpoint = settings.endpoint_url.rstrip("/")
    parsed = urllib.parse.urlsplit(endpoint)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError("storage endpoint must be an absolute URL")

    canonical_uri = f"/{_uri_encode(settings.bucket)}/{encode_object_key(key)}"
    headers = {"host": parsed.netloc}
    signed_headers = ["host"]
    for name, value in sorted((extra_headers or {}).items()):
        headers[name.lower()] = " ".join(value.split())
        signed_headers.append(name.lower())
    signed_headers.sort()

    query_pairs = [
        ("X-Amz-Algorithm", ALGORITHM),
        ("X-Amz-Credential", f"{settings.access_key}/{scope}"),
        ("X-Amz-Date", amz_date),
        ("X-Amz-Expires", str(expires_seconds)),
        ("X-Amz-SignedHeaders", ";".join(signed_headers)),
    ]
    query = canonical_query_string(query_pairs)

    canonical = _canonical_request(method, canonical_uri, query, headers, signed_headers, UNSIGNED_PAYLOAD)
    string_to_sign = "\n".join(
        [
            ALGORITHM,
            amz_date,
            scope,
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        ]
    )
    signature = hmac.new(
        derive_signing_key(settings.secret_key, date_stamp, settings.region),
        string_to_sign.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    return f"{endpoint}{canonical_uri}?{query}&X-Amz-Signature={signature}"


class ObjectStorage(Protocol):
    """Minimal private-object-store contract used by the submission pipeline."""

    def put_object(self, key: str, data: bytes, content_type: str) -> None: ...

    def get_object(self, key: str) -> bytes: ...

    def head_object(self, key: str) -> dict[str, object]: ...

    def delete_object(self, key: str) -> None: ...

    def presigned_url(self, key: str, expires_seconds: int = DEFAULT_EXPIRY_SECONDS) -> str | None: ...


class S3ObjectStorage:
    """S3-compatible object storage addressed with SigV4 query signing."""

    def __init__(
        self,
        settings: StorageSettings,
        client: httpx.Client | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._settings = settings
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def presigned_url(self, key: str, expires_seconds: int = DEFAULT_EXPIRY_SECONDS) -> str:
        return presign(self._settings, key, "GET", expires_seconds)

    def presigned_put_url(self, key: str, expires_seconds: int = DEFAULT_EXPIRY_SECONDS) -> str:
        return presign(self._settings, key, "PUT", expires_seconds)

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        url = presign(self._settings, key, "PUT")
        try:
            response = self._client.put(url, content=data, headers={"Content-Type": content_type})
        except httpx.HTTPError as exc:
            raise StorageError("object upload failed") from exc
        if response.status_code >= 400:
            raise StorageError(f"object upload failed with status {response.status_code}")

    def get_object(self, key: str) -> bytes:
        url = presign(self._settings, key, "GET")
        try:
            response = self._client.get(url)
        except httpx.HTTPError as exc:
            raise StorageError("object download failed") from exc
        if response.status_code == 404:
            raise ObjectNotFound(key)
        if response.status_code >= 400:
            raise StorageError(f"object download failed with status {response.status_code}")
        return response.content

    def head_object(self, key: str) -> dict[str, object]:
        url = presign(self._settings, key, "HEAD")
        try:
            response = self._client.head(url)
        except httpx.HTTPError as exc:
            raise StorageError("object metadata lookup failed") from exc
        if response.status_code == 404:
            raise ObjectNotFound(key)
        if response.status_code >= 400:
            raise StorageError(f"object metadata lookup failed with status {response.status_code}")
        return {
            "content_type": response.headers.get("Content-Type"),
            "size_bytes": int(response.headers.get("Content-Length", 0)),
        }

    def delete_object(self, key: str) -> None:
        url = presign(self._settings, key, "DELETE")
        try:
            response = self._client.delete(url)
        except httpx.HTTPError as exc:
            raise StorageError("object deletion failed") from exc
        if response.status_code == 404:
            raise ObjectNotFound(key)
        if response.status_code >= 400:
            raise StorageError(f"object deletion failed with status {response.status_code}")


class InMemoryObjectStorage:
    """Deterministic in-memory store used by tests and local development."""

    def __init__(self) -> None:
        self._objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        self._objects[key] = (data, content_type)

    def get_object(self, key: str) -> bytes:
        try:
            return self._objects[key][0]
        except KeyError as exc:
            raise ObjectNotFound(key) from exc

    def head_object(self, key: str) -> dict[str, object]:
        try:
            data, content_type = self._objects[key]
        except KeyError as exc:
            raise ObjectNotFound(key) from exc
        return {"content_type": content_type, "size_bytes": len(data)}

    def delete_object(self, key: str) -> None:
        if key not in self._objects:
            raise ObjectNotFound(key)
        del self._objects[key]

    def presigned_url(self, key: str, expires_seconds: int = DEFAULT_EXPIRY_SECONDS) -> str:
        return f"memory://{key}?expires={expires_seconds}"


_KEY_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$")
_DIR_MODE = 0o700
_FILE_MODE = 0o600


class LocalObjectStorage:
    """Private single-host object store for demos without S3 credentials.

    Objects live under a private directory (0700) as files readable only by the
    service user (0600). Keys are validated segment by segment and resolved
    paths must stay inside the root, so a key can never traverse out of it.
    Symlinks are never followed. There is deliberately no public or signed URL:
    the directory must never be served statically.
    """

    def __init__(self, root: str | os.PathLike[str]) -> None:
        if not str(root).strip():
            raise StorageError("local storage directory is not configured")
        path = Path(root).expanduser()
        path.mkdir(mode=_DIR_MODE, parents=True, exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            raise StorageError("local storage root must be a real directory")
        os.chmod(path, _DIR_MODE)
        self._root = path.resolve()

    @property
    def root(self) -> Path:
        return self._root

    def _path(self, key: str) -> Path:
        if not isinstance(key, str) or not key or len(key) > 1024:
            raise StorageError("invalid object key")
        if "\\" in key or "\x00" in key or key.startswith("/"):
            raise StorageError("invalid object key")
        segments = key.split("/")
        for segment in segments:
            if segment in {"", ".", ".."} or not _KEY_SEGMENT.fullmatch(segment):
                raise StorageError("invalid object key")
        candidate = self._root.joinpath(*segments)
        # Defence in depth: the parent chain must not escape through symlinks.
        try:
            parent = candidate.parent.resolve(strict=False)
        except OSError as exc:  # pragma: no cover - platform dependent
            raise StorageError("invalid object key") from exc
        if parent != self._root and self._root not in parent.parents:
            raise StorageError("invalid object key")
        return candidate

    def _ensure_parents(self, path: Path) -> None:
        relative = path.parent.relative_to(self._root)
        current = self._root
        for part in relative.parts:
            current = current / part
            try:
                current.mkdir(mode=_DIR_MODE)
            except FileExistsError:
                if current.is_symlink() or not current.is_dir():
                    raise StorageError("invalid object key") from None

    def put_object(self, key: str, data: bytes, content_type: str) -> None:  # noqa: ARG002
        path = self._path(key)
        self._ensure_parents(path)
        temp = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(6).hex()}.tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(temp, flags, _FILE_MODE)
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
            except BaseException:
                temp.unlink(missing_ok=True)
                raise
            os.chmod(temp, _FILE_MODE)
            os.replace(temp, path)
        except OSError as exc:
            temp.unlink(missing_ok=True)
            raise StorageError("object upload failed") from exc

    def get_object(self, key: str) -> bytes:
        path = self._path(key)
        try:
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except FileNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        except OSError as exc:
            raise StorageError("object download failed") from exc
        with os.fdopen(descriptor, "rb") as handle:
            return handle.read()

    def head_object(self, key: str) -> dict[str, object]:
        path = self._path(key)
        try:
            stat = path.lstat()
        except FileNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        if not path.is_file() or path.is_symlink():
            raise ObjectNotFound(key)
        content_type, _ = mimetypes.guess_type(path.name)
        return {"content_type": content_type or "application/octet-stream", "size_bytes": stat.st_size}

    def delete_object(self, key: str) -> None:
        path = self._path(key)
        try:
            path.unlink()
        except FileNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        except OSError as exc:
            raise StorageError("object deletion failed") from exc

    def presigned_url(self, key: str, expires_seconds: int = DEFAULT_EXPIRY_SECONDS) -> None:  # noqa: ARG002
        """Local objects are never exposed by URL."""
        return None


def build_storage(settings: StorageSettings) -> ObjectStorage:
    """Create the configured production storage adapter."""
    if not settings.access_key or not settings.secret_key:
        raise StorageError("object storage credentials are not configured")
    return S3ObjectStorage(settings)


def build_storage_from_settings(settings: Settings | None = None) -> ObjectStorage:
    """Single factory used by the API and workers: S3 by default, local when configured."""
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()
    if settings.storage_backend == "azure":
        from app.services.azure_storage import AzureBlobStorage

        return AzureBlobStorage(
            connection_string=settings.azure_storage_connection_string,
            container=settings.azure_storage_container,
        )
    if settings.storage_backend == "local":
        if not settings.local_storage_dir.strip():
            raise StorageError("LOCAL_STORAGE_DIR is required when STORAGE_BACKEND=local")
        return LocalObjectStorage(settings.local_storage_dir)
    return build_storage(
        StorageSettings(
            endpoint_url=settings.s3_endpoint_url,
            bucket=settings.s3_bucket,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
        )
    )
