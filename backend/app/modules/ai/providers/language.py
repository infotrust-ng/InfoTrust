"""Language-only providers using the existing bounded Gemini transport."""

from typing import Protocol

import httpx
from pydantic import ValidationError

from ..config import GeminiConfig
from ..language_prompts import SYSTEM
from ..language_schemas import LanguageIdentification, LanguageProviderResponse
from ..schemas import TextInput
from .base import ProviderError
from .gemini import GeminiProvider, GeminiProviderError


class LanguageProvider(Protocol):
    provider: str
    model: str
    mock: bool

    def identify(self, request: TextInput) -> LanguageProviderResponse: ...


class GeminiLanguageProvider:
    provider = "gemini"
    mock = False

    def __init__(
        self, config: GeminiConfig, transport: httpx.BaseTransport | None = None
    ):
        self.model = config.model
        self._gemini = GeminiProvider(config, transport)

    def identify(self, request: TextInput) -> LanguageProviderResponse:
        request = TextInput.model_validate(request.model_dump(), strict=True)
        data = self._gemini._generate(
            request, SYSTEM, LanguageIdentification.model_json_schema()
        )
        structured, usage, version = self._gemini._parse_envelope(data)
        try:
            language = LanguageIdentification.model_validate(structured, strict=True)
        except ValidationError:
            raise GeminiProviderError("SCHEMA_VALIDATION_ERROR", usage=usage) from None
        return LanguageProviderResponse(
            language=language, usage=usage, model_version=version
        )


class MockLanguageProvider:
    """Exact replay of synthetic fixtures, never a language detector."""

    provider = "fixture"
    model = "language-fixture-v1"
    mock = True

    def __init__(self, fixtures: dict[str, dict]):
        self._fixtures = {
            text: LanguageIdentification.model_validate(payload, strict=True).model_dump()
            for text, payload in fixtures.items()
        }

    def identify(self, request: TextInput) -> LanguageProviderResponse:
        if request.text not in self._fixtures:
            raise ProviderError("MOCK_FIXTURE_MISSING")
        return LanguageProviderResponse(
            language=LanguageIdentification.model_validate(
                self._fixtures[request.text], strict=True
            ),
            model_version="1",
        )
