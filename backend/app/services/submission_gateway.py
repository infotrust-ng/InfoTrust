"""Submission validation, idempotency and persistence boundary."""

from __future__ import annotations

import hashlib
import ipaddress
import mimetypes
import re
import socket
import urllib.parse
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import Principal, Role
from app.db.models import Submission, User
from app.schemas.submissions import (
    SubmissionCreate,
    SubmissionStatus,
    SubmissionType,
    can_transition,
)
from app.services.storage import ObjectStorage

CONSENT_VERSION = "mvp-v1"
TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
ALLOWED_PORTS = {80, 443}


class SubmissionValidationError(ValueError):
    """Raised when a submission cannot safely enter the pipeline."""


class IdempotencyConflict(RuntimeError):
    """Raised when an idempotency key is reused for different content."""


class SubmissionNotFound(LookupError):
    """Raised when a submission is absent or hidden by owner scoping."""


class QueueUnavailable(RuntimeError):
    """Raised when durable persistence succeeds but queue delivery fails."""


@dataclass(frozen=True)
class MediaPayload:
    data: bytes
    media_type: str
    safe_filename: str
    sha256: str


@dataclass(frozen=True)
class CreateOutcome:
    submission: Submission
    replayed: bool


def canonicalize_url(raw_url: str) -> str:
    """Canonicalise a public HTTP(S) URL without changing resource identity."""
    try:
        parsed = urllib.parse.urlsplit(raw_url.strip())
        port = parsed.port
    except ValueError as exc:
        raise SubmissionValidationError("invalid URL") from exc
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SubmissionValidationError("URL scheme must be http or https")
    if parsed.username is not None or parsed.password is not None:
        raise SubmissionValidationError("URL credentials are not allowed")
    if not parsed.hostname:
        raise SubmissionValidationError("URL hostname is required")
    if port is not None and port not in ALLOWED_PORTS:
        raise SubmissionValidationError("URL port is not allowed")

    try:
        hostname = parsed.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise SubmissionValidationError("invalid URL hostname") from exc
    if ":" in hostname:
        host = f"[{hostname}]"
    else:
        host = hostname
    if port is not None and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"

    path = parsed.path or "/"
    # Preserve path separators and reserved resource delimiters while escaping
    # unsafe bytes and normalising existing percent escapes.
    path = urllib.parse.quote(urllib.parse.unquote(path), safe="/%:@-._~!$&'()*+,;=")
    filtered_query: list[tuple[str, str]] = []
    for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered.startswith("utm_") or lowered in TRACKING_QUERY_KEYS:
            continue
        filtered_query.append((key, value))
    query = urllib.parse.urlencode(sorted(filtered_query), doseq=True)
    return urllib.parse.urlunsplit((scheme, host, path, query, ""))


def _is_prohibited_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError as exc:
        raise SubmissionValidationError("URL hostname did not resolve to an IP address") from exc
    return not ip.is_global


def resolve_public_addresses(hostname: str, port: int) -> tuple[str, ...]:
    """Resolve all addresses and reject the destination if any are non-public."""
    try:
        records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SubmissionValidationError("URL hostname could not be resolved") from exc
    addresses = tuple(sorted({record[4][0] for record in records}))
    if not addresses:
        raise SubmissionValidationError("URL hostname did not resolve")
    if any(_is_prohibited_address(address) for address in addresses):
        raise SubmissionValidationError("URL destination is not public")
    return addresses


def validate_public_url(
    raw_url: str,
    resolver: Callable[[str, int], Iterable[str]] | None = None,
) -> str:
    """Canonicalise and resolve a URL at the server-side network boundary."""
    canonical = canonicalize_url(raw_url)
    parsed = urllib.parse.urlsplit(canonical)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = tuple((resolver or resolve_public_addresses)(parsed.hostname or "", port))
    if not addresses or any(_is_prohibited_address(address) for address in addresses):
        raise SubmissionValidationError("URL destination is not public")
    return canonical


def _safe_filename(filename: str) -> str:
    leaf = PurePath(filename.replace("\\", "/")).name
    clean = re.sub(r"[^A-Za-z0-9._-]", "_", leaf).strip("._")
    if not clean:
        raise SubmissionValidationError("filename is invalid")
    return clean[:120]


def validate_media(payload: SubmissionCreate, max_upload_bytes: int) -> MediaPayload:
    """Decode, size-check and magic-byte check an image or PDF submission."""
    try:
        data = payload.media_bytes()
    except ValueError as exc:
        raise SubmissionValidationError(str(exc)) from exc
    if data is None or not data:
        raise SubmissionValidationError("media content is empty")
    if len(data) > max_upload_bytes:
        raise SubmissionValidationError(f"media exceeds the {max_upload_bytes}-byte limit")

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
        extensions = {".png"}
    elif data.startswith(b"\xff\xd8\xff"):
        detected = "image/jpeg"
        extensions = {".jpg", ".jpeg"}
    elif len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        detected = "image/webp"
        extensions = {".webp"}
    elif data.startswith(b"%PDF-"):
        detected = "application/pdf"
        extensions = {".pdf"}
    else:
        raise SubmissionValidationError("unsupported or unrecognised media content")

    if payload.submission_type == SubmissionType.IMAGE and not detected.startswith("image/"):
        raise SubmissionValidationError("image submission does not contain a supported image")
    if payload.submission_type == SubmissionType.PDF and detected != "application/pdf":
        raise SubmissionValidationError("PDF submission does not contain a PDF")

    declared = (payload.media_type or "").lower().strip()
    if declared and declared not in ({detected, "image/jpg"} if detected == "image/jpeg" else {detected}):
        raise SubmissionValidationError("declared media type does not match file content")
    filename = _safe_filename(payload.filename or "")
    if PurePath(filename).suffix.lower() not in extensions:
        raise SubmissionValidationError("filename extension does not match file content")
    return MediaPayload(
        data=data,
        media_type=detected,
        safe_filename=filename,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def transition_submission(submission: Submission, target: SubmissionStatus) -> None:
    """Apply a validated state transition to a persistent submission."""
    current = SubmissionStatus(submission.status)
    if not can_transition(current, target):
        raise SubmissionValidationError(f"invalid submission transition: {current.value} -> {target.value}")
    submission.status = target.value


def _ensure_user(db: Session, principal: Principal) -> User:
    user = db.scalar(select(User).where(User.external_subject == principal.subject))
    if user is None:
        user = User(external_subject=principal.subject, display_name=None, role=principal.role.value, status="active")
        db.add(user)
        db.flush()
    elif user.role != principal.role.value:
        # Authentication remains authoritative. Keeping the local projection in
        # sync avoids stale role information being used by non-HTTP workers.
        user.role = principal.role.value
    return user


def _expected_values(
    user_id: uuid.UUID,
    payload: SubmissionCreate,
    max_upload_bytes: int,
    resolver: Callable[[str, int], Iterable[str]] | None,
) -> tuple[str | None, str | None, str | None, MediaPayload | None]:
    original_url: str | None = None
    text_input: str | None = None
    object_key: str | None = None
    media: MediaPayload | None = None
    if payload.submission_type == SubmissionType.TEXT:
        text_input = payload.text.strip() if payload.text else None
        if not text_input:
            raise SubmissionValidationError("text content is empty")
    elif payload.submission_type == SubmissionType.URL:
        original_url = validate_public_url(payload.url or "", resolver)
    else:
        media = validate_media(payload, max_upload_bytes)
        object_key = f"submissions/{user_id}/{media.sha256}/{media.safe_filename}"
    return original_url, text_input, object_key, media


def _same_request(
    existing: Submission,
    payload: SubmissionCreate,
    original_url: str | None,
    text_input: str | None,
    object_key: str | None,
) -> bool:
    return (
        existing.submission_type == payload.submission_type.value
        and existing.original_url == original_url
        and existing.text_input == text_input
        and existing.object_key == object_key
    )


def create_submission(
    db: Session,
    principal: Principal,
    payload: SubmissionCreate,
    idempotency_key: str,
    storage: ObjectStorage,
    enqueue: Callable[[str], object],
    max_upload_bytes: int,
    resolver: Callable[[str, int], Iterable[str]] | None = None,
) -> CreateOutcome:
    """Validate, persist and enqueue a submission exactly once per user/key."""
    if not idempotency_key.strip() or len(idempotency_key) > 255:
        raise SubmissionValidationError("Idempotency-Key must be between 1 and 255 characters")
    key = idempotency_key.strip()
    user = _ensure_user(db, principal)
    original_url, text_input, object_key, media = _expected_values(
        user.id, payload, max_upload_bytes, resolver
    )

    existing = db.scalar(
        select(Submission).where(Submission.user_id == user.id, Submission.idempotency_key == key)
    )
    if existing is not None:
        if not _same_request(existing, payload, original_url, text_input, object_key):
            raise IdempotencyConflict("Idempotency-Key was already used for different content")
        if existing.status == SubmissionStatus.FAILED.value:
            transition_submission(existing, SubmissionStatus.QUEUED)
            db.commit()
            try:
                enqueue(str(existing.id))
            except Exception as exc:
                existing.status = SubmissionStatus.FAILED.value
                db.commit()
                raise QueueUnavailable("submission queue is unavailable") from exc
        return CreateOutcome(existing, replayed=True)

    if media is not None and object_key is not None:
        storage.put_object(object_key, media.data, media.media_type)

    submission = Submission(
        user_id=user.id,
        submission_type=payload.submission_type.value,
        original_url=original_url,
        object_key=object_key,
        text_input=text_input,
        status=SubmissionStatus.RECEIVED.value,
        idempotency_key=key,
        consent_version=CONSENT_VERSION,
    )
    db.add(submission)
    transition_submission(submission, SubmissionStatus.VALIDATING)
    transition_submission(submission, SubmissionStatus.QUEUED)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent retry can win the unique (user_id, idempotency_key)
        # insert. Reload and apply the same replay/conflict semantics.
        db.rollback()
        winner = db.scalar(
            select(Submission).where(Submission.user_id == user.id, Submission.idempotency_key == key)
        )
        if winner is None or not _same_request(winner, payload, original_url, text_input, object_key):
            raise IdempotencyConflict("Idempotency-Key was concurrently used for different content")
        return CreateOutcome(winner, replayed=True)

    try:
        enqueue(str(submission.id))
    except Exception as exc:
        submission.status = SubmissionStatus.FAILED.value
        db.commit()
        raise QueueUnavailable("submission queue is unavailable") from exc
    db.refresh(submission)
    return CreateOutcome(submission, replayed=False)


def get_submission_for_principal(
    db: Session,
    submission_id: uuid.UUID,
    principal: Principal,
) -> Submission:
    """Return a submission for its owner or a reviewer/admin; hide all others."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise SubmissionNotFound(str(submission_id))
    if principal.role in {Role.REVIEWER, Role.ADMIN}:
        return submission
    owner_id = db.scalar(select(User.id).where(User.external_subject == principal.subject))
    if owner_id is None or owner_id != submission.user_id:
        raise SubmissionNotFound(str(submission_id))
    return submission


def media_metadata(object_key: str | None) -> tuple[str | None, str | None]:
    """Infer safe display metadata from an internally generated object key."""
    if not object_key:
        return None, None
    filename = object_key.rsplit("/", 1)[-1]
    media_type, _ = mimetypes.guess_type(filename)
    return filename, media_type
