"""Reviewer inputs and public report representations."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import VerificationLabel


class ReviewDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    REQUEST_CHANGES = "request_changes"


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: ReviewDecision
    reason: str | None = Field(default=None, max_length=2000)
    final_label: VerificationLabel | None = Field(default=None)


class PublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change_reason: str | None = Field(default=None, max_length=2000)


class CorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: VerificationLabel
    summary: str = Field(min_length=1, max_length=4000)
    uncertainty: str | None = Field(default=None, max_length=2000)
    reason: str = Field(min_length=1, max_length=2000)


class FeedPage(BaseModel):
    items: list[dict]
    next_cursor: str | None
    updated_since: datetime | None


class VerifyReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest: dict[str, Any]
    version: int | None = Field(default=None, ge=1)
