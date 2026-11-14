"""AI-local language contracts; shared triage schemas remain unchanged."""

from typing import Literal
from uuid import UUID

from pydantic import ConfigDict

from .providers.gemini import GeminiUsage
from .schemas import Contract, Language, Metadata


class LanguageIdentification(Language):
    """A model estimate, not calibrated linguistic or factual certainty.

    `und` means unknown or outside the supported language set. In a mixed
    result it may represent an unidentified segment, never another named language.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class LanguageProviderResponse(Contract):
    language: LanguageIdentification
    usage: GeminiUsage | None = None
    model_version: str | None = None


class LanguageResult(Contract):
    schema_version: Literal["language-1.0"] = "language-1.0"
    content_id: UUID
    original_text: str
    language: LanguageIdentification
    metadata: Metadata
    usage: GeminiUsage | None = None
    requires_human_review: Literal[True] = True
    review_reasons: list[str]
