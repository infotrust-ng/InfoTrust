from typing import TYPE_CHECKING, Protocol, runtime_checkable
from ..schemas import TextInput, ModelTriage

class ProviderError(RuntimeError):
    """Sanitized execution failure, never a verification label."""
    def __init__(self, code: str, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)

class TextProvider(Protocol):
    provider: str
    model: str
    model_version: str | None
    mock: bool
    def triage(self, request: TextInput) -> ModelTriage: ...


if TYPE_CHECKING:
    from .gemini import GeminiResponse


@runtime_checkable
class MetadataTextProvider(Protocol):
    """Optional capability using the existing typed metadata response shape."""

    def triage_with_metadata(self, request: TextInput) -> "GeminiResponse": ...
