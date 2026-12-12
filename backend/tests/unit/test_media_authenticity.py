from __future__ import annotations

import io
import logging
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from app.services import media_authenticity as ma
from app.services.media_authenticity import NOTICE, inspect_media


def _signals(report: dict) -> list[str]:
    return [item["signal"] for item in report["metadata"]["findings"]]


def _jpeg(software: str | None = None, make: str | None = None) -> bytes:
    image = Image.new("RGB", (16, 16), (120, 30, 200))
    exif = Image.Exif()
    if software:
        exif[0x0131] = software
    if make:
        exif[0x010F] = make
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes() if len(exif) else b"")
    return buffer.getvalue()


def _png(text: dict[str, str] | None = None) -> bytes:
    info = PngInfo()
    for key, value in (text or {}).items():
        info.add_text(key, value)
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buffer, format="PNG", pnginfo=info)
    return buffer.getvalue()


def _assert_shape(report: dict) -> None:
    assert report["version"] == 1
    assert report["status"] in ma.STATUSES
    assert set(report["c2pa"]) == {"present", "valid", "issuer", "note"}
    assert report["detectors"] == []
    assert report["notice"] == NOTICE
    assert report["limitations"]
    # Never a score or verdict.
    flat = repr(report).lower()
    for forbidden in ("probability", "confidence", "score", "is_fake", "deepfake\":"):
        assert forbidden not in flat


def test_plain_jpeg_without_exif_reports_only_stripped_signal() -> None:
    report = inspect_media(_jpeg(), "image/jpeg", "image")
    _assert_shape(report)
    assert report["status"] == "signals_found"
    assert _signals(report) == ["exif_stripped"]
    assert report["c2pa"]["present"] is False and report["c2pa"]["valid"] is None
    assert "Normal for screenshots" in report["metadata"]["findings"][0]["detail"]


def test_png_without_metadata_is_inconclusive() -> None:
    report = inspect_media(_png(), "image/png", "image")
    _assert_shape(report)
    assert report["status"] == "inconclusive"
    assert _signals(report) == []


def test_exif_software_editor_is_reported_as_edited_with() -> None:
    report = inspect_media(_jpeg(software="Adobe Photoshop 25.0 (Windows)", make="Canon"), "image/jpeg", "image")
    _assert_shape(report)
    assert "edited_with:Adobe Photoshop" in _signals(report)
    assert "camera_tags_present" in _signals(report)
    assert "exif_stripped" not in _signals(report)


def test_exif_software_ai_generator_is_reported_as_tag_not_verdict() -> None:
    report = inspect_media(_jpeg(software="Midjourney v6"), "image/jpeg", "image")
    assert "ai_generator_tag:Midjourney" in _signals(report)
    assert report["status"] == "signals_found"
    assert report["detectors"] == []


def test_unknown_software_is_descriptive() -> None:
    report = inspect_media(_jpeg(software="G991BXXU5CVJ1"), "image/jpeg", "image")
    assert "software_tag:G991BXXU5CVJ1" in _signals(report)


def test_png_diffusion_parameters_chunk_without_leaking_prompt() -> None:
    secret_prompt = "a photo of candidate X stuffing ballots, steps: 30"
    report = inspect_media(_png({"parameters": secret_prompt}), "image/png", "image")
    assert "ai_generator_tag:Stable Diffusion WebUI" in _signals(report)
    assert "stuffing ballots" not in repr(report)


def test_png_software_chunk_ai_generator() -> None:
    report = inspect_media(_png({"Software": "NovelAI"}), "image/png", "image")
    assert "ai_generator_tag:NovelAI" in _signals(report)


def test_iptc_digital_source_type_in_xmp() -> None:
    xmp = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description '
        'Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/>'
        "</rdf:RDF></x:xmpmeta>"
    )
    report = inspect_media(_png({"XML:com.adobe.xmp": xmp}), "image/png", "image")
    assert "iptc_digital_source_type:trainedAlgorithmicMedia" in _signals(report)


def test_iptc_digital_capture_is_not_flagged() -> None:
    xmp = "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture"
    report = inspect_media(_png({"XML:com.adobe.xmp": xmp}), "image/png", "image")
    assert not any(s.startswith("iptc_digital_source_type") for s in _signals(report))


def test_c2pa_structure_detected_but_never_marked_valid() -> None:
    data = _jpeg() + b"\x00\x00\x00\x20jumb\x00\x00\x00\x10jumdc2pa"
    report = inspect_media(data, "image/jpeg", "image")
    assert report["c2pa"]["present"] is True
    assert report["c2pa"]["valid"] is None
    assert report["c2pa"]["issuer"] is None
    assert "NOT verified" in report["c2pa"]["note"]
    assert report["status"] == "signals_found"
    assert report["status"] not in {"provenance_verified", "provenance_invalid"}


def test_png_cabx_chunk_detected() -> None:
    data = _png()
    report = inspect_media(data[:-12] + b"\x00\x00\x00\x00caBX\x00\x00\x00\x00" + data[-12:], "image/png", "image")
    assert report["c2pa"]["present"] is True and report["c2pa"]["valid"] is None


def test_corrupt_image_is_inconclusive_with_limitation() -> None:
    report = inspect_media(b"not an image at all", "image/jpeg", "image")
    _assert_shape(report)
    assert report["status"] == "inconclusive"
    assert any("could not be parsed" in item for item in report["limitations"])


def test_empty_and_oversized_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    assert inspect_media(b"", "image/png", "image")["status"] == "inconclusive"
    monkeypatch.setattr(ma, "MAX_INSPECT_BYTES", 10)
    report = inspect_media(_png({"parameters": "x"}), "image/png", "image")
    assert report["status"] == "inconclusive"
    assert _signals(report) == []


def test_pdf_producer() -> None:
    pdf = b"%PDF-1.4\n1 0 obj << /Producer (Canva) /Creator (Microsoft Word) >> endobj\n%%EOF"
    report = inspect_media(pdf, "application/pdf", "document")
    assert "edited_with:Canva" in _signals(report)
    assert "software_tag:Microsoft Word" in _signals(report)


def test_unsupported_kind() -> None:
    report = inspect_media(b"abc", "application/octet-stream", "other")
    assert report["status"] == "inconclusive"


def test_content_and_metadata_values_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    data = _jpeg(software="Midjourney secret-marker")
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        inspect_media(data, "image/jpeg", "image")
    assert "secret-marker" not in caplog.text
    for record in caplog.records:
        assert "secret-marker" not in repr(record.__dict__)


def test_ffprobe_missing_reports_limitation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ma.shutil, "which", lambda name: None)
    report = inspect_media(b"\x00" * 64, "audio/mpeg", "audio")
    assert report["status"] == "inconclusive"
    assert any("ffprobe" in item for item in report["limitations"])


FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="ffmpeg/ffprobe not installed")


def _ffmpeg(tmp_path: Path, name: str, *args: str) -> bytes:
    out = tmp_path / name
    subprocess.run(  # noqa: S603 - fixed argv in tests
        [FFMPEG, "-v", "error", "-y", *args, str(out)],
        check=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    return out.read_bytes()


@needs_ffmpeg
def test_audio_with_editor_encoder_tag(tmp_path: Path) -> None:
    data = _ffmpeg(
        tmp_path, "a.mp3",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
        "-metadata", "encoded_by=Audacity 3.4", "-c:a", "libmp3lame",
    )
    report = inspect_media(data, "audio/mpeg", "audio")
    _assert_shape(report)
    signals = _signals(report)
    assert "edited_with:Audacity" in signals
    assert "container_reencoded" in signals  # ffmpeg writes its own Lavf encoder tag


@needs_ffmpeg
def test_audio_with_ai_tool_comment(tmp_path: Path) -> None:
    data = _ffmpeg(
        tmp_path, "a.mp3",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
        "-metadata", "comment=Generated with ElevenLabs", "-c:a", "libmp3lame",
    )
    report = inspect_media(data, "audio/mpeg", "audio")
    assert "ai_generator_tag:ElevenLabs" in _signals(report)


@needs_ffmpeg
def test_video_default_ffmpeg_encoder_is_reencoded_signal(tmp_path: Path) -> None:
    data = _ffmpeg(
        tmp_path, "v.mp4",
        "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=0.6",
        "-pix_fmt", "yuv420p", "-c:v", "mpeg4",
    )
    report = inspect_media(data, "video/mp4", "video")
    _assert_shape(report)
    assert "container_reencoded" in _signals(report)
    detail = next(i["detail"] for i in report["metadata"]["findings"] if i["signal"] == "container_reencoded")
    assert "not evidence of manipulation" in detail


@needs_ffmpeg
def test_ffprobe_timeout_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=kwargs.get("timeout", 0))

    monkeypatch.setattr(ma.subprocess, "run", boom)
    report = inspect_media(b"\x00" * 128, "video/mp4", "video")
    assert report["status"] == "inconclusive"
    assert any("timed out" in item for item in report["limitations"])
