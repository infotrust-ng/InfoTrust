"""AI-owned v1 contracts. Existing backend assessment schemas are unchanged."""
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

class VerificationLabel(StrEnum):
    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    MISLEADING_CONTEXT = "MISLEADING_CONTEXT"
    OUTDATED = "OUTDATED"
    UNVERIFIED = "UNVERIFIED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"

class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=False)

ShortText = Annotated[str, Field(min_length=1, max_length=2000)]
LanguageCode = Literal["en", "pcm", "ha", "yo", "ig", "und"]
Topic = Literal["election_schedule", "registration_eligibility", "polling_procedure", "official_announcement", "electoral_security", "scam", "impersonation", "process_allegation", "results", "political_commentary", "unrelated", "unknown"]

class TextInput(Contract):
    schema_version: Literal["1.0"] = "1.0"
    content_id: UUID
    text: str = Field(min_length=1, max_length=20000)
    language_hint: LanguageCode | None = None

    @model_validator(mode="after")
    def nonblank(self):
        if not self.text.strip():
            raise ValueError("content must not be blank")
        return self

class Language(Contract):
    primary: LanguageCode
    languages: list[LanguageCode] = Field(min_length=1, max_length=6)
    mixed: bool
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    uncertain: bool

    @model_validator(mode="after")
    def consistent(self):
        if len(set(self.languages)) != len(self.languages) or self.primary not in self.languages:
            raise ValueError("invalid language list")
        if self.mixed != (len(self.languages) > 1):
            raise ValueError("mixed flag must match languages")
        return self

class Claim(Contract):
    text: ShortText
    original_quote: ShortText
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)
    attribution: ShortText | None
    kind: Literal["factual", "opinion", "prediction", "question", "satire", "call_to_action", "unclear"]
    requires_verification: bool

    @model_validator(mode="after")
    def consistent(self):
        if self.end <= self.start:
            raise ValueError("invalid source span")
        if self.kind != "factual" and self.requires_verification:
            raise ValueError("nonfactual item cannot require factual verification")
        return self

class Relevance(Contract):
    relevant: bool | None
    topics: list[Topic] = Field(min_length=1, max_length=12)
    rationale: ShortText

class ModelTriage(Contract):
    language: Language
    claims: list[Claim] = Field(max_length=40)
    relevance: Relevance
    uncertainties: list[ShortText] = Field(max_length=20)
    abstained: bool

class Metadata(Contract):
    provider: str
    model: str
    model_version: str | None
    prompt_version: str
    mock: bool
    elapsed_ms: float = Field(ge=0)

class TriageResult(Contract):
    schema_version: Literal["1.0"] = "1.0"
    content_id: UUID
    original_text: str
    triage: ModelTriage
    metadata: Metadata
    requires_human_review: Literal[True] = True
    review_reasons: list[str]
    # Phase 2 has no evidence verdict. Triage must never imply verification.
    verification_performed: Literal[False] = False
