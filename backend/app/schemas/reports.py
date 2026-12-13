"""Reviewer inputs and public report representations."""

import json
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import VerificationLabel


class ReviewDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    REQUEST_CHANGES = "request_changes"


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: ReviewDecision
    reason: str | None = Field(default=None, max_length=2000)
    final_label: VerificationLabel | None = None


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


VERIFY_MANIFEST_MAX_BYTES = 64 * 1024
VERIFY_MANIFEST_MAX_DEPTH = 8


class VerifyReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest: dict[str, Any]
    version: int | None = Field(default=None, ge=1)

    @field_validator("manifest")
    @classmethod
    def bound_manifest_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Reject absurd manifests before canonicalising them.

        The endpoint is public and unauthenticated; canonical JSON + SHA-256 over
        an unbounded attacker-controlled structure is a cheap CPU/memory amplifier.
        """
        try:
            encoded = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError) as exc:
            raise ValueError("manifest must be JSON-serialisable") from exc
        if len(encoded.encode("utf-8")) > VERIFY_MANIFEST_MAX_BYTES:
            raise ValueError(f"manifest exceeds {VERIFY_MANIFEST_MAX_BYTES} bytes")
        depth, stack = 0, [(value, 1)]
        while stack:
            node, level = stack.pop()
            depth = max(depth, level)
            if depth > VERIFY_MANIFEST_MAX_DEPTH:
                raise ValueError(f"manifest nesting exceeds {VERIFY_MANIFEST_MAX_DEPTH} levels")
            if isinstance(node, dict):
                stack.extend((item, level + 1) for item in node.values())
            elif isinstance(node, list):
                stack.extend((item, level + 1) for item in node)
        return value
