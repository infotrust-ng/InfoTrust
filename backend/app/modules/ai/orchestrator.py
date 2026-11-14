from time import monotonic
from .prompts import VERSION
from .providers.base import TextProvider, ProviderError
from .schemas import TextInput, ModelTriage, Metadata, TriageResult

class TextPipeline:
    def __init__(self, provider: TextProvider):
        self.provider = provider

    def run(self, request: TextInput) -> TriageResult:
        request = TextInput.model_validate(request)
        start = monotonic()
        result = ModelTriage.model_validate(self.provider.triage(request).model_dump())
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
                            model_version=self.provider.model_version, prompt_version=VERSION,
                            mock=self.provider.mock, elapsed_ms=(monotonic()-start)*1000))
