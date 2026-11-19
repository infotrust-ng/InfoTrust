"""Bounded Gemini transport with call-local metadata and sanitized failures."""

import json
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import GeminiConfig
from ..prompts import SYSTEM
from ..schemas import ModelTriage, TextInput
from .base import ProviderError

TokenCount = Annotated[int, Field(ge=0, strict=True)]


class GeminiUsage(BaseModel):
    """Provider-reported counts; missing counts stay unknown, never inferred."""

    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)
    prompt_tokens: TokenCount | None = Field(default=None, alias="promptTokenCount")
    output_tokens: TokenCount | None = Field(default=None, alias="candidatesTokenCount")
    total_tokens: TokenCount | None = Field(default=None, alias="totalTokenCount")
    cached_tokens: TokenCount | None = Field(
        default=None, alias="cachedContentTokenCount"
    )
    thought_tokens: TokenCount | None = Field(default=None, alias="thoughtsTokenCount")
    tool_prompt_tokens: TokenCount | None = Field(
        default=None, alias="toolUsePromptTokenCount"
    )


class GeminiResponse(BaseModel):
    """Opt-in provider-local result; the existing triage contract is unchanged."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    triage: ModelTriage
    usage: GeminiUsage | None = None
    model_version: str | None = None


class GeminiProviderError(ProviderError):
    """Only a fixed error code, retry hint and validated counts leave this boundary."""

    def __init__(
        self, code: str, retryable: bool = False, *, usage: GeminiUsage | None = None
    ):
        super().__init__(code, retryable)
        self.usage = usage


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str
    thought: bool = False
    thoughtSignature: str | None = None


class _Content(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["model"] = "model"
    parts: list[_Part]


# Every code GeminiProviderError can carry (registry for citizen messages).
GEMINI_ERROR_CODES: tuple[str, ...] = (
    "BLOCKED_RESPONSE",
    "CONFIGURATION_ERROR",
    "EMPTY_RESPONSE",
    "INCOMPLETE_RESPONSE",
    "MALFORMED_RESPONSE",
    "PROVIDER_REJECTED",
    "PROVIDER_TIMEOUT",
    "PROVIDER_UNAVAILABLE",
    "RATE_LIMIT",
    "RESPONSE_TOO_LARGE",
    "SCHEMA_VALIDATION_ERROR",
    "TRUNCATED_RESPONSE",
)
_BLOCKED_FINISH_REASONS = frozenset(
    {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
        "IMAGE_RECITATION",
        "ESCALATION",
        "PUP_LIMITED_DISABLED",
    }
)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("non-finite JSON number")


def _load_json(value):
    return json.loads(
        value, object_pairs_hook=_unique_object, parse_constant=_reject_constant
    )


class GeminiProvider:
    provider = "gemini"
    model_version = None
    mock = False

    def __init__(
        self, config: GeminiConfig, transport: httpx.BaseTransport | None = None
    ):
        self.config = config
        self.model = config.model
        self.transport = transport

    def triage(self, request: TextInput) -> ModelTriage:
        return self.triage_with_metadata(request).triage

    def triage_with_metadata(self, request: TextInput) -> GeminiResponse:
        """One request, no retries or fallback; metadata belongs to this call only."""
        return self._parse_response(
            self._generate(request, SYSTEM, ModelTriage.model_json_schema())
        )

    def _generate(self, request: BaseModel, system: str, schema: dict) -> bytearray:
        """Shared bounded transport for AI-local structured tasks."""
        if not self.config.api_key.get_secret_value().strip():
            raise GeminiProviderError("CONFIGURATION_ERROR")
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {"role": "user", "parts": [{"text": request.model_dump_json()}]}
            ],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": self.config.max_output_tokens,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        try:
            with httpx.Client(
                transport=self.transport,
                timeout=self.config.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
                with client.stream(
                    "POST",
                    url,
                    headers={"x-goog-api-key": self.config.api_key.get_secret_value()},
                    json=payload,
                ) as response:
                    if response.status_code == 429:
                        raise GeminiProviderError("RATE_LIMIT", True)
                    if response.status_code == 408:
                        # Google's guidance: 408 is transient and retryable.
                        raise GeminiProviderError("PROVIDER_TIMEOUT", True)
                    if response.status_code >= 500:
                        raise GeminiProviderError("PROVIDER_UNAVAILABLE", True)
                    if not 200 <= response.status_code < 300:
                        raise GeminiProviderError("PROVIDER_REJECTED")
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if len(data) + len(chunk) > self.config.max_response_bytes:
                            raise GeminiProviderError("RESPONSE_TOO_LARGE")
                        data.extend(chunk)
        except httpx.TimeoutException:
            raise GeminiProviderError("PROVIDER_TIMEOUT", True) from None
        except httpx.HTTPError:
            raise GeminiProviderError("PROVIDER_UNAVAILABLE", True) from None
        if not data.strip():
            raise GeminiProviderError("EMPTY_RESPONSE")
        return data

    @staticmethod
    def _parse_envelope(
        data: bytes | bytearray,
    ) -> tuple[object, GeminiUsage | None, str | None]:
        usage = None
        try:
            body = _load_json(data)
            if not isinstance(body, dict):
                raise TypeError("invalid envelope")
            if body.get("usageMetadata") is not None:
                usage = GeminiUsage.model_validate(body["usageMetadata"])
            feedback = body.get("promptFeedback", {})
            if not isinstance(feedback, dict):
                raise TypeError("invalid feedback")
            block_reason = feedback.get("blockReason")
            if block_reason is not None and not isinstance(block_reason, str):
                raise TypeError("invalid block reason")
            if block_reason not in (None, "", "BLOCK_REASON_UNSPECIFIED"):
                raise GeminiProviderError("BLOCKED_RESPONSE", usage=usage)
            candidates = body.get("candidates")
            if candidates is None or candidates == []:
                raise GeminiProviderError("EMPTY_RESPONSE", usage=usage)
            if not isinstance(candidates, list) or len(candidates) != 1:
                raise ValueError("invalid candidates")
            candidate = candidates[0]
            if not isinstance(candidate, dict):
                raise TypeError("invalid candidate")
            finish = candidate.get("finishReason")
            if finish is not None and not isinstance(finish, str):
                raise TypeError("invalid finish reason")
            if finish in _BLOCKED_FINISH_REASONS:
                raise GeminiProviderError("BLOCKED_RESPONSE", usage=usage)
            if finish in ("MAX_TOKENS", "CONTINUATION"):
                raise GeminiProviderError("TRUNCATED_RESPONSE", usage=usage)
            if finish != "STOP":
                raise GeminiProviderError("INCOMPLETE_RESPONSE", usage=usage)
            if candidate.get("content") is None:
                raise GeminiProviderError("EMPTY_RESPONSE", usage=usage)
            content = _Content.model_validate(candidate["content"])
            text = "".join(part.text for part in content.parts if not part.thought)
            if not text.strip():
                raise GeminiProviderError("EMPTY_RESPONSE", usage=usage)
            structured = _load_json(text)
            version = body.get("modelVersion")
            if version is not None and (
                not isinstance(version, str)
                or not version
                or len(version) > 128
                or any(
                    char
                    not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
                    for char in version
                )
            ):
                raise ValueError("invalid model version")
        except (TypeError, ValueError, RecursionError):
            raise GeminiProviderError("MALFORMED_RESPONSE", usage=usage) from None
        return structured, usage, version

    @staticmethod
    def _parse_response(data: bytes | bytearray) -> GeminiResponse:
        structured, usage, version = GeminiProvider._parse_envelope(data)
        try:
            triage = ModelTriage.model_validate(structured, strict=True)
        except ValidationError:
            raise GeminiProviderError("SCHEMA_VALIDATION_ERROR", usage=usage) from None
        return GeminiResponse(triage=triage, usage=usage, model_version=version)
