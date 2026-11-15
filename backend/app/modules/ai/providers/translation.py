"""Translation providers sharing existing Gemini limits and envelope validation."""

from typing import Protocol

import httpx
from pydantic import ValidationError

from ..config import GeminiConfig
from ..translation_prompts import SYSTEM
from ..translation_schemas import (
    ModelTranslation,
    TranslationProviderResponse,
    TranslationRequest,
)
from .base import ProviderError
from .gemini import GeminiProvider, GeminiProviderError


class TranslationProvider(Protocol):
    provider: str
    model: str
    mock: bool

    def translate(self, request: TranslationRequest) -> TranslationProviderResponse: ...


class GeminiTranslationProvider:
    provider = "gemini"
    mock = False

    def __init__(
        self, config: GeminiConfig, transport: httpx.BaseTransport | None = None
    ):
        self.model = config.model
        self._gemini = GeminiProvider(config, transport)

    def translate(self, request: TranslationRequest) -> TranslationProviderResponse:
        request = TranslationRequest.model_validate(
            request.model_dump(warnings=False), strict=True
        )
        if request.source_language in (None, "und"):
            raise ProviderError("CONFIGURATION_ERROR")
        data = self._gemini._generate(
            request, SYSTEM, ModelTranslation.model_json_schema()
        )
        structured, usage, version = self._gemini._parse_envelope(data)
        try:
            translation = ModelTranslation.model_validate(structured, strict=True)
        except ValidationError:
            raise GeminiProviderError("SCHEMA_VALIDATION_ERROR", usage=usage) from None
        return TranslationProviderResponse(
            translation=translation, usage=usage, model_version=version
        )


class MockTranslationProvider:
    """Exact synthetic fixture replay; never a translator or automatic fallback."""

    provider = "fixture"
    model = "translation-fixture-v1"
    mock = True

    def __init__(self, fixtures: dict[tuple[str, str, str], dict]):
        self._fixtures = {
            key: ModelTranslation.model_validate(value, strict=True).model_dump()
            for key, value in fixtures.items()
        }

    def translate(self, request: TranslationRequest) -> TranslationProviderResponse:
        key = (request.original_text, request.source_language, request.target_language)
        if key not in self._fixtures:
            raise ProviderError("MOCK_FIXTURE_MISSING")
        return TranslationProviderResponse(
            translation=ModelTranslation.model_validate(
                self._fixtures[key], strict=True
            ),
            model_version="1",
        )
