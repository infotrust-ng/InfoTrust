"""Additive AI-local translation contracts; no verification verdicts."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from .language_schemas import LanguageResult
from .providers.gemini import GeminiUsage
from .schemas import Contract, Metadata

TargetLanguage = Literal["en", "pcm", "ha", "yo", "ig"]
SourceLanguage = Literal["en", "pcm", "ha", "yo", "ig", "mixed", "und"]
Check = Literal["preserved", "uncertain", "failed"]
BoundedText = Annotated[str, Field(min_length=1, max_length=40000)]
Flag = Literal[
    "ambiguous_expression",
    "missing_context",
    "ocr_noise",
    "diacritics",
    "source_language_conflict",
    "unsupported_segment",
    "prompt_injection",
]


class TranslationContract(Contract):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TranslationRequest(TranslationContract):
    schema_version: Literal["translation-1.0"] = "translation-1.0"
    content_id: UUID
    original_text: str = Field(min_length=1, max_length=20000, repr=False)
    source_language: SourceLanguage | None = None
    target_language: TargetLanguage
    # Backend-supplied literal names/dates/locations requiring exact preservation.
    protected_spans: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list, max_length=100, repr=False
    )

    @model_validator(mode="after")
    def valid_content(self):
        if not self.original_text.strip():
            raise ValueError("content must not be blank")
        if len(set(self.protected_spans)) != len(self.protected_spans):
            raise ValueError("duplicate protected spans")
        if any(
            not span.strip() or span not in self.original_text
            for span in self.protected_spans
        ):
            raise ValueError("protected spans must occur in the original")
        return self


class PreservationChecks(TranslationContract):
    """Required model self-reports, never independent verification."""

    names: Check
    locations: Check
    dates: Check
    numbers: Check
    negation: Check
    attribution: Check
    modality: Check
    no_added_information: Check


class ModelTranslation(TranslationContract):
    source_language: SourceLanguage
    target_language: TargetLanguage
    translated_text: BoundedText | None = Field(repr=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    uncertain: bool
    ambiguity_flags: list[Flag] = Field(max_length=7)
    preservation: PreservationChecks
    abstained: bool

    @model_validator(mode="after")
    def consistent(self):
        if self.abstained != (self.translated_text is None):
            raise ValueError("abstention requires no translated text")
        if self.translated_text is not None and not self.translated_text.strip():
            raise ValueError("translation must not be blank")
        if len(set(self.ambiguity_flags)) != len(self.ambiguity_flags):
            raise ValueError("duplicate ambiguity flags")
        return self


class TranslationProviderResponse(TranslationContract):
    translation: ModelTranslation
    usage: GeminiUsage | None = None
    model_version: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,128}$")] | None = (
        None
    )


class TranslationFailure(TranslationContract):
    code: Literal[
        "CONFIGURATION_ERROR",
        "RATE_LIMIT",
        "PROVIDER_TIMEOUT",
        "PROVIDER_UNAVAILABLE",
        "PROVIDER_REJECTED",
        "RESPONSE_TOO_LARGE",
        "BLOCKED_RESPONSE",
        "TRUNCATED_RESPONSE",
        "EMPTY_RESPONSE",
        "INCOMPLETE_RESPONSE",
        "MALFORMED_RESPONSE",
        "SCHEMA_VALIDATION_ERROR",
        "MOCK_FIXTURE_MISSING",
        "PROVIDER_ERROR",
        "LANGUAGE_MISMATCH",
        "PRESERVATION_FAILED",
    ]
    stage: Literal["language_identification", "translation"]
    retryable: bool = False


class TranslationResult(TranslationContract):
    schema_version: Literal["translation-1.0"] = "translation-1.0"
    content_id: UUID
    original_text: str = Field(repr=False)
    source_language: SourceLanguage
    target_language: TargetLanguage
    translated_text: BoundedText | None = Field(repr=False)
    status: Literal["review_required", "unchanged", "abstained", "failed"]
    confidence: float | None = Field(ge=0, le=1, allow_inf_nan=False)
    uncertain: bool
    ambiguity_flags: list[Flag]
    preservation: PreservationChecks | None
    preservation_failures: list[str]
    metadata: Metadata
    usage: GeminiUsage | None = None
    language_detection: LanguageResult | None = Field(default=None, repr=False)
    failure: TranslationFailure | None = None
    requires_human_review: Literal[True] = True
    review_reasons: list[str]
    verification_performed: Literal[False] = False

    @model_validator(mode="after")
    def consistent(self):
        if (self.status == "failed") != (self.failure is not None):
            raise ValueError("failed status requires failure details")
        if (self.status in ("failed", "abstained")) != (self.translated_text is None):
            raise ValueError("failed or abstained results must withhold translation")
        if self.status == "unchanged" and self.translated_text != self.original_text:
            raise ValueError("identity output must preserve original text")
        if self.status == "review_required" and self.preservation is None:
            raise ValueError("translation requires preservation report")
        if self.translated_text is not None and (
            self.preservation_failures
            or (
                self.preservation
                and "failed" in self.preservation.model_dump().values()
            )
        ):
            raise ValueError("failed preservation must withhold translation")
        if self.source_language == "und" and self.translated_text is not None:
            raise ValueError("unknown source must withhold translation")
        return self
