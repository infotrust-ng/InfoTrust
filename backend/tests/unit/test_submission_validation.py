import base64
import datetime as dt
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from app.db.models import Submission
from app.schemas.submissions import SubmissionCreate, SubmissionStatus, can_transition
from app.services.storage import StorageSettings, presign
from app.services.submission_gateway import (
    SubmissionValidationError,
    canonicalize_url,
    transition_submission,
    validate_media,
    validate_public_url,
)


def media_request(kind: str, filename: str, data: bytes, media_type: str) -> SubmissionCreate:
    return SubmissionCreate.model_validate(
        {
            "type": kind,
            "filename": filename,
            "media_type": media_type,
            "content_base64": base64.b64encode(data).decode(),
        }
    )


def test_submission_shape_requires_exactly_one_payload():
    with pytest.raises(ValidationError):
        SubmissionCreate.model_validate({"type": "text", "text": "claim", "url": "https://example.org"})
    with pytest.raises(ValidationError):
        SubmissionCreate.model_validate({"type": "image", "content_base64": "YWJj"})
    assert SubmissionCreate.model_validate({"type": "text", "text": "claim"}).text == "claim"


@pytest.mark.parametrize(
    ("kind", "filename", "data", "media_type"),
    [
        ("image", "evidence.png", b"\x89PNG\r\n\x1a\nbody", "image/png"),
        ("image", "evidence.jpg", b"\xff\xd8\xffbody", "image/jpeg"),
        ("image", "evidence.webp", b"RIFF\x08\x00\x00\x00WEBPbody", "image/webp"),
        ("pdf", "evidence.pdf", b"%PDF-1.7\nbody", "application/pdf"),
    ],
)
def test_magic_bytes_allow_only_supported_image_and_pdf(kind, filename, data, media_type):
    validated = validate_media(media_request(kind, filename, data, media_type), max_upload_bytes=1024)
    assert validated.media_type == media_type
    assert validated.data == data
    assert len(validated.sha256) == 64


def test_media_rejects_spoofing_invalid_base64_and_oversize():
    spoofed = media_request("image", "claim.png", b"%PDF-1.7\n", "image/png")
    with pytest.raises(SubmissionValidationError, match="supported image"):
        validate_media(spoofed, 1024)

    invalid = SubmissionCreate.model_validate(
        {"type": "pdf", "filename": "claim.pdf", "content_base64": "not base64"}
    )
    with pytest.raises(SubmissionValidationError, match="valid base64"):
        validate_media(invalid, 1024)

    pdf = media_request("pdf", "claim.pdf", b"%PDF-1.7\nbody", "application/pdf")
    with pytest.raises(SubmissionValidationError, match="limit"):
        validate_media(pdf, 4)


def test_url_canonicalisation_and_ssrf_checks_all_addresses():
    assert canonicalize_url("HTTPS://Example.ORG:443/a?utm_source=x&b=2&a=1#fragment") == (
        "https://example.org/a?a=1&b=2"
    )
    assert validate_public_url("https://example.org", lambda host, port: ["93.184.216.34"]) == (
        "https://example.org/"
    )
    with pytest.raises(SubmissionValidationError, match="not public"):
        validate_public_url(
            "https://example.org", lambda host, port: ["93.184.216.34", "127.0.0.1"]
        )
    with pytest.raises(SubmissionValidationError, match="credentials"):
        validate_public_url("https://user:password@example.org", lambda host, port: ["93.184.216.34"])
    with pytest.raises(SubmissionValidationError, match="port"):
        validate_public_url("https://example.org:8443", lambda host, port: ["93.184.216.34"])


def test_submission_state_machine_rejects_skips():
    assert can_transition("received", "validating")
    assert not can_transition("received", "completed")
    submission = Submission(status="received")
    transition_submission(submission, SubmissionStatus.VALIDATING)
    assert submission.status == "validating"
    with pytest.raises(SubmissionValidationError, match="invalid submission transition"):
        transition_submission(submission, SubmissionStatus.COMPLETED)


def test_private_storage_presign_is_s3_compatible_and_300_seconds():
    settings = StorageSettings(
        endpoint_url="http://localhost:9000",
        bucket="election-private",
        access_key="AKIDEXAMPLE",
        secret_key="wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
    )
    url = presign(
        settings,
        "submissions/user/claim.pdf",
        now=dt.datetime(2026, 11, 12, 18, 5, 30, tzinfo=dt.UTC),
    )
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    assert parsed.path == "/election-private/submissions/user/claim.pdf"
    assert query["X-Amz-Expires"] == ["300"]
    assert query["X-Amz-SignedHeaders"] == ["host"]
    assert query["X-Amz-Signature"] == [
        "3f7d6eb1982ae42006a89af7420720f4e7dd9d0054fdfa701298d19899ada597"
    ]
