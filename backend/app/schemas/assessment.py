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
    PARTIAL = "partial"
    OUTDATED = "outdated"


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
    # Result of the deterministic evidence gate. ``False`` means retrieval
    # selected no eligible evidence; ``None`` means the caller did not run it.
    evidence_sufficient: bool | None = None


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


# --- assessment-v2: per-passage claim judgement --------------------------------


class EvidenceStance(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    PARTIAL = "partial"
    CONTEXT = "context"
    IRRELEVANT = "irrelevant"
    OUTDATED = "outdated"


class VerdictCategory(StrEnum):
    SUPPORTED = "supported"
    FALSE = "false"
    MISLEADING = "misleading"
    PARTIALLY_TRUE = "partially_true"
    OUTDATED = "outdated"
    UNVERIFIED = "unverified"
    CONFLICTING = "conflicting"
    NOT_FACT_CHECKABLE = "not_fact_checkable"


ModelVerdict = Literal[
    "supported", "false", "misleading", "partially_true", "outdated", "unverified", "conflicting",
]


class JudgementPassage(BaseModel):
    """One selected evidence passage. Its text is untrusted data."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: uuid.UUID
    title: str | None = Field(default=None, max_length=1_000)
    publisher: str = Field(min_length=1, max_length=255)
    published_at: datetime | None = None
    text: str = Field(min_length=1, max_length=8_000)


class ClaimJudgementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: uuid.UUID
    proposition: str = Field(min_length=1, max_length=4_000)
    original_claim: str = Field(min_length=1, max_length=20_000)
    speaker: str | None = Field(default=None, max_length=255)
    negated: bool = False
    passages: list[JudgementPassage] = Field(min_length=1, max_length=12)
    # Independently verifiable atomic parts of a compound proposition, split
    # deterministically by the verifier (empty for a single proposition).
    parts: list[str] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def parts_are_bounded(self):
        if any(not part.strip() or len(part) > 4_000 for part in self.parts):
            raise ValueError("each part must be non-empty and at most 4000 characters")
        return self


class PassageJudgement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: uuid.UUID
    stance: EvidenceStance
    quote: str = Field(default="", max_length=1_000)


class PartJudgement(BaseModel):
    """Stance of the evidence towards one atomic part of a compound proposition."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0, lt=4)
    stance: Literal["supports", "contradicts", "unverified"]
    evidence_id: uuid.UUID | None = None
    quote: str = Field(default="", max_length=1_000)


class ContextJudgement(BaseModel):
    """Verbatim context that a claim omits or distorts (basis for 'misleading')."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: uuid.UUID
    quote: str = Field(min_length=1, max_length=1_000)


class ProviderJudgement(BaseModel):
    """The only model-controlled fields accepted for an assessment-v2 judgement."""

    model_config = ConfigDict(extra="forbid")

    passages: list[PassageJudgement] = Field(default_factory=list, max_length=12)
    parts: list[PartJudgement] = Field(default_factory=list, max_length=4)
    context: ContextJudgement | None = None
    verdict: ModelVerdict
    explanation: str = Field(min_length=1, max_length=1_500)
    confidence: float | None = Field(default=None, ge=0, le=1)


_CORE_JUDGEMENT_KEYS = frozenset({"passages", "verdict", "explanation", "confidence"})
_PART_KEYS = ("index", "stance", "evidence_id", "quote")


def coerce_judgement(
    data: object, *, part_count: int, allowed_ids: set[uuid.UUID] | None = None,
) -> tuple[ProviderJudgement, list[str]]:
    """Validate a judgement strictly on its core fields and tolerantly on optional ones.

    The core (passages, verdict, explanation, confidence) must be valid or this raises.
    Optional per-part and context fields are repaired or dropped instead: unknown keys
    are ignored, 1-based part numbering is shifted, out-of-range, duplicate, malformed or
    unknown-evidence parts and an empty or invalid context are dropped. Each repair is
    reported in the returned notes. Dropped parts only mean that part results are
    unavailable; they never discard the core judgement.
    """
    if not isinstance(data, dict):
        raise TypeError("judgement must be an object")
    notes: list[str] = []
    extra = set(data) - _CORE_JUDGEMENT_KEYS - {"parts", "context"}
    if extra:
        notes.append("judge_extra_keys_ignored")
    core = ProviderJudgement.model_validate({k: data[k] for k in _CORE_JUDGEMENT_KEYS if k in data})
    parts: list[PartJudgement] = []
    raw_parts = data.get("parts") or []
    if raw_parts and not isinstance(raw_parts, list):
        raw_parts = []
        notes.append("judge_parts_dropped")
    if raw_parts and part_count == 0:
        notes.append("judge_parts_unexpected")
        raw_parts = []
    items = [item for item in raw_parts if isinstance(item, dict)]
    if len(items) != len(raw_parts):
        notes.append("judge_parts_dropped")
    indexes = [item.get("index") for item in items]
    # Unambiguous 1-based numbering: every index in 1..n and the index n itself present.
    if items and all(isinstance(i, int) and 1 <= i <= part_count for i in indexes) and part_count in indexes:
        items = [{**item, "index": item["index"] - 1} for item in items]
        notes.append("judge_parts_one_based")
    seen: set[int] = set()
    for item in items[: 2 * max(part_count, 1)]:
        if set(item) - set(_PART_KEYS):
            notes.append("judge_part_extra_keys_ignored")
        try:
            part = PartJudgement.model_validate({k: item[k] for k in _PART_KEYS if k in item})
        except ValueError:
            notes.append("judge_parts_dropped")
            continue
        if part.index >= part_count or part.index in seen or (
            allowed_ids is not None and part.evidence_id is not None and part.evidence_id not in allowed_ids
        ):
            notes.append("judge_parts_dropped")
            continue
        seen.add(part.index)
        parts.append(part)
    context = None
    raw_context = data.get("context")
    if raw_context not in (None, {}, ""):
        try:
            context = ContextJudgement.model_validate(
                {k: raw_context[k] for k in ("evidence_id", "quote") if k in raw_context}
            ) if isinstance(raw_context, dict) else None
        except ValueError:
            context = None
        if context is not None and allowed_ids is not None and context.evidence_id not in allowed_ids:
            context = None
        if context is None:
            notes.append("judge_context_dropped")
    elif raw_context == {}:
        notes.append("judge_context_dropped")
    judgement = core.model_copy(update={"parts": parts, "context": context})
    return judgement, list(dict.fromkeys(notes))


class ClaimJudgementOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judgement: ProviderJudgement | None = None
    # Repairs applied to optional judge fields (never model-controlled text).
    notes: list[str] = Field(default_factory=list, max_length=20)
    provider: str = Field(min_length=1, max_length=64)
    model_name: str = Field(min_length=1, max_length=128)
    model_version: str | None = Field(default=None, max_length=128)
    prompt_version: str = Field(min_length=1, max_length=64)
    provider_status: ProviderStatus = ProviderStatus.SUCCESS
    error: str | None = Field(default=None, max_length=500)
