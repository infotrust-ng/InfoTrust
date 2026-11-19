"""Standalone identification and conservative review routing; no claim extraction."""

import re
from time import monotonic

from pydantic import ValidationError

from .language_prompts import VERSION
from .language_schemas import (
    LanguageIdentification,
    LanguageProviderResponse,
    LanguageResult,
)
from .providers.base import ProviderError
from .providers.language import LanguageProvider
from .schemas import Metadata, TextInput

# Every review reason LanguagePipeline can emit (registry for citizen messages).
LANGUAGE_REVIEW_REASONS: tuple[str, ...] = (
    "language_quality_unvalidated",
    "no_linguistic_content",
    "short_input",
    "unknown_language",
    "low_language_confidence",
    "mixed_language",
    "language_hint_conflict",
    "uncertain_language",
    "mock_output",
)
LANGUAGE_ERROR_CODES: tuple[str, ...] = ("SCHEMA_VALIDATION_ERROR",)


class LanguagePipeline:
    def __init__(self, provider: LanguageProvider):
        self.provider = provider

    def run(self, request: TextInput) -> LanguageResult:
        request = TextInput.model_validate(request.model_dump(), strict=True)
        start = monotonic()
        reasons = ["language_quality_unvalidated"]
        # Conservative whitespace-token heuristic, not linguistic segmentation.
        # Combining marks stay with their token; source text is never normalized.
        words = [
            token for token in re.findall(r"\S+", request.text)
            if any(character.isalpha() for character in token)
        ]
        if not words:
            response = LanguageProviderResponse(
                language=LanguageIdentification(
                    primary="und", languages=["und"], mixed=False,
                    confidence=0.0, uncertain=True,
                ),
                model_version="1",
            )
            provider, model, mock = "local", "nonlinguistic-input-v1", False
            reasons.append("no_linguistic_content")
        else:
            raw = self.provider.identify(request)
            try:
                response = LanguageProviderResponse.model_validate(
                    raw.model_dump(by_alias=True), strict=True
                )
            except ValidationError:
                raise ProviderError("SCHEMA_VALIDATION_ERROR") from None
            provider, model, mock = (
                self.provider.provider, self.provider.model, self.provider.mock
            )
        language = response.language
        uncertain = language.uncertain
        if len(words) <= 3:
            reasons.append("short_input")
            uncertain = True
        if "und" in language.languages:
            reasons.append("unknown_language")
            uncertain = True
        if language.confidence < 0.8:
            reasons.append("low_language_confidence")
            uncertain = True
        if language.mixed:
            reasons.append("mixed_language")
        if request.language_hint not in (None, "und") and (
            request.language_hint not in language.languages
        ):
            reasons.append("language_hint_conflict")
            uncertain = True
        if uncertain:
            reasons.append("uncertain_language")
        if mock:
            reasons.append("mock_output")
        language = LanguageIdentification.model_validate(
            {**language.model_dump(), "uncertain": uncertain}, strict=True
        )
        return LanguageResult(
            content_id=request.content_id,
            original_text=request.text,
            language=language,
            review_reasons=reasons,
            usage=response.usage,
            metadata=Metadata(
                provider=provider, model=model, mock=mock,
                model_version=response.model_version, prompt_version=VERSION,
                elapsed_ms=(monotonic() - start) * 1000,
            ),
        )
