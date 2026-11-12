"""API and domain schemas for private user submissions."""

from __future__ import annotations

import base64
import binascii
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SubmissionType(StrEnum):
    TEXT = "text"
    URL = "url"
    IMAGE = "image"
    PDF = "pdf"


class SubmissionStatus(StrEnum):
    RECEIVED = "received"
    VALIDATING = "validating"
    REJECTED = "rejected"
    QUEUED = "queued"
    PROCESSING = "processing"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"


ALLOWED_STATUS_TRANSITIONS: dict[SubmissionStatus, frozenset[SubmissionStatus]] = {
    SubmissionStatus.RECEIVED: frozenset({SubmissionStatus.VALIDATING, SubmissionStatus.REJECTED}),
    SubmissionStatus.VALIDATING: frozenset(
        {SubmissionStatus.QUEUED, SubmissionStatus.REJECTED, SubmissionStatus.FAILED}
    ),
    SubmissionStatus.QUEUED: frozenset({SubmissionStatus.PROCESSING, SubmissionStatus.FAILED}),
    SubmissionStatus.PROCESSING: frozenset(
        {SubmissionStatus.AWAITING_REVIEW, SubmissionStatus.COMPLETED, SubmissionStatus.FAILED}
    ),
    SubmissionStatus.AWAITING_REVIEW: frozenset({SubmissionStatus.COMPLETED, SubmissionStatus.FAILED}),
    SubmissionStatus.REJECTED: frozenset(),
    SubmissionStatus.COMPLETED: frozenset(),
    SubmissionStatus.FAILED: frozenset({SubmissionStatus.QUEUED}),
}


def can_transition(current: SubmissionStatus | str, target: SubmissionStatus | str) -> bool:
    """Return whether the explicit submission state transition is allowed."""
    return SubmissionStatus(target) in ALLOWED_STATUS_TRANSITIONS[SubmissionStatus(current)]


class SubmissionCreate(BaseModel):
    """A submission request.

    Media is represented as strict base64 in JSON for the MVP endpoint. This
    keeps request validation deterministic and allows the server to verify the
    actual bytes before placing them in private object storage. Direct-to-store
    multipart uploads can be added later without weakening this contract.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    submission_type: SubmissionType = Field(alias="type")
    text: str | None = Field(default=None, min_length=1, max_length=100_000)
    url: str | None = Field(default=None, min_length=1, max_length=2_048)
    language: str | None = Field(default=None, min_length=2, max_length=16)
    filename: str | None = Field(default=None, min_length=1, max_length=255)
    media_type: str | None = Field(default=None, max_length=100)
    # 20 MiB decoded plus base64 padding. The service applies the configured
    # decoded-byte limit as well; this bound prevents an oversized JSON string
    # from consuming memory before that check runs.
    content_base64: str | None = Field(default=None, max_length=27_962_032)

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        present = {
            "text": self.text is not None,
            "url": self.url is not None,
            "content": self.content_base64 is not None,
        }
        expected = {
            SubmissionType.TEXT: "text",
            SubmissionType.URL: "url",
            SubmissionType.IMAGE: "content",
            SubmissionType.PDF: "content",
        }[self.submission_type]
        if not present[expected] or sum(present.values()) != 1:
            raise ValueError(f"{self.submission_type.value} submissions require only {expected}")
        if self.submission_type in {SubmissionType.IMAGE, SubmissionType.PDF} and not self.filename:
            raise ValueError("media submissions require filename")
        if self.submission_type in {SubmissionType.TEXT, SubmissionType.URL} and (
            self.filename is not None or self.media_type is not None
        ):
            raise ValueError("text and URL submissions cannot include media metadata")
        return self

    def media_bytes(self) -> bytes | None:
        if self.content_base64 is None:
            return None
        try:
            return base64.b64decode(self.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("content_base64 is not valid base64") from exc


class SubmissionAccepted(BaseModel):
    id: str
    status: SubmissionStatus
    status_url: str
    replayed: bool = False


class SubmissionDetail(BaseModel):
    id: str
    type: SubmissionType
    status: SubmissionStatus
    original_url: str | None = None
    text: str | None = None
    filename: str | None = None
    media_type: str | None = None
    download_url: str | None = None
    created_at: str
    updated_at: str
    completed_at: str | None = None


class SubmissionResult(BaseModel):
    id: str
    status: SubmissionStatus
    result: dict[str, object] | None = None
