from time import monotonic

from pydantic import ValidationError

from .claim_validation import validate_claims
from .execution import TriageExecution
from .prompts import VERSION
from .providers.base import MetadataTextProvider, ProviderError, TextProvider
from .providers.gemini import GeminiResponse
from .schemas import Metadata, ModelTriage, TextInput, TriageResult


class TextPipeline:
    def __init__(self, provider: TextProvider):
        self.provider = provider

    def run(self, request: TextInput) -> TriageResult:
        request = self._validate_request(request)
        start = monotonic()
        result = self._validate_triage(self.provider.triage(request))
        return self._finalize(request, result, start, self.provider.model_version)

    def run_with_metadata(self, request: TextInput) -> TriageExecution:
        """Execute once, preserving validation/review and optional provider usage.

        Errors propagate without retrying via the legacy method. Providers without
        the optional capability use triage once and report unknown usage.
        """
        request = self._validate_request(request)
        start = monotonic()
        usage = None
        if isinstance(self.provider, MetadataTextProvider):
            raw = self.provider.triage_with_metadata(request)
            try:
                response = GeminiResponse.model_validate(
                    raw.model_dump(by_alias=True, warnings=False), strict=True
                )
            except (ValidationError, AttributeError):
                raise ProviderError("SCHEMA_VALIDATION_ERROR") from None
            result = response.triage
            usage = response.usage
            model_version = response.model_version
        else:
            result = self._validate_triage(self.provider.triage(request))
            model_version = self.provider.model_version
        return TriageExecution(
            result=self._finalize(request, result, start, model_version), usage=usage
        )

    def _finalize(
        self,
        request: TextInput,
        result: ModelTriage,
        start: float,
        model_version: str | None,
    ) -> TriageResult:
        result, claim_reasons = validate_claims(request, result)
        reasons = ["triage_only", "extraction_quality_unvalidated", *claim_reasons]
        if self.provider.mock:
            reasons.append("mock_output")
        if (
            "und" in result.language.languages
            or result.language.uncertain
            or result.language.confidence < 0.8
        ):
            reasons.append("uncertain_language")
            result = result.model_copy(update={"abstained": True})
        if result.abstained:
            reasons.append("abstention")
            # Existing backend consumers filter this flag, not global abstention.
            result = result.model_copy(
                update={
                    "claims": [
                        claim.model_copy(update={"requires_verification": False})
                        for claim in result.claims
                    ]
                }
            )
        if result.uncertainties:
            reasons.append("uncertainty")
        return TriageResult(
            content_id=request.content_id,
            original_text=request.text,
            triage=result,
            review_reasons=reasons,
            metadata=Metadata(
                provider=self.provider.provider,
                model=self.provider.model,
                model_version=model_version,
                prompt_version=VERSION,
                mock=self.provider.mock,
                elapsed_ms=(monotonic() - start) * 1000,
            ),
        )

    @staticmethod
    def _validate_request(request: TextInput) -> TextInput:
        payload = (
            request.model_dump(warnings=False)
            if isinstance(request, TextInput)
            else request
        )
        return TextInput.model_validate(payload, strict=True)

    @staticmethod
    def _validate_triage(raw: ModelTriage) -> ModelTriage:
        try:
            return ModelTriage.model_validate(
                raw.model_dump(warnings=False), strict=True
            )
        except (ValidationError, AttributeError):
            raise ProviderError("SCHEMA_VALIDATION_ERROR") from None
