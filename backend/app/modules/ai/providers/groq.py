"""Groq as a backup for question answering, used only when Gemini is unavailable.

The backup receives the same prompts and the same approved evidence, and its output
passes the same validation, so it can never widen what may be said. It is used:

* only after a transient Gemini failure (rate limit, timeout, outage), never because
  Gemini abstained, refused or returned an invalid answer;
* only for questions in English, because its quality in Hausa, Yoruba, Igbo and
  Nigerian Pidgin has not been evaluated.

``model_version`` is recorded as ``groq/<model>`` so every audit shows who answered.
"""

from __future__ import annotations

import logging

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from ..language_prompts import SYSTEM as LANGUAGE_SYSTEM
from ..language_schemas import LanguageIdentification, LanguageProviderResponse
from ..qa_prompts import ANSWER_SYSTEM, FOLLOW_UP_SYSTEM, UNDERSTAND_SYSTEM
from ..qa_schemas import (
    AnswerRequest, FollowUpRequest, ModelAnswer, ModelFollowUp, ModelQuestionUnderstanding, UnderstandingRequest,
)
from ..schemas import Contract, TextInput
from .base import ProviderError
from .gemini import GeminiProviderError, GeminiUsage, _load_json
from .qa import ProviderReply, QAProvider

logger = logging.getLogger("app.modules.ai.qa")
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
# JSON Schema keywords outside Groq's documented strict subset. Dropping them loses
# nothing: every reply is validated against the full contract after parsing.
_UNSUPPORTED = frozenset({
    "default", "title", "format", "pattern", "minLength", "maxLength", "minItems", "maxItems",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "uniqueItems",
})


class GroqConfig(Contract):
    api_key: SecretStr
    model: str = Field(default="openai/gpt-oss-120b", pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
    timeout_seconds: float = Field(default=10, gt=0, le=60, allow_inf_nan=False)
    max_output_tokens: int = Field(default=2048, ge=256, le=8192)
    max_response_bytes: int = Field(default=131072, ge=1024, le=1048576)


def strict_schema(node):
    """Rewrite a Pydantic schema for strict mode: closed objects, every field required."""
    if isinstance(node, list):
        return [strict_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {}
    for key, value in node.items():
        if key in ("properties", "$defs"):  # keys here are names, not schema keywords
            result[key] = {name: strict_schema(child) for name, child in value.items()}
        elif key not in _UNSUPPORTED:
            result[key] = strict_schema(value)
    if "properties" in result:
        result["required"] = list(result["properties"])
        result["additionalProperties"] = False
    return result


class GroqProvider:
    """One bounded request per step; only fixed error codes leave this boundary."""

    provider = "groq"
    mock = False

    def __init__(self, config: GroqConfig, transport: httpx.BaseTransport | None = None):
        self.config, self.model, self.transport = config, config.model, transport

    def understand(self, request: UnderstandingRequest) -> ProviderReply:
        return self._call(request, UNDERSTAND_SYSTEM, ModelQuestionUnderstanding)

    def answer(self, request: AnswerRequest) -> ProviderReply:
        return self._call(request, ANSWER_SYSTEM, ModelAnswer)

    def complete(self, request: FollowUpRequest) -> ProviderReply:
        return self._call(request, FOLLOW_UP_SYSTEM, ModelFollowUp)

    def identify(self, request: TextInput) -> LanguageProviderResponse:
        reply = self._call(request, LANGUAGE_SYSTEM, LanguageIdentification)
        return LanguageProviderResponse(language=reply.value, usage=reply.usage,
                                        model_version=reply.model_version)

    def _call(self, request: BaseModel, system: str, output: type[BaseModel]) -> ProviderReply:
        data = self._post({
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": request.model_dump_json()}],
            "temperature": 0,
            "reasoning_effort": "low",
            "max_completion_tokens": self.config.max_output_tokens,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": output.__name__, "strict": True,
                "schema": strict_schema(output.model_json_schema())}},
        })
        try:
            body = _load_json(data)
            [choice] = body["choices"]
            reason, message = choice["finish_reason"], choice["message"]
            counts = body.get("usage") or {}
            usage = GeminiUsage.model_validate({
                "promptTokenCount": counts.get("prompt_tokens"),
                "candidatesTokenCount": counts.get("completion_tokens"),
                "totalTokenCount": counts.get("total_tokens")})
            if reason == "length":
                raise GeminiProviderError("TRUNCATED_RESPONSE", usage=usage)
            if message.get("refusal"):
                raise GeminiProviderError("BLOCKED_RESPONSE", usage=usage)
            if reason != "stop":
                raise GeminiProviderError("INCOMPLETE_RESPONSE", usage=usage)
            if not (message.get("content") or "").strip():
                raise GeminiProviderError("EMPTY_RESPONSE", usage=usage)
            structured = _load_json(message["content"])
        except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
            raise GeminiProviderError("MALFORMED_RESPONSE") from None
        try:
            value = output.model_validate(structured, strict=True)
        except ValidationError:
            raise GeminiProviderError("SCHEMA_VALIDATION_ERROR", usage=usage) from None
        return ProviderReply(value=value, usage=usage, model_version=f"groq/{self.model}")

    def _post(self, payload: dict) -> bytearray:
        data = bytearray()
        try:
            with httpx.Client(transport=self.transport, timeout=self.config.timeout_seconds,
                              follow_redirects=False, trust_env=False) as client:
                headers = {"Authorization": f"Bearer {self.config.api_key.get_secret_value()}"}
                with client.stream("POST", ENDPOINT, headers=headers, json=payload) as response:
                    if response.status_code == 429:
                        raise GeminiProviderError("RATE_LIMIT", True)
                    if response.status_code == 408:
                        raise GeminiProviderError("PROVIDER_TIMEOUT", True)
                    if response.status_code >= 498:
                        raise GeminiProviderError("PROVIDER_UNAVAILABLE", True)
                    if not 200 <= response.status_code < 300:
                        raise GeminiProviderError("PROVIDER_REJECTED")
                    for chunk in response.iter_bytes():
                        if len(data) + len(chunk) > self.config.max_response_bytes:
                            raise GeminiProviderError("RESPONSE_TOO_LARGE")
                        data.extend(chunk)
        except httpx.TimeoutException:
            raise GeminiProviderError("PROVIDER_TIMEOUT", True) from None
        except httpx.HTTPError:
            raise GeminiProviderError("PROVIDER_UNAVAILABLE", True) from None
        return data


def _with_backup(stage: str, primary, backup):
    """Run ``primary``; on a transient failure try ``backup`` once.

    When both fail the caller sees the primary's error, as it would without a backup.
    """
    try:
        return primary()
    except ProviderError as error:
        if not error.retryable:
            raise
        try:
            reply = backup()
        except ProviderError as failure:
            logger.warning("qa.backup.failed", extra={"qa": {
                "stage": stage, "code": error.code, "backup_code": failure.code}})
            raise error from None
        if reply is None:
            raise
        logger.info("qa.backup.used", extra={"qa": {"stage": stage, "code": error.code}})
        return reply


class BackupQAProvider:
    """Gemini first; the backup covers transient failures on English questions."""

    def __init__(self, primary: QAProvider, backup: QAProvider):
        self.primary, self.backup = primary, backup
        self.provider, self.model = primary.provider, primary.model
        self.mock = primary.mock or backup.mock

    def _run(self, step: str, request):
        call = getattr(self.primary, step)
        if request.language != "en":
            return call(request)
        return _with_backup(step, lambda: call(request), lambda: getattr(self.backup, step)(request))

    def understand(self, request: UnderstandingRequest) -> ProviderReply:
        return self._run("understand", request)

    def answer(self, request: AnswerRequest) -> ProviderReply:
        return self._run("answer", request)

    def complete(self, request: FollowUpRequest) -> ProviderReply:
        return self._run("complete", request)


class BackupLanguageProvider:
    """The backup may confirm English only. Anything else asks the citizen to choose."""

    def __init__(self, primary, backup):
        self.primary, self.backup = primary, backup
        self.provider, self.model = primary.provider, primary.model
        self.mock = primary.mock or backup.mock

    def identify(self, request: TextInput) -> LanguageProviderResponse:
        def english_only():
            reply = self.backup.identify(request)
            return reply if reply.language.languages == ["en"] else None

        return _with_backup("language", lambda: self.primary.identify(request), english_only)
