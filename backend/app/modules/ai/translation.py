"""Opt-in translation and conservative review routing; no claim verification."""

from __future__ import annotations

import re
from collections import Counter
from time import monotonic
from typing import get_args
from uuid import UUID

from pydantic import ValidationError

from .language import LanguagePipeline
from .language_prompts import VERSION as LANGUAGE_VERSION
from .providers.base import ProviderError
from .providers.gemini import GeminiUsage
from .providers.translation import TranslationProvider
from .schemas import Metadata, TextInput
from .translation_prompts import VERSION
from .translation_schemas import (
    SourceLanguage,
    TargetLanguage,
    TranslationFailure,
    TranslationProviderResponse,
    TranslationRequest,
    TranslationResult,
)

# Deliberately literal: changes in formatting are escalated, not normalized away.
_NUMBERS = re.compile(r"[+−-]?\d+(?:[.,:/\-]\d+)*(?:[%％])?")
_ACRONYMS = re.compile(r"\b[A-Z]{2,}\b")
_NEGATION = {
    "en": re.compile(
        r"\b(?:no|not|never|neither|nor|without)\b|n['’]t\b", re.IGNORECASE
    ),
    "pcm": re.compile(r"\b(?:no|not|never|without)\b|n['’]t\b", re.IGNORECASE),
}


def preservation_failures(request: TranslationRequest, text: str) -> list[str]:
    """Limited literal checks, not semantic or named-entity verification."""
    failures = []
    if Counter(_NUMBERS.findall(request.original_text)) != Counter(
        _NUMBERS.findall(text)
    ):
        failures.append("numeric_literals_changed")
    if Counter(_ACRONYMS.findall(request.original_text)) != Counter(
        _ACRONYMS.findall(text)
    ):
        failures.append("acronyms_changed")
    if any(
        request.original_text.count(span) != text.count(span)
        for span in request.protected_spans
    ):
        failures.append("protected_spans_changed")
    if request.source_language in _NEGATION and request.target_language in _NEGATION:
        source_negation = bool(
            _NEGATION[request.source_language].search(request.original_text)
        )
        target_negation = bool(_NEGATION[request.target_language].search(text))
        if source_negation != target_negation:
            failures.append("negation_marker_changed")
    return failures


class TranslationPipeline:
    def __init__(
        self,
        provider: TranslationProvider,
        language_pipeline: LanguagePipeline | None = None,
    ):
        self.provider = provider
        self.language_pipeline = language_pipeline

    def run(self, request: TranslationRequest) -> TranslationResult:
        # Revalidate even constructed/mutated Pydantic instances at this boundary.
        request = TranslationRequest.model_validate(
            request.model_dump(warnings=False), strict=True
        )
        start = monotonic()
        reasons = [
            "translation_quality_unvalidated",
            "semantic_preservation_requires_review",
        ]
        source = request.source_language
        detection = None

        def result(
            status,
            *,
            text=None,
            response=None,
            failure=None,
            flags=None,
            checks=None,
            failures=None,
            uncertain=True,
            confidence=None,
            actor=None,
            usage=None,
            prompt_version=VERSION,
        ):
            metadata = Metadata(
                provider=actor.provider if actor else "local",
                model=actor.model if actor else "translation-policy-v1",
                mock=actor.mock if actor else False,
                model_version=response.model_version if response else None,
                prompt_version=prompt_version,
                elapsed_ms=(monotonic() - start) * 1000,
            )
            return TranslationResult(
                content_id=request.content_id,
                original_text=request.original_text,
                source_language=source or "und",
                target_language=request.target_language,
                translated_text=text,
                status=status,
                confidence=confidence,
                uncertain=uncertain,
                ambiguity_flags=flags or [],
                preservation=checks,
                preservation_failures=failures or [],
                metadata=metadata,
                usage=response.usage if response else usage,
                language_detection=detection,
                failure=failure,
                review_reasons=list(dict.fromkeys(reasons)),
            )

        def failed(error, stage, actor):
            # Custom providers must not leak arbitrary exception messages/codes.
            codes = get_args(TranslationFailure.model_fields["code"].annotation)
            code = error.code if error.code in codes else "PROVIDER_ERROR"
            usage = getattr(error, "usage", None)
            if usage is not None:
                try:
                    usage = GeminiUsage.model_validate(
                        usage.model_dump(by_alias=True, warnings=False)
                    )
                except (ValidationError, AttributeError):
                    usage = None
            reasons.append("provider_failure")
            return result(
                "failed",
                actor=actor,
                usage=usage,
                prompt_version=LANGUAGE_VERSION
                if stage == "language_identification" and actor is not None
                else VERSION,
                failure=TranslationFailure(
                    code=code, stage=stage, retryable=bool(error.retryable)
                ),
            )

        if source is None:
            if self.language_pipeline is None:
                return failed(
                    ProviderError("CONFIGURATION_ERROR"),
                    "language_identification",
                    None,
                )
            try:
                detection = self.language_pipeline.run(
                    TextInput(content_id=request.content_id, text=request.original_text)
                )
            except ProviderError as error:
                return failed(
                    error, "language_identification", self.language_pipeline.provider
                )
            language = detection.language
            reasons.extend(detection.review_reasons)
            source = (
                "und"
                if "und" in language.languages
                else ("mixed" if language.mixed else language.primary)
            )
        if source == "und":
            reasons.append("unknown_language")
            return result("abstained")
        if source == "mixed":
            reasons.append("mixed_language")
        if source == request.target_language:
            reasons.append("same_language_identity")
            return result("unchanged", text=request.original_text)

        resolved = TranslationRequest.model_validate(
            {
                **request.model_dump(),
                "source_language": source,
            },
            strict=True,
        )
        try:
            raw = self.provider.translate(resolved)
            response = TranslationProviderResponse.model_validate(
                raw.model_dump(by_alias=True, warnings=False), strict=True
            )
        except (ValidationError, AttributeError):
            return failed(
                ProviderError("SCHEMA_VALIDATION_ERROR"), "translation", self.provider
            )
        except ProviderError as error:
            return failed(error, "translation", self.provider)

        model = response.translation
        if self.provider.mock:
            reasons.append("mock_output")
        if (
            model.source_language != source
            or model.target_language != request.target_language
        ):
            reasons.append("language_mismatch")
            return result(
                "failed",
                response=response,
                actor=self.provider,
                failure=TranslationFailure(
                    code="LANGUAGE_MISMATCH", stage="translation"
                ),
            )
        flags = model.ambiguity_flags
        if (
            model.abstained
            or "unsupported_segment" in flags
            or "source_language_conflict" in flags
        ):
            reasons.append("model_abstention")
            return result(
                "abstained",
                response=response,
                actor=self.provider,
                flags=flags,
                checks=model.preservation,
                confidence=model.confidence,
            )
        checks = model.preservation.model_dump()
        failures = [
            f"model_{name}" for name, value in checks.items() if value == "failed"
        ]
        failures.extend(preservation_failures(resolved, model.translated_text))
        uncertain = (
            model.uncertain
            or bool(flags)
            or model.confidence < 0.8
            or "uncertain" in checks.values()
            or (detection is not None and detection.language.uncertain)
        )
        if failures:
            reasons.append("preservation_failed")
        if uncertain:
            reasons.append("uncertain_translation")
        if flags:
            reasons.append("ambiguous_translation")
        return result(
            "failed" if failures else "review_required",
            text=None if failures else model.translated_text,
            response=response,
            actor=self.provider,
            confidence=model.confidence,
            uncertain=True if failures else uncertain,
            flags=flags,
            checks=model.preservation,
            failures=failures,
            failure=TranslationFailure(code="PRESERVATION_FAILED", stage="translation")
            if failures
            else None,
        )

    def translate_claim(
        self,
        claim_id: UUID,
        original_text: str,
        source_language: SourceLanguage,
        target_language: TargetLanguage = "en",
        protected_spans: list[str] | None = None,
    ) -> ClaimTranslationHandoff:
        """Translate a single candidate claim, preserving provenance and entity checks."""
        from .handoff import ClaimTranslationHandoff

        valid_spans = [
            span.strip()
            for span in (protected_spans or [])
            if span.strip() and span in original_text
        ]
        # Remove duplicates while preserving order
        unique_spans = list(dict.fromkeys(valid_spans))

        req = TranslationRequest(
            content_id=claim_id,
            original_text=original_text,
            source_language=source_language,
            target_language=target_language,
            protected_spans=unique_spans,
        )
        res = self.run(req)

        literal_passed = bool(not res.preservation_failures and res.status != "failed")
        return ClaimTranslationHandoff(
            claim_id=claim_id,
            original_text=original_text,
            source_language=source_language,
            target_language=target_language,
            translated_text=res.translated_text or original_text,
            confidence=res.confidence if res.confidence is not None else 0.0,
            is_uncertain=bool(res.uncertain or res.status == "failed"),
            literal_checks_passed=literal_passed,
            literal_failures=res.preservation_failures,
            model_preservation_report=res.preservation,
            ambiguity_flags=[str(f) for f in res.ambiguity_flags],
            semantic_preservation_guaranteed=False,
            requires_human_review=True,
        )
