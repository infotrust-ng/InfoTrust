"""Magic-byte, size, duration and storage checks for multimodal submissions."""

import base64
import io
import os
import shutil
import stat
import wave

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.submissions import SubmissionCreate
from app.services import submission_gateway
from app.services.storage import LocalObjectStorage, ObjectNotFound, StorageError, build_storage_from_settings
from app.services.submission_gateway import (
    MediaLimits,
    MediaTooLarge,
    SubmissionValidationError,
    UnsupportedMediaType,
    count_pdf_pages,
    validate_media,
)

PAD = b"\x00" * 64
SAMPLES = {
    "audio/webm": ("audio", "voice.webm", b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm" + PAD),
    "audio/ogg": ("audio", "voice.ogg", b"OggS\x00\x02" + PAD),
    "audio/mpeg": ("audio", "voice.mp3", b"ID3\x04\x00\x00" + PAD),
    "audio/wav": ("audio", "voice.wav", b"RIFF\x24\x00\x00\x00WAVEfmt " + PAD),
    "audio/mp4": ("audio", "voice.m4a", b"\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00" + PAD),
    "audio/flac": ("audio", "voice.flac", b"fLaC\x00\x00\x00\x22" + PAD),
    "video/mp4": ("video", "clip.mp4", b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00" + PAD),
    "video/quicktime": ("video", "clip.mov", b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00" + PAD),
    "video/webm": ("video", "clip.webm", b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm" + PAD),
    "image/png": ("image", "shot.png", b"\x89PNG\r\n\x1a\n" + PAD),
    "application/pdf": ("pdf", "doc.pdf", b"%PDF-1.7\n1 0 obj << /Type /Page >>\n" + PAD),
}
LIMITS = MediaLimits(
    image_bytes=1024, pdf_bytes=1024, pdf_pages=2, audio_bytes=1024,
    audio_duration_ms=60_000, video_bytes=2048, video_duration_ms=30_000,
)


def request(kind, filename, data, media_type=None, duration_ms=None):
    body = {"type": kind, "filename": filename, "content_base64": base64.b64encode(data).decode()}
    if media_type is not None:
        body["media_type"] = media_type
    if duration_ms is not None:
        body["duration_ms"] = duration_ms
    return SubmissionCreate.model_validate(body)


def no_probe(_data):
    return None


@pytest.mark.parametrize("media_type", sorted(SAMPLES))
def test_each_supported_format_is_accepted_by_magic_bytes(media_type):
    kind, filename, data = SAMPLES[media_type]
    duration = 5_000 if kind in {"audio", "video"} else None
    result = validate_media(request(kind, filename, data, media_type, duration), 4096, LIMITS, probe=no_probe)
    assert result.media_type == media_type
    assert result.duration_ms == duration
    assert result.duration_verified is False


def test_browser_codec_parameters_and_aliases_are_accepted():
    kind, filename, data = SAMPLES["audio/webm"]
    assert validate_media(request(kind, filename, data, "audio/webm;codecs=opus", 1000), 4096, LIMITS, probe=no_probe)
    kind, filename, data = SAMPLES["audio/mpeg"]
    assert validate_media(request(kind, filename, data, "audio/mp3", 1000), 4096, LIMITS, probe=no_probe)


def test_mp3_frame_sync_without_id3_is_detected():
    data = b"\xff\xfb\x90\x00" + PAD
    assert validate_media(request("audio", "a.mp3", data, "audio/mpeg", 1000), 4096, LIMITS, probe=no_probe).media_type == "audio/mpeg"


@pytest.mark.parametrize(
    ("kind", "filename", "data", "declared"),
    [
        ("audio", "voice.mp3", SAMPLES["image/png"][2], "audio/mpeg"),  # PNG declared as audio
        ("video", "clip.mp4", SAMPLES["audio/ogg"][2], "video/mp4"),  # audio-only container as video
        ("audio", "voice.ogg", SAMPLES["audio/ogg"][2], "audio/mpeg"),  # declared type mismatch
        ("audio", "voice.mp3", SAMPLES["audio/ogg"][2], None),  # extension mismatch
        ("image", "shot.png", SAMPLES["application/pdf"][2], "image/png"),
        ("audio", "voice.mkv", b"\x1a\x45\xdf\xa3\x9f\x42\x82\x88matroska" + PAD, None),  # non-WebM EBML
        ("audio", "noise.bin", b"MZ\x90\x00" + PAD, None),
    ],
)
def test_mismatched_or_unknown_formats_are_unsupported(kind, filename, data, declared):
    with pytest.raises(UnsupportedMediaType):
        validate_media(
            request(kind, filename, data, declared, 1000 if kind in {"audio", "video"} else None),
            4096, LIMITS, probe=no_probe,
        )


@pytest.mark.parametrize("media_type", ["audio/ogg", "video/mp4", "image/png", "application/pdf"])
def test_oversize_media_uses_per_type_limit(media_type):
    kind, filename, data = SAMPLES[media_type]
    big = data + b"\x00" * 3000
    with pytest.raises(MediaTooLarge, match="byte limit"):
        validate_media(request(kind, filename, big, media_type, 1000 if kind in {"audio", "video"} else None), 1 << 20, LIMITS, probe=no_probe)


def test_duration_limits_declared_and_measured():
    kind, filename, data = SAMPLES["audio/ogg"]
    with pytest.raises(SubmissionValidationError, match="60-second duration limit"):
        validate_media(request(kind, filename, data, None, 60_001), 4096, LIMITS, probe=no_probe)
    with pytest.raises(SubmissionValidationError, match="duration_ms is required"):
        validate_media(request(kind, filename, data), 4096, LIMITS, probe=no_probe)
    # A server measurement overrides an understated browser declaration.
    with pytest.raises(SubmissionValidationError, match="duration limit"):
        validate_media(request(kind, filename, data, None, 1_000), 4096, LIMITS, probe=lambda _d: 90_000)
    measured = validate_media(request(kind, filename, data, None, 99_999), 4096, LIMITS, probe=lambda _d: 4_000)
    assert (measured.duration_ms, measured.duration_verified) == (4_000, True)
    kind, filename, data = SAMPLES["video/mp4"]
    with pytest.raises(SubmissionValidationError, match="30-second"):
        validate_media(request(kind, filename, data, None, 30_001), 4096, LIMITS, probe=no_probe)


def test_duration_is_only_accepted_for_timed_media():
    with pytest.raises(ValidationError):
        SubmissionCreate.model_validate({"type": "text", "text": "claim", "duration_ms": 10})
    with pytest.raises(ValidationError):
        request("image", "shot.png", SAMPLES["image/png"][2], None, 10)


def test_pdf_page_cap():
    pages = b"%PDF-1.7\n" + b"<< /Type /Page >>\n" * 3 + b"<< /Type /Pages >>"
    assert count_pdf_pages(pages) == 3
    with pytest.raises(SubmissionValidationError, match="2-page limit"):
        validate_media(request("pdf", "d.pdf", pages, "application/pdf"), 4096, LIMITS)
    assert count_pdf_pages(b"%PDF-1.7\nstream-compressed") is None


def _wav(seconds: float) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * int(8000 * seconds))
    return buffer.getvalue()


@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed")
def test_ffprobe_measures_real_audio_and_rejects_undecodable(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    limits = MediaLimits(audio_bytes=1 << 20, audio_duration_ms=2_000)
    ok = validate_media(request("audio", "a.wav", _wav(1.5), "audio/wav", 100), 1 << 20, limits)
    assert ok.duration_verified is True and 1_400 <= ok.duration_ms <= 1_600
    with pytest.raises(SubmissionValidationError, match="duration limit"):
        validate_media(request("audio", "a.wav", _wav(3.0), "audio/wav", 100), 1 << 20, limits)
    with pytest.raises(UnsupportedMediaType, match="decoded"):
        validate_media(request("audio", "a.wav", SAMPLES["audio/wav"][2], "audio/wav", 100), 1 << 20, limits)
    assert list(tmp_path.iterdir()) == []  # temp probe files are always deleted


def test_without_ffprobe_declared_duration_is_unverified(monkeypatch):
    monkeypatch.setattr(submission_gateway.shutil, "which", lambda _name: None)
    kind, filename, data = SAMPLES["audio/ogg"]
    result = validate_media(request(kind, filename, data, None, 2_000), 4096, LIMITS)
    assert (result.duration_ms, result.duration_verified) == (2_000, False)


# --- local private storage -----------------------------------------------------


def test_local_storage_is_private_and_round_trips(tmp_path):
    root = tmp_path / "private"
    storage = LocalObjectStorage(root)
    key = "submissions/u1/abc123/voice.webm"
    storage.put_object(key, b"secret-audio", "audio/webm")
    assert stat.S_IMODE(os.stat(root).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(root / "submissions" / "u1").st_mode) == 0o700
    assert stat.S_IMODE(os.stat(root / key).st_mode) == 0o600
    assert storage.get_object(key) == b"secret-audio"
    assert storage.head_object(key)["size_bytes"] == 12
    assert storage.presigned_url(key) is None
    storage.delete_object(key)
    with pytest.raises(ObjectNotFound):
        storage.get_object(key)
    assert [p.name for p in (root / "submissions/u1/abc123").iterdir()] == []  # no temp leftovers


@pytest.mark.parametrize(
    "key",
    ["../escape", "a/../../escape", "/etc/passwd", "a//b", "a/./b", "a\\b", "a/\x00b", ".hidden/x", "", "a/b c"],
)
def test_local_storage_rejects_traversal_keys(tmp_path, key):
    storage = LocalObjectStorage(tmp_path / "root")
    with pytest.raises(StorageError):
        storage.put_object(key, b"x", "text/plain")
    assert not (tmp_path / "escape").exists()


def test_local_storage_does_not_follow_symlinks(tmp_path):
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    outside.mkdir()
    storage = LocalObjectStorage(root)
    (root / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(StorageError):
        storage.put_object("link/file.bin", b"x", "application/octet-stream")
    assert list(outside.iterdir()) == []


def test_storage_factory_selects_backend(tmp_path):
    local = build_storage_from_settings(Settings(storage_backend="local", local_storage_dir=str(tmp_path / "s")))
    assert isinstance(local, LocalObjectStorage)
    with pytest.raises(StorageError, match="LOCAL_STORAGE_DIR"):
        build_storage_from_settings(Settings(storage_backend="local", local_storage_dir=""))
    with pytest.raises(StorageError, match="credentials"):
        build_storage_from_settings(Settings(storage_backend="s3", s3_access_key="", s3_secret_key=""))
