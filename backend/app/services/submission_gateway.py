"""Submission validation, idempotency and persistence boundary."""

from __future__ import annotations

import hashlib
import logging
import ipaddress
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import tempfile
import urllib.parse
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePath
from typing import TYPE_CHECKING

logger = logging.getLogger(__name__)

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import Principal, Role
from app.db.models import (
    Assessment,
    AuditEvent,
    Claim,
    Document,
    EvidenceItem,
    Report,
    Source,
    Submission,
    User,
)
from app.schemas.submissions import (
    AUTHENTICITY_NOTICE,
    TIMED_SUBMISSION_TYPES,
    SubmissionCreate,
    SubmissionStage,
    SubmissionStatus,
    SubmissionType,
    can_transition,
)
from app.services.accounts import ensure_active
from app.services.assessment import assessment_impact
from app.services.storage import ObjectStorage
from app.services.temporal_eligibility import current_document

if TYPE_CHECKING:
    from app.core.config import Settings

CONSENT_VERSION = "mvp-v1"
MEDIA_VALIDATED_EVENT = "submission.media_validated"
TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
ALLOWED_PORTS = {80, 443}


class SubmissionValidationError(ValueError):
    """Raised when a submission cannot safely enter the pipeline."""


class IdempotencyConflict(RuntimeError):
    """Raised when an idempotency key is reused for different content."""


class SubmissionNotFound(LookupError):
    """Raised when a submission is absent or hidden by owner scoping."""


class MediaTooLarge(SubmissionValidationError):
    """Decoded media exceeds the configured per-type byte limit (HTTP 413)."""


class UnsupportedMediaType(SubmissionValidationError):
    """Media format is unsupported or does not match its declaration (HTTP 415)."""


class QueueUnavailable(RuntimeError):
    """Raised when durable persistence succeeds but queue delivery fails."""


@dataclass(frozen=True)
class MediaPayload:
    data: bytes
    media_type: str
    safe_filename: str
    sha256: str
    duration_ms: int | None = None
    duration_verified: bool = False
    page_count: int | None = None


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


@dataclass(frozen=True)
class MediaLimits:
    """Per-type decoded-byte and duration limits for media submissions."""

    image_bytes: int = 10 * 1024 * 1024
    pdf_bytes: int = 15 * 1024 * 1024
    pdf_pages: int = 30
    audio_bytes: int = 10 * 1024 * 1024
    audio_duration_ms: int = 300_000
    video_bytes: int = 18 * 1024 * 1024
    video_duration_ms: int = 180_000

    @classmethod
    def from_settings(cls, settings: Settings) -> MediaLimits:
        return cls(
            image_bytes=settings.media_max_image_bytes,
            pdf_bytes=settings.media_max_pdf_bytes,
            pdf_pages=settings.media_max_pdf_pages,
            audio_bytes=settings.media_max_audio_bytes,
            audio_duration_ms=settings.media_max_audio_duration_ms,
            video_bytes=settings.media_max_video_bytes,
            video_duration_ms=settings.media_max_video_duration_ms,
        )

    def max_bytes(self, kind: SubmissionType) -> int:
        return {
            SubmissionType.IMAGE: self.image_bytes,
            SubmissionType.PDF: self.pdf_bytes,
            SubmissionType.AUDIO: self.audio_bytes,
            SubmissionType.VIDEO: self.video_bytes,
        }[kind]

    def max_duration_ms(self, kind: SubmissionType) -> int | None:
        return {
            SubmissionType.AUDIO: self.audio_duration_ms,
            SubmissionType.VIDEO: self.video_duration_ms,
        }.get(kind)


@dataclass(frozen=True)
class DetectedMedia:
    kind: SubmissionType
    media_type: str
    extensions: frozenset[str]


_IMAGE_EXT = {
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
}
_AUDIO_EXT = {
    "audio/webm": {".webm", ".weba"},
    "audio/ogg": {".ogg", ".oga", ".opus"},
    "audio/mpeg": {".mp3"},
    "audio/wav": {".wav"},
    "audio/mp4": {".m4a", ".mp4", ".aac"},
    "audio/flac": {".flac"},
}
_VIDEO_EXT = {
    "video/mp4": {".mp4", ".m4v"},
    "video/quicktime": {".mov", ".qt"},
    "video/webm": {".webm"},
}
# Browser/OS aliases for the canonical media types above.
_MEDIA_TYPE_ALIASES = {
    "image/jpg": "image/jpeg",
    "audio/mp3": "audio/mpeg",
    "audio/x-mp3": "audio/mpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/vnd.wave": "audio/wav",
    "audio/x-m4a": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/aac": "audio/mp4",
    "audio/x-flac": "audio/flac",
    "audio/opus": "audio/ogg",
    "application/ogg": "audio/ogg",
    "video/x-quicktime": "video/quicktime",
    "video/x-m4v": "video/mp4",
}
_AUDIO_FTYP_BRANDS = frozenset({b"M4A ", b"M4B ", b"M4P ", b"F4A "})
_MP4_FTYP_BRANDS = frozenset(
    {b"isom", b"iso2", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"dash", b"M4V ", b"MSNV", b"3gp4", b"3gp5"}
)


def canonical_media_type(declared: str | None) -> str:
    """Lower-case, parameter-free, alias-resolved media type."""
    value = (declared or "").split(";", 1)[0].strip().lower()
    return _MEDIA_TYPE_ALIASES.get(value, value)


def _is_mp3(data: bytes) -> bool:
    if data.startswith(b"ID3"):
        return True
    # MPEG audio frame sync: 11 set bits, MPEG version != reserved, layer != reserved.
    return (
        len(data) >= 2
        and data[0] == 0xFF
        and (data[1] & 0xE0) == 0xE0
        and (data[1] & 0x18) != 0x08
        and (data[1] & 0x06) != 0
    )


def detect_media(data: bytes, kind: SubmissionType) -> DetectedMedia:
    """Identify supported media from magic bytes, interpreted for the declared kind.

    Containers shared between audio and video (WebM/EBML and ISO-BMFF) are
    resolved using the declared submission kind; everything else must match.
    """
    head = data[:64]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        found = (SubmissionType.IMAGE, "image/png")
    elif head.startswith(b"\xff\xd8\xff"):
        found = (SubmissionType.IMAGE, "image/jpeg")
    elif len(head) >= 12 and head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        found = (SubmissionType.IMAGE, "image/webp")
    elif head.startswith(b"%PDF-"):
        found = (SubmissionType.PDF, "application/pdf")
    elif len(head) >= 12 and head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        found = (SubmissionType.AUDIO, "audio/wav")
    elif head.startswith(b"OggS"):
        found = (SubmissionType.AUDIO, "audio/ogg")
    elif head.startswith(b"fLaC"):
        found = (SubmissionType.AUDIO, "audio/flac")
    elif head.startswith(b"\x1a\x45\xdf\xa3"):
        if b"webm" not in head:
            raise UnsupportedMediaType("only WebM is supported for Matroska/EBML media")
        if kind == SubmissionType.VIDEO:
            found = (SubmissionType.VIDEO, "video/webm")
        else:
            found = (SubmissionType.AUDIO, "audio/webm")
    elif len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand == b"qt  ":
            found = (SubmissionType.VIDEO, "video/quicktime")
        elif brand in _AUDIO_FTYP_BRANDS:
            found = (SubmissionType.AUDIO, "audio/mp4")
        elif brand in _MP4_FTYP_BRANDS:
            if kind == SubmissionType.AUDIO:
                found = (SubmissionType.AUDIO, "audio/mp4")
            else:
                found = (SubmissionType.VIDEO, "video/mp4")
        else:
            raise UnsupportedMediaType("unsupported MP4/QuickTime brand")
    elif _is_mp3(head):
        found = (SubmissionType.AUDIO, "audio/mpeg")
    else:
        raise UnsupportedMediaType("unsupported or unrecognised media content")
    detected_kind, media_type = found
    extensions = {**_IMAGE_EXT, **_AUDIO_EXT, **_VIDEO_EXT}.get(media_type, {".pdf"})
    return DetectedMedia(detected_kind, media_type, frozenset(extensions))


_PDF_PAGE = re.compile(rb"/Type\s*/Page(?![A-Za-z])")


def count_pdf_pages(data: bytes) -> int | None:
    """Best-effort page count from uncompressed page objects; None if unknown."""
    count = len(_PDF_PAGE.findall(data))
    return count or None


def _ffprobe_duration_ms(data: bytes, timeout_seconds: float = 15.0) -> int | None:
    """Measure media duration with ffprobe; None when it cannot be determined.

    Raises ``UnsupportedMediaType`` when ffprobe cannot parse the content at all.
    The bytes go to a private temporary file (0600) that is always deleted.
    """
    binary = shutil.which("ffprobe")
    if binary is None:
        return None
    descriptor, path = tempfile.mkstemp(prefix="infotrust-probe-", suffix=".bin")
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)

        def run(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(  # noqa: S603 - fixed argv, no shell
                [binary, "-v", "error", *args, path],
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
                stdin=subprocess.DEVNULL,
            )

        result = run("-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1")
        if result.returncode != 0:
            raise UnsupportedMediaType("media content could not be decoded")
        value = result.stdout.strip().splitlines()[:1]
        try:
            seconds = float(value[0]) if value else float("nan")
        except ValueError:
            seconds = float("nan")
        if seconds == seconds and seconds >= 0:  # not NaN
            return int(round(seconds * 1000))
        # Streamed recordings (e.g. browser WebM) often omit the container
        # duration; fall back to the last packet timestamp.
        packets = run("-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0")
        if packets.returncode != 0:
            return None
        latest = None
        for line in packets.stdout.splitlines():
            fields = [field for field in line.split(",") if field and field != "N/A"]
            try:
                numbers = [float(field) for field in fields]
            except ValueError:
                continue
            if numbers:
                end = sum(numbers[:2]) if len(numbers) >= 2 else numbers[0]
                latest = end if latest is None else max(latest, end)
        return int(round(latest * 1000)) if latest is not None else None
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return None
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# Injectable for tests; production uses ffprobe when it is on PATH.
duration_probe: Callable[[bytes], int | None] = _ffprobe_duration_ms


def validate_media(
    payload: SubmissionCreate,
    max_upload_bytes: int,
    limits: MediaLimits | None = None,
    probe: Callable[[bytes], int | None] | None = None,
) -> MediaPayload:
    """Decode, size-check, magic-byte check and (audio/video) duration-check media."""
    try:
        data = payload.media_bytes()
    except ValueError as exc:
        raise SubmissionValidationError(str(exc)) from exc
    if data is None or not data:
        raise SubmissionValidationError("media content is empty")
    kind = payload.submission_type
    byte_limit = max_upload_bytes if limits is None else min(max_upload_bytes, limits.max_bytes(kind))
    if len(data) > byte_limit:
        raise MediaTooLarge(f"{kind.value} exceeds the {byte_limit}-byte limit")

    detected = detect_media(data, kind)
    if detected.kind != kind:
        if kind == SubmissionType.IMAGE:
            raise UnsupportedMediaType("image submission does not contain a supported image")
        if kind == SubmissionType.PDF:
            raise UnsupportedMediaType("PDF submission does not contain a PDF")
        raise UnsupportedMediaType(f"{kind.value} submission does not contain supported {kind.value}")

    declared = canonical_media_type(payload.media_type)
    if declared:
        compatible = {detected.media_type}
        # ISO-BMFF audio may be declared as audio/mp4 or video/mp4 by browsers.
        if detected.media_type == "audio/mp4":
            compatible.add("video/mp4")
        if declared not in compatible:
            raise UnsupportedMediaType("declared media type does not match file content")
    filename = _safe_filename(payload.filename or "")
    if PurePath(filename).suffix.lower() not in detected.extensions:
        raise UnsupportedMediaType("filename extension does not match file content")

    duration_ms: int | None = None
    duration_verified = False
    page_count: int | None = None
    if kind == SubmissionType.PDF:
        page_count = count_pdf_pages(data)
        if limits is not None and page_count is not None and page_count > limits.pdf_pages:
            raise SubmissionValidationError(f"PDF exceeds the {limits.pdf_pages}-page limit")
    max_duration = limits.max_duration_ms(kind) if limits is not None else None
    if kind in TIMED_SUBMISSION_TYPES:
        measured = (probe or duration_probe)(data)
        if measured is not None:
            duration_ms, duration_verified = measured, True
        elif payload.duration_ms is not None:
            duration_ms = payload.duration_ms
        elif max_duration is not None:
            raise SubmissionValidationError(
                f"{kind.value} duration could not be measured; duration_ms is required"
            )
        if duration_ms is not None and duration_ms <= 0:
            raise SubmissionValidationError(f"{kind.value} duration must be positive")
        if max_duration is not None and duration_ms is not None and duration_ms > max_duration:
            raise SubmissionValidationError(
                f"{kind.value} exceeds the {max_duration // 1000}-second duration limit"
            )
    return MediaPayload(
        data=data,
        media_type=detected.media_type,
        safe_filename=filename,
        sha256=hashlib.sha256(data).hexdigest(),
        duration_ms=duration_ms,
        duration_verified=duration_verified,
        page_count=page_count,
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
    else:
        ensure_active(user)
        if user.role != principal.role.value:
            # Authentication remains authoritative. Keeping the local projection in
            # sync avoids stale role information being used by non-HTTP workers.
            user.role = principal.role.value
    return user


def _expected_values(
    user_id: uuid.UUID,
    payload: SubmissionCreate,
    max_upload_bytes: int,
    resolver: Callable[[str, int], Iterable[str]] | None,
    limits: MediaLimits | None = None,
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
        media = validate_media(payload, max_upload_bytes, limits)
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


def _discard_orphan_object(storage: ObjectStorage, object_key: str | None) -> None:
    """Best-effort cleanup when a private object was written but its row was not."""
    if not object_key:
        return
    try:
        storage.delete_object(object_key)
    except Exception:  # noqa: BLE001 - cleanup must never mask the original failure
        logger.warning("submission.orphan_object_cleanup_failed", extra={"object_key": object_key})


def create_submission(
    db: Session,
    principal: Principal,
    payload: SubmissionCreate,
    idempotency_key: str,
    storage: ObjectStorage,
    enqueue: Callable[[str], object],
    max_upload_bytes: int,
    resolver: Callable[[str, int], Iterable[str]] | None = None,
    limits: MediaLimits | None = None,
) -> CreateOutcome:
    """Validate, persist and enqueue a submission exactly once per user/key."""
    if not idempotency_key.strip() or len(idempotency_key) > 255:
        raise SubmissionValidationError("Idempotency-Key must be between 1 and 255 characters")
    key = idempotency_key.strip()
    user = _ensure_user(db, principal)
    original_url, text_input, object_key, media = _expected_values(
        user.id, payload, max_upload_bytes, resolver, limits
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

    object_stored = False
    if media is not None and object_key is not None:
        storage.put_object(object_key, media.data, media.media_type)
        object_stored = True

    submission = Submission(
        id=uuid.uuid4(),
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
    if media is not None:
        # Validation facts the extraction worker needs (no content, no filename).
        db.add(AuditEvent(
            actor_type="system",
            event_type=MEDIA_VALIDATED_EVENT,
            entity_type="submission",
            entity_id=submission.id,
            correlation_id=str(submission.id),
            event_payload_json={
                "media_kind": payload.submission_type.value,
                "media_type": media.media_type,
                "size_bytes": len(media.data),
                "sha256": media.sha256,
                "duration_ms": media.duration_ms,
                "duration_verified": media.duration_verified,
                "declared_duration_ms": payload.duration_ms,
                "page_count": media.page_count,
            },
        ))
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
            _discard_orphan_object(storage, object_key)
            raise IdempotencyConflict("Idempotency-Key was concurrently used for different content")
        # Same request: the winning row references the same deterministic key.
        return CreateOutcome(winner, replayed=True)
    except Exception:
        db.rollback()
        if object_stored:
            _discard_orphan_object(storage, object_key)
        raise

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
    user = db.scalar(select(User).where(User.external_subject == principal.subject))
    # A disabled account must stop reading private material immediately, even
    # while its JWT is still cryptographically valid (and for reviewers too).
    ensure_active(user)
    if principal.role in {Role.REVIEWER, Role.ADMIN}:
        return submission
    if user is None or user.id != submission.user_id:
        raise SubmissionNotFound(str(submission_id))
    return submission


def media_metadata(object_key: str | None) -> tuple[str | None, str | None]:
    """Infer safe display metadata from an internally generated object key."""
    if not object_key:
        return None, None
    filename = object_key.rsplit("/", 1)[-1]
    media_type, _ = mimetypes.guess_type(filename)
    return filename, media_type


# --- Private submission analysis (owner/reviewer view) ---------------------

PRELIMINARY_NOTICE = "Automated preliminary check — pending human review"
_REVIEW_LABELS = {
    "INSUFFICIENT_EVIDENCE": "insufficient_evidence",
    "CONTRADICTED": "contradiction",
    "REVIEW_REQUIRED": None,
    "UNVERIFIED": None,
}


def _latest_event(db: Session, event_type: str, entity_id: uuid.UUID) -> dict | None:
    event = db.scalar(
        select(AuditEvent)
        .where(AuditEvent.event_type == event_type, AuditEvent.entity_id == entity_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(1)
    )
    payload = event.event_payload_json if event is not None else None
    return payload if isinstance(payload, dict) else None


def submission_claims(db: Session, submission: Submission) -> list[Claim]:
    claims = list(db.scalars(
        select(Claim).where(Claim.submission_id == submission.id).order_by(Claim.created_at, Claim.id)
    ).all())
    if not claims:
        document_id = db.scalar(select(Document.id).where(Document.submission_id == submission.id).limit(1))
        if document_id is not None:
            claims = list(db.scalars(
                select(Claim).where(Claim.document_id == document_id).order_by(Claim.created_at, Claim.id)
            ).all())
    return claims


def _latest_assessment(db: Session, claim_id: uuid.UUID) -> Assessment | None:
    return db.scalar(
        select(Assessment).where(Assessment.claim_id == claim_id).order_by(Assessment.version.desc()).limit(1)
    )


def derive_stage(db: Session, submission: Submission, claims: list[Claim]) -> SubmissionStage:
    """Derive pipeline progress from persisted state (no extra schema)."""
    status = SubmissionStatus(submission.status)
    if status in {SubmissionStatus.FAILED, SubmissionStatus.REJECTED}:
        return SubmissionStage.FAILED
    if status == SubmissionStatus.COMPLETED:
        return SubmissionStage.COMPLETED
    if status in {SubmissionStatus.RECEIVED, SubmissionStatus.VALIDATING, SubmissionStatus.QUEUED}:
        return SubmissionStage.QUEUED
    if status == SubmissionStatus.PROCESSING:
        extracted = db.scalar(select(Document.id).where(Document.submission_id == submission.id).limit(1))
        return SubmissionStage.RETRIEVING_EVIDENCE if extracted is not None else SubmissionStage.EXTRACTING
    # awaiting_review: assessments run asynchronously per claim after retrieval.
    if any(_latest_assessment(db, claim.id) is None for claim in claims):
        return SubmissionStage.ASSESSING
    return SubmissionStage.AWAITING_REVIEW


def _citations(db: Session, claim_id: uuid.UUID, limit: int = 5) -> list[dict[str, object]]:
    """Only approved, public, current source documents may be cited."""
    rows = db.execute(
        select(EvidenceItem, Document)
        .join(Document, EvidenceItem.document_id == Document.id)
        .join(Source, Document.source_id == Source.id)
        .where(
            EvidenceItem.claim_id == claim_id,
            Document.is_public.is_(True),
            current_document(datetime.now(timezone.utc)),
            Document.canonical_url.is_not(None),
            Source.is_enabled.is_(True),
            Source.approved_at.is_not(None),
            EvidenceItem.content_hash == Document.content_hash,
            EvidenceItem.url == Document.canonical_url,
        )
        .order_by(EvidenceItem.relevance_score.desc(), EvidenceItem.created_at, EvidenceItem.id)
        .limit(limit)
    ).all()
    return [
        {
            "document_id": str(document.id),
            "title": document.title or item.publisher,
            "source_url": item.url,
            "publisher": item.publisher,
            "excerpt": item.relevant_excerpt[:600],
        }
        for item, document in rows
    ]


def _provider_fallback(assessment: Assessment) -> bool:
    summary = (assessment.summary or "").casefold()
    return assessment.model_name == "unavailable" or (
        summary.startswith("automated assessment") and ("unavailable" in summary or "failed" in summary)
    )


def _preliminary(db: Session, claim: Claim) -> dict[str, object]:
    reasons: list[str] = []
    if assessment_impact(claim.claim_text, claim.topic, claim.impact_level) in {"high", "critical"}:
        reasons.append("high_impact")
    assessment = _latest_assessment(db, claim.id)
    if assessment is None:
        return {
            "status": "pending", "label": None, "summary": None, "uncertainty": None,
            "requires_human_review": True, "review_reasons": reasons, "citations": [],
            "notice": PRELIMINARY_NOTICE,
        }
    fallback = _provider_fallback(assessment)
    reason = _REVIEW_LABELS.get(assessment.label, "")
    if reason:
        reasons.append(reason)
    if fallback:
        reasons.append("provider_unavailable")
    if assessment.label in {"REVIEW_REQUIRED", "UNVERIFIED"} and not fallback:
        reasons.append("review_required")
    if assessment.status == "awaiting_review" and not reasons:
        reasons.append("review_required")
    return {
        "status": "unavailable" if fallback else "available",
        "label": assessment.label.lower(),
        "summary": assessment.summary,
        "uncertainty": assessment.uncertainty,
        "requires_human_review": bool(reasons) or assessment.status == "awaiting_review",
        "review_reasons": list(dict.fromkeys(reasons)),
        "citations": [] if fallback else _citations(db, claim.id),
        "notice": PRELIMINARY_NOTICE,
    }


def _claim_provenance(db: Session, claim: Claim) -> dict[str, object] | None:
    media = _latest_event(db, "claim.media_provenance", claim.id)
    if media is not None:
        provenance = media.get("provenance")
        return provenance if isinstance(provenance, dict) else None
    triaged = _latest_event(db, "claim.triaged", claim.id)
    if triaged is not None and isinstance(triaged.get("start"), int) and isinstance(triaged.get("end"), int):
        return {"kind": "text_span", "start": triaged["start"], "end": triaged["end"]}
    return None


def _review_status(db: Session, claim: Claim) -> str:
    published = db.scalar(
        select(Report.id).where(Report.claim_id == claim.id, Report.publication_status == "published").limit(1)
    )
    if published is not None:
        return "published"
    return "under_review" if _latest_assessment(db, claim.id) is not None else "pending"


def build_submission_analysis(db: Session, submission: Submission, claims: list[Claim]) -> dict[str, object]:
    """Private, unpublished analysis for the submitter and reviewers only."""
    kind = submission.submission_type
    status = SubmissionStatus(submission.status)
    extraction_status: str | None = None
    note: str | None = None
    language: str | None = None
    media = _latest_event(db, "submission.media_extraction", submission.id) if kind in {
        "image", "pdf", "audio", "video"
    } else None
    if media is not None:
        extraction_status = str(media.get("status")) if media.get("status") else None
        note = media.get("note") if isinstance(media.get("note"), str) else None
        language = media.get("language") if isinstance(media.get("language"), str) else None
    elif status in {SubmissionStatus.AWAITING_REVIEW, SubmissionStatus.COMPLETED}:
        extraction_status = "ok" if claims else "no_claims"
    elif status in {SubmissionStatus.FAILED, SubmissionStatus.REJECTED}:
        extraction_status = "failed"
    if language is None:
        language = db.scalar(select(Document.language).where(Document.submission_id == submission.id).limit(1))
    validated = _latest_event(db, MEDIA_VALIDATED_EVENT, submission.id) or {}
    items = [
        {
            "claim_id": str(claim.id),
            "claim_text": claim.claim_text,
            "original_quote": claim.claim_text,
            "provenance": _claim_provenance(db, claim),
            "review_status": _review_status(db, claim),
            "preliminary": _preliminary(db, claim),
        }
        for claim in claims
    ]
    analysis: dict[str, object] = {
        "media_kind": kind,
        "language": language,
        "extraction_status": extraction_status,
        "extraction_note": note,
        "authenticity_notice": AUTHENTICITY_NOTICE,
        "preliminary_notice": PRELIMINARY_NOTICE,
        "claims": items,
    }
    if kind in {"image", "pdf", "audio", "video"}:
        # Separate pipeline: provenance/metadata facts only, never a fake/real score.
        analysis["authenticity"] = _latest_event(db, "submission.authenticity", submission.id)
    if kind in {"audio", "video"}:
        analysis["duration_ms"] = validated.get("duration_ms")
        analysis["duration_verified"] = bool(validated.get("duration_verified"))
    return analysis
