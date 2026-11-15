from time import monotonic

from pydantic import ValidationError

from .execution import TriageExecution
from .prompts import VERSION
from .providers.base import MetadataTextProvider, ProviderError, TextProvider
from .providers.gemini import GeminiResponse
from .schemas import Metadata, ModelTriage, TextInput, TriageResult


class TextPipeline:
    def __init__(self, provider: TextProvider):
        self.provider = provider

    def run(self, request: TextInput) -> TriageResult:
        request = TextInput.model_validate(request)
        start = monotonic()
        result = ModelTriage.model_validate(self.provider.triage(request).model_dump())
        return self._finalize(request, result, start, self.provider.model_version)

    def run_with_metadata(self, request: TextInput) -> TriageExecution:
        """Execute once, preserving validation/review and optional provider usage.

        Errors propagate without retrying via the legacy method. Providers without
        the optional capability use triage once and report unknown usage.
        """
        request = TextInput.model_validate(request)
        start = monotonic()
        usage = None
        if isinstance(self.provider, MetadataTextProvider):
            raw = self.provider.triage_with_metadata(request)
            try:
                response = GeminiResponse.model_validate(
                    raw.model_dump(by_alias=True), strict=True
                )
            except ValidationError:
                raise ProviderError("SCHEMA_VALIDATION_ERROR") from None
            result = response.triage
            usage = response.usage
            model_version = response.model_version
        else:
            result = ModelTriage.model_validate(self.provider.triage(request).model_dump())
            model_version = self.provider.model_version
        return TriageExecution(
            result=self._finalize(request, result, start, model_version), usage=usage
        )

    def _finalize(
        self, request: TextInput, result: ModelTriage, start: float,
        model_version: str | None,
    ) -> TriageResult:
        for claim in result.claims:
            if claim.end > len(request.text) or request.text[claim.start:claim.end] != claim.original_quote:
                raise ProviderError("INVALID_SOURCE_SPAN")
        reasons = ["triage_only"]
        if self.provider.mock:
            reasons.append("mock_output")
        if result.language.primary == "und" or result.language.uncertain or result.language.confidence < 0.8:
            reasons.append("uncertain_language")
            result = result.model_copy(update={"abstained": True})
        if result.abstained:
            reasons.append("abstention")
        if result.uncertainties:
            reasons.append("uncertainty")
        return TriageResult(content_id=request.content_id, original_text=request.text,
                            triage=result, review_reasons=reasons,
                            metadata=Metadata(provider=self.provider.provider, model=self.provider.model,
                            model_version=model_version, prompt_version=VERSION,
                            mock=self.provider.mock, elapsed_ms=(monotonic()-start)*1000))
