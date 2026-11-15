"""Provider-neutral, strictly validated assessment contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import VerificationLabel


class EvidenceDirection(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    CONTEXT = "context"


class ProviderStatus(StrEnum):
    SUCCESS = "success"
    MOCK = "mock"
    FALLBACK = "fallback"


class EvidenceContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    excerpt: str = Field(min_length=1, max_length=8_000)
    publisher: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2_048)
    direction: EvidenceDirection = EvidenceDirection.CONTEXT
    relevance_score: float | None = Field(default=None, ge=0, le=1)
    source_type: str | None = Field(default=None, max_length=32)
    published_at: datetime | None = None
    retrieved_at: datetime | None = None
    content_hash: str | None = Field(default=None, min_length=64, max_length=64)


class ClaimAssessmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: uuid.UUID
    claim_text: str = Field(min_length=1, max_length=20_000)
    language: str | None = Field(default=None, min_length=2, max_length=16)
    context_documents: list[EvidenceContext] = Field(default_factory=list, max_length=50)
    task: Literal["extract", "summarise", "triage", "assess"] = "assess"
    impact_level: Literal["low", "medium", "high", "critical"] = "medium"


class ClaimAssessmentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: VerificationLabel
    summary: str = Field(min_length=1, max_length=4_000)
    uncertainty: str | None = Field(default=None, max_length=2_000)
    evidence_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    requires_human_review: bool
    confidence: float | None = Field(default=None, ge=0, le=1)
    provider: str = Field(min_length=1, max_length=64)
    model_name: str = Field(min_length=1, max_length=128)
    model_version: str | None = Field(default=None, max_length=128)
    prompt_version: str = Field(min_length=1, max_length=64)
    jev_version: str | None = Field(default=None, max_length=64)
    provider_status: ProviderStatus = ProviderStatus.SUCCESS

    @model_validator(mode="after")
    def review_label_is_consistent(self):
        if self.decision == VerificationLabel.REVIEW_REQUIRED:
            self.requires_human_review = True
        return self


class ProviderResponse(BaseModel):
    """The only model-controlled fields accepted from external providers."""

    model_config = ConfigDict(extra="forbid")

    decision: VerificationLabel
    summary: str = Field(min_length=1, max_length=4_000)
    uncertainty: str | None = Field(default=None, max_length=2_000)
    evidence_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    requires_human_review: bool = False
    confidence: float | None = Field(default=None, ge=0, le=1)
