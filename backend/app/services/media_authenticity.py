"""Media authenticity inspection, kept separate from factual verification.

This module answers a narrow, descriptive question: *what does the file itself
declare about its origin and processing?* It never decides whether media is
fake or genuine, never calls a language model, and never looks at whether the
claims in the media are true. A false claim does not make media fake and a
supported claim does not make it authentic.

What is implemented (deterministic, offline, no model weights):

* C2PA / Content Credentials: structural *detection* of an embedded manifest
  store (JUMBF ``c2pa`` label, PNG ``caBX`` chunk). No C2PA validation library
  is installed in this deployment, so signatures are **not** verified and
  ``valid`` is always ``None``. ``provenance_verified`` / ``provenance_invalid``
  are reserved for a future build with a validated C2PA SDK.
* Metadata facts: EXIF/PNG text/XMP for images (Pillow), container and stream
  tags for audio/video (ffprobe, fixed argv, no shell, timeout), and the info
  dictionary / XMP for PDFs (byte scan). Findings are signals such as
  ``ai_generator_tag:<name>`` or ``edited_with:<software>``, never scores.
* ``detectors`` is always empty: no synthetic-media / face-manipulation /
  voice-clone detector has been validated for this deployment.

Content, metadata values and file bytes are never logged.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from typing import Any

logger = logging.getLogger(__name__)

# Pillow logs raw EXIF/TIFF tag values at DEBUG while parsing. Submitted media
# metadata must never reach logs, so keep Pillow's logger at INFO or above.
_pil_logger = logging.getLogger("PIL")
if _pil_logger.level < logging.INFO:
    _pil_logger.setLevel(logging.INFO)

REPORT_VERSION = 1
MAX_INSPECT_BYTES = 64 * 1024 * 1024
FFPROBE_TIMEOUT_SECONDS = 10.0
MAX_VALUE_CHARS = 80
MAX_FINDINGS = 25
MAX_IMAGE_PIXELS = 80_000_000

NOTICE = (
    "Absence of provenance or metadata does not mean the media is fake; "
    "presence does not prove it is authentic."
)

STATUSES = ("inconclusive", "provenance_verified", "provenance_invalid", "signals_found")

BASE_LIMITATIONS = (
    "No validated synthetic-media, face-manipulation or voice-clone detector is deployed; "
    "this report does not estimate whether the media is AI-generated or manipulated.",
    "C2PA signatures are not cryptographically verified in this build (no C2PA SDK installed); "
    "a detected manifest is reported as present but unverified.",
    "Metadata is easily removed or forged. Most social-media and messaging platforms strip "
    "or rewrite metadata on upload, so missing metadata is normal and not evidence of editing.",
    "Factual verification of claims in the media is a separate process and does not affect this report.",
)

# Lower-case substrings -> canonical name. Matched against generator/software
# style tags only, never against free text such as captions or prompts.
AI_GENERATORS: tuple[tuple[str, str], ...] = (
    ("dall-e", "DALL-E"),
    ("dall·e", "DALL-E"),
    ("dalle", "DALL-E"),
    ("midjourney", "Midjourney"),
    ("stable diffusion", "Stable Diffusion"),
    ("stablediffusion", "Stable Diffusion"),
    ("stable-diffusion", "Stable Diffusion"),
    ("sdxl", "Stable Diffusion"),
    ("comfyui", "ComfyUI"),
    ("automatic1111", "Stable Diffusion WebUI"),
    ("novelai", "NovelAI"),
    ("adobe firefly", "Adobe Firefly"),
    ("firefly", "Adobe Firefly"),
    ("imagen", "Google Imagen"),
    ("gemini", "Google Gemini"),
    ("nano banana", "Google Gemini"),
    ("veo", "Google Veo"),
    ("chatgpt", "OpenAI ChatGPT"),
    ("openai", "OpenAI"),
    ("gpt-4o", "OpenAI"),
    ("sora", "OpenAI Sora"),
    ("runway", "Runway"),
    ("leonardo.ai", "Leonardo.Ai"),
    ("ideogram", "Ideogram"),
    ("flux", "FLUX"),
    ("black forest labs", "FLUX"),
    ("grok", "xAI Grok"),
    ("kling", "Kling"),
    ("hailuo", "Hailuo"),
    ("pika", "Pika"),
    ("luma ai", "Luma Dream Machine"),
    ("dream machine", "Luma Dream Machine"),
    ("elevenlabs", "ElevenLabs"),
    ("synthesia", "Synthesia"),
    ("heygen", "HeyGen"),
    ("bing image creator", "Microsoft Designer"),
    ("microsoft designer", "Microsoft Designer"),
    ("meta ai", "Meta AI"),
)

EDITORS: tuple[tuple[str, str], ...] = (
    ("photoshop", "Adobe Photoshop"),
    ("lightroom", "Adobe Lightroom"),
    ("adobe express", "Adobe Express"),
    ("premiere", "Adobe Premiere"),
    ("after effects", "Adobe After Effects"),
    ("audition", "Adobe Audition"),
    ("illustrator", "Adobe Illustrator"),
    ("gimp", "GIMP"),
    ("snapseed", "Snapseed"),
    ("canva", "Canva"),
    ("picsart", "PicsArt"),
    ("pixelmator", "Pixelmator"),
    ("affinity", "Affinity"),
    ("capcut", "CapCut"),
    ("final cut", "Final Cut Pro"),
    ("davinci", "DaVinci Resolve"),
    ("facetune", "Facetune"),
    ("remini", "Remini"),
    ("faceapp", "FaceApp"),
    ("inshot", "InShot"),
    ("kinemaster", "KineMaster"),
    ("lumafusion", "LumaFusion"),
    ("aurora hdr", "Aurora HDR"),
    ("imovie", "iMovie"),
    ("audacity", "Audacity"),
    ("paint.net", "Paint.NET"),
    ("photopea", "Photopea"),
    ("krita", "Krita"),
    ("imagemagick", "ImageMagick"),
)

# IPTC Digital Source Type terms that declare generative-AI involvement.
IPTC_AI_SOURCE_TYPES = {
    "trainedalgorithmicmedia": "trainedAlgorithmicMedia",
    "compositewithtrainedalgorithmicmedia": "compositeWithTrainedAlgorithmicMedia",
    "algorithmicmedia": "algorithmicMedia",
    "compositesynthetic": "compositeSynthetic",
}

# PNG text chunk keys written by common diffusion front-ends.
PNG_GENERATOR_KEYS = {
    "parameters": "Stable Diffusion WebUI",
    "prompt": "ComfyUI",
    "workflow": "ComfyUI",
    "sd-metadata": "InvokeAI",
    "invokeai_metadata": "InvokeAI",
    "dream": "InvokeAI",
}

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_IPTC_DST = re.compile(rb"digitalsourcetype/([A-Za-z]+)", re.IGNORECASE)
_XMP_TOOL = re.compile(rb"(?:xmp:CreatorTool|pdf:Producer)\s*(?:=\s*\"([^\"]{1,200})\"|>([^<]{1,200})<)")
_PDF_INFO = re.compile(rb"/(Producer|Creator)\s*\(([^)]{1,200})\)")
_ENCODER_REENCODE = ("lavf", "lavc", "libx264", "libx265", "x264", "x265", "ffmpeg", "handbrake")


def _clean(value: Any) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    text = _CONTROL.sub(" ", str(value)).strip()
    return text[:MAX_VALUE_CHARS]


def _match(value: str, table: tuple[tuple[str, str], ...]) -> str | None:
    lowered = value.lower()
    for needle, name in table:
        if re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", lowered):
            return name
    return None


class _Findings:
    def __init__(self) -> None:
        self.items: list[dict[str, str]] = []
        self._seen: set[str] = set()

    def add(self, signal: str, detail: str) -> None:
        if signal in self._seen or len(self.items) >= MAX_FINDINGS:
            return
        self._seen.add(signal)
        self.items.append({"signal": signal, "detail": detail})

    def software(self, value: Any, where: str) -> None:
        text = _clean(value)
        if not text:
            return
        ai = _match(text, AI_GENERATORS)
        if ai:
            self.add(f"ai_generator_tag:{ai}", f"{where} names an AI generator: {text!r}")
            return
        editor = _match(text, EDITORS)
        if editor:
            self.add(f"edited_with:{editor}", f"{where} names editing software: {text!r}")
            return
        self.add(f"software_tag:{text}", f"{where} records the producing software: {text!r}")


def _detect_c2pa(data: bytes, kind: str) -> dict[str, Any]:
    """Structural presence check only; signatures are never verified here."""
    present = False
    where = None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and b"caBX" in data:
        present, where = True, "PNG caBX chunk"
    elif b"jumb" in data and b"c2pa" in data:
        present, where = True, "JUMBF box labelled 'c2pa'"
    if not present:
        note = "No embedded C2PA manifest found. Most media has none; this says nothing about authenticity."
    else:
        note = (
            f"C2PA manifest structure detected ({where}) but NOT verified: no C2PA validation library "
            "is installed, so the signer, signature and edit history cannot be trusted from this report."
        )
    return {"present": present, "valid": None, "issuer": None, "note": note}


def _scan_iptc(data: bytes, findings: _Findings) -> None:
    for match in _IPTC_DST.finditer(data):
        term = match.group(1).decode("ascii", errors="ignore").lower()
        if term in IPTC_AI_SOURCE_TYPES:
            name = IPTC_AI_SOURCE_TYPES[term]
            findings.add(
                f"iptc_digital_source_type:{name}",
                f"XMP declares IPTC digitalSourceType '{name}' (generative/algorithmic media).",
            )


def _scan_xmp_tools(data: bytes, findings: _Findings) -> None:
    for match in _XMP_TOOL.finditer(data):
        value = match.group(1) or match.group(2)
        if value:
            findings.software(value, "XMP CreatorTool/Producer")


def _inspect_image(data: bytes, findings: _Findings, limitations: list[str]) -> None:
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow is a dependency
        limitations.append("Image metadata could not be read (Pillow unavailable).")
        return
    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as image:
            fmt = (image.format or "").upper()
            info = dict(image.info)
            exif = image.getexif()
    except Exception:  # noqa: BLE001 - corrupt/unsupported images are reported, not raised
        limitations.append("Image could not be parsed for metadata.")
        return
    finally:
        Image.MAX_IMAGE_PIXELS = previous

    # EXIF tags: 0x0131 Software, 0x010F Make, 0x0110 Model, 0x013B Artist.
    if exif.get(0x0131):
        findings.software(exif.get(0x0131), "EXIF Software tag")
    for tag in (0x013B,):
        value = exif.get(tag)
        if value and _match(_clean(value), AI_GENERATORS):
            findings.software(value, "EXIF Artist tag")
    make, model = exif.get(0x010F), exif.get(0x0110)
    if make or model:
        findings.add(
            "camera_tags_present",
            f"EXIF names a capture device: {_clean(f'{make or ''} {model or ''}')!r} (unverified, forgeable).",
        )
    if fmt in {"JPEG", "MPO", "TIFF", "WEBP", "HEIF", "HEIC"} and len(exif) == 0:
        findings.add(
            "exif_stripped",
            "No EXIF metadata. Normal for screenshots and media shared via social or messaging apps.",
        )

    for key, value in info.items():
        if not isinstance(key, str):
            continue
        lowered = key.lower()
        if lowered in PNG_GENERATOR_KEYS and isinstance(value, (str, bytes)):
            findings.add(
                f"ai_generator_tag:{PNG_GENERATOR_KEYS[lowered]}",
                f"Image text chunk '{_clean(key)}' matches the format written by "
                f"{PNG_GENERATOR_KEYS[lowered]} (contents not reproduced).",
            )
        elif lowered in {"software", "creator", "source", "generator"} and isinstance(value, (str, bytes)):
            findings.software(value, f"Image text chunk '{_clean(key)}'")
        elif lowered == "comment" and isinstance(value, (str, bytes)):
            if _match(_clean(value), AI_GENERATORS):
                findings.software(value, "Image comment")
    _scan_iptc(data, findings)
    _scan_xmp_tools(data, findings)


def _ffprobe(data: bytes) -> dict[str, Any] | None:
    binary = shutil.which("ffprobe")
    if binary is None:
        return None
    descriptor, path = tempfile.mkstemp(prefix="infotrust-auth-", suffix=".bin")
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [binary, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
            capture_output=True,
            timeout=FFPROBE_TIMEOUT_SECONDS,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        if result.returncode != 0 or len(result.stdout) > 2_000_000:
            return None
        parsed = json.loads(result.stdout.decode("utf-8", errors="replace"))
        return parsed if isinstance(parsed, dict) else None
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _inspect_av(data: bytes, findings: _Findings, limitations: list[str]) -> None:
    probe = _ffprobe(data)
    if probe is None:
        limitations.append("Container metadata could not be read (ffprobe unavailable, timed out or failed).")
        _scan_iptc(data, findings)
        return
    fmt = probe.get("format") if isinstance(probe.get("format"), dict) else {}
    tag_sets: list[tuple[str, dict[str, Any]]] = [("container", fmt.get("tags") or {})]
    for index, stream in enumerate(probe.get("streams") or []):
        if isinstance(stream, dict):
            tag_sets.append((f"stream {index}", stream.get("tags") or {}))
    for where, tags in tag_sets:
        if not isinstance(tags, dict):
            continue
        for key, value in tags.items():
            lowered = str(key).lower()
            if lowered in {"encoder", "encoded_by", "software", "tool", "comment", "creation_tool"}:
                text = _clean(value)
                if not text:
                    continue
                if _match(text, AI_GENERATORS) or _match(text, EDITORS):
                    findings.software(text, f"{where} '{_clean(key)}' tag")
                elif lowered in {"encoder", "encoded_by"} and any(e in text.lower() for e in _ENCODER_REENCODE):
                    findings.add(
                        "container_reencoded",
                        f"{where} '{_clean(key)}' tag names a general-purpose encoder: {text!r}. "
                        "Re-encoding is routine (platform uploads, conversions) and is not evidence of manipulation.",
                    )
                elif lowered in {"encoder", "encoded_by", "software", "creation_tool"}:
                    findings.software(text, f"{where} '{_clean(key)}' tag")
            elif lowered in {"com.apple.quicktime.make", "com.apple.quicktime.model", "make", "model"}:
                findings.add("camera_tags_present", f"{where} names a capture device (unverified, forgeable).")
    _scan_iptc(data, findings)


def _inspect_pdf(data: bytes, findings: _Findings, limitations: list[str]) -> None:
    for match in _PDF_INFO.finditer(data):
        findings.software(match.group(2), f"PDF /{match.group(1).decode()} entry")
    _scan_xmp_tools(data, findings)
    _scan_iptc(data, findings)
    limitations.append(
        "PDF metadata is read only from uncompressed info dictionaries and XMP; compressed object streams are not parsed."
    )


def inspect_media(data: bytes, mime_type: str, kind: str) -> dict[str, Any]:
    """Return a descriptive, non-scoring authenticity report for one media file."""
    limitations = list(BASE_LIMITATIONS)
    findings = _Findings()
    kind = (kind or "").lower()
    mime = (mime_type or "").lower()
    if not isinstance(data, (bytes, bytearray)) or not data:
        limitations.append("No media bytes were provided.")
        return _report("inconclusive", _detect_c2pa(b"", kind), findings, limitations, kind, mime)
    data = bytes(data)
    if len(data) > MAX_INSPECT_BYTES:
        limitations.append(f"File exceeds the {MAX_INSPECT_BYTES // (1024 * 1024)} MB inspection limit; not inspected.")
        c2pa = {"present": False, "valid": None, "issuer": None, "note": "Not inspected (file too large)."}
        return _report("inconclusive", c2pa, findings, limitations, kind, mime)

    c2pa = _detect_c2pa(data, kind)
    if kind == "image" or mime.startswith("image/"):
        _inspect_image(data, findings, limitations)
    elif kind in {"audio", "video"} or mime.startswith(("audio/", "video/")):
        _inspect_av(data, findings, limitations)
    elif kind in {"document", "pdf"} or mime == "application/pdf":
        _inspect_pdf(data, findings, limitations)
    else:
        limitations.append("Unsupported media kind for metadata inspection.")

    status = "signals_found" if (findings.items or c2pa["present"]) else "inconclusive"
    logger.info(
        "media_authenticity.inspected",
        extra={"kind": kind, "status": status, "findings": len(findings.items), "c2pa_present": c2pa["present"]},
    )
    return _report(status, c2pa, findings, limitations, kind, mime)


# Human investigation steps (Track 1D: guide the user, do not issue a verdict).
# Fixed text, chosen only by media kind and by which facts were found.
_COMMON_STEPS = (
    "Find the earliest copy: ask who first shared it, and when, and look for the original post or broadcast.",
    "Check whether the same election event (date, state, election type) is reported by the electoral commission "
    "or by established news outlets.",
    "Treat the claim and the media separately: authentic media can carry a false claim, and synthetic media can "
    "carry an accurate one.",
)
_KIND_STEPS = {
    "image": (
        "Run a reverse image search (for example Google Lens, Bing Visual Search or TinEye) to see whether the "
        "picture appeared earlier or in another context.",
        "Look for visual clues that date or place the scene: signs, weather, clothing, logos, vehicle plates.",
        "Zoom in on hands, text, edges and reflections; inconsistencies are a reason to investigate further, "
        "not proof of manipulation.",
    ),
    "video": (
        "Take screenshots of key frames and reverse-search them to find earlier uploads.",
        "Check whether lip movement, audio and background sound match, and whether the clip appears cut.",
        "Look for the full, unedited recording from the original source.",
    ),
    "audio": (
        "Ask for the full recording and its original source; short clips are easily taken out of context.",
        "Compare the voice with verified recordings of the same speaker from official channels.",
        "Contact the named speaker's official office or channel to confirm whether the statement was made.",
    ),
    "document": (
        "Compare letterhead, signatures, reference numbers and dates with the issuer's published documents.",
        "Confirm the document on the issuer's official website or with its press office.",
    ),
}


def investigation_steps(kind: str, mime_type: str, *, c2pa_present: bool, signal_count: int) -> list[str]:
    kind = (kind or "").lower()
    mime = (mime_type or "").lower()
    if kind == "image" or mime.startswith("image/"):
        group = "image"
    elif kind == "video" or mime.startswith("video/"):
        group = "video"
    elif kind == "audio" or mime.startswith("audio/"):
        group = "audio"
    elif kind in {"document", "pdf"} or mime == "application/pdf":
        group = "document"
    else:
        group = None
    steps = list(_KIND_STEPS.get(group, ())) + list(_COMMON_STEPS)
    if c2pa_present:
        steps.insert(0, "A Content Credentials (C2PA) manifest is present but unverified here; check it with a "
                        "C2PA verifier such as contentcredentials.org/verify.")
    if signal_count:
        steps.insert(0, "Read the metadata signals below as leads to follow up, not as conclusions.")
    return steps


def _report(status: str, c2pa: dict[str, Any], findings: _Findings, limitations: list[str],
            kind: str = "", mime_type: str = "") -> dict[str, Any]:
    return {
        "version": REPORT_VERSION,
        "status": status,
        "c2pa": c2pa,
        "metadata": {"findings": findings.items},
        "detectors": [],
        "limitations": limitations,
        "notice": NOTICE,
        "investigation_steps": investigation_steps(
            kind, mime_type, c2pa_present=bool(c2pa.get("present")), signal_count=len(findings.items)),
    }
