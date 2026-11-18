"""Opt-in AI execution envelope; existing triage contracts are unchanged."""

from pydantic import Field

from .providers.gemini import GeminiUsage
from .schemas import Contract, Metadata, TriageResult


class TriageExecution(Contract):
    """Validated triage plus call-local usage; absent counts mean unknown."""

    result: TriageResult = Field(repr=False)
    usage: GeminiUsage | None = None

    @property
    def metadata(self) -> Metadata:
        """Expose call-local model metadata without duplicating it in the envelope."""
        return self.result.metadata

    def event_metadata(self) -> dict[str, object]:
        """Return the sanitized execution fields persisted in backend audit events."""
        metadata = self.metadata
        return {
            "provider": metadata.provider,
            "model": metadata.model,
            "model_version": metadata.model_version,
            "prompt_version": metadata.prompt_version,
            "mock": metadata.mock,
            "usage": {
                field: getattr(self.usage, field) if self.usage else None
                for field in GeminiUsage.model_fields
            },
        }
