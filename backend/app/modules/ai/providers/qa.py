"""Question-answering providers.

* ``GeminiQAProvider``: one bounded HTTPS call per step through the shared
  Gemini transport (timeouts, response-size cap, sanitized error codes).
* ``ResilientQAProvider``: bounded retries with exponential backoff and full
  jitter for retryable errors only, an overall deadline, and a per-process
  concurrency limit. Follows Google's guidance: retry 408/429/5xx, never 4xx.
* ``MockQAProvider``: exact fixture replay for tests. Marked ``mock``; the
  pipeline refuses it unless explicitly allowed.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Generic, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..config import GeminiConfig
from ..qa_prompts import ANSWER_SYSTEM, FOLLOW_UP_SYSTEM, UNDERSTAND_SYSTEM
from ..qa_schemas import (
    AnswerRequest,
    FollowUpRequest,
    ModelAnswer,
    ModelFollowUp,
    ModelQuestionUnderstanding,
    UnderstandingRequest,
)
from .base import ProviderError
from .gemini import GeminiProvider, GeminiProviderError, GeminiUsage
from .promptly import second_chance

logger = logging.getLogger("app.modules.ai.qa")
T = TypeVar("T")
# Codes raised here, in addition to the shared Gemini transport codes.
QA_PROVIDER_CODES: tuple[str, ...] = ("CONCURRENCY_LIMIT", "MOCK_FIXTURE_MISSING")


@dataclass(frozen=True)
class ProviderReply(Generic[T]):
    """A validated model output plus provider metadata for audit."""

    value: T
    usage: GeminiUsage | None = None
    model_version: str | None = None
    attempts: int = 1


class QAProvider(Protocol):
    provider: str
    model: str
    mock: bool

    def understand(
        self, request: UnderstandingRequest
    ) -> ProviderReply[ModelQuestionUnderstanding]: ...

    def answer(self, request: AnswerRequest) -> ProviderReply[ModelAnswer]: ...

    def complete(self, request: FollowUpRequest) -> ProviderReply[ModelFollowUp]: ...


class GeminiQAProvider:
    """One call per step, no retries here. Outputs are re-validated by the pipeline."""

    provider = "gemini"
    mock = False

    def __init__(self, config: GeminiConfig, transport: httpx.BaseTransport | None = None):
        self.model = config.model
        self._gemini = GeminiProvider(config, transport)

    def _call(self, request: BaseModel, system: str, output: type[BaseModel]) -> ProviderReply:
        data = self._gemini._generate(request, system, output.model_json_schema())
        structured, usage, version = self._gemini._parse_envelope(data)
        try:
            value = output.model_validate(structured, strict=True)
        except ValidationError:
            raise GeminiProviderError("SCHEMA_VALIDATION_ERROR", usage=usage) from None
        return ProviderReply(value=value, usage=usage, model_version=version)

    def understand(self, request: UnderstandingRequest) -> ProviderReply:
        return self._call(request, UNDERSTAND_SYSTEM, ModelQuestionUnderstanding)

    def answer(self, request: AnswerRequest) -> ProviderReply:
        return self._call(request, ANSWER_SYSTEM, ModelAnswer)

    def complete(self, request: FollowUpRequest) -> ProviderReply:
        return self._call(request, FOLLOW_UP_SYSTEM, ModelFollowUp)


class ResilientQAProvider:
    """Bounded retries, overall deadline and concurrency cap around a QA provider.

    The concurrency limit is per process. A fleet-wide limit (provider quota)
    must be enforced by the backend's rate limiter.
    """

    def __init__(
        self,
        inner: QAProvider,
        *,
        max_attempts: int = 3,
        base_delay: float = 0.5,
        max_delay: float = 4.0,
        deadline_seconds: float = 25.0,
        max_concurrency: int = 8,
        acquire_timeout: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable[[], float] = random.random,
        slow_after: float | None = None,
    ):
        if not 1 <= max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        if deadline_seconds <= 0 or max_concurrency < 1:
            raise ValueError("deadline and concurrency must be positive")
        self.inner = inner
        self.provider, self.model, self.mock = inner.provider, inner.model, inner.mock
        self.max_attempts = max_attempts
        self.base_delay, self.max_delay = base_delay, max_delay
        self.deadline_seconds = deadline_seconds
        self.acquire_timeout = acquire_timeout
        self._slots = threading.BoundedSemaphore(max_concurrency)
        self._sleep, self._clock, self._jitter = sleep, clock, jitter
        # After this many seconds the first request is sent a second time, and the first reply counts.
        self.slow_after = slow_after

    def understand(self, request: UnderstandingRequest) -> ProviderReply:
        return self._run("understand", lambda: self.inner.understand(request))

    def answer(self, request: AnswerRequest) -> ProviderReply:
        return self._run("answer", lambda: self.inner.answer(request))

    def complete(self, request: FollowUpRequest) -> ProviderReply:
        return self._run("complete", lambda: self.inner.complete(request))

    def _run(self, stage: str, call: Callable[[], ProviderReply]) -> ProviderReply:
        if not self._slots.acquire(timeout=self.acquire_timeout):
            logger.warning("qa.provider.saturated", extra={"qa": {"stage": stage}})
            raise ProviderError("CONCURRENCY_LIMIT", retryable=True)
        try:
            requests: list[str] = []

            def send() -> ProviderReply:
                requests.append(stage)
                return call()

            start = self._clock()
            while True:
                try:
                    reply = (second_chance(send, slow_after=self.slow_after, after_failure=False)
                             if not requests and self.slow_after else send())
                    return replace(reply, attempts=len(requests))
                except ProviderError as error:
                    # A request beside a slow one counts as well, so that one step never costs
                    # more requests than ``max_attempts``.
                    attempt = len(requests)
                    if not error.retryable or attempt >= self.max_attempts:
                        raise
                    delay = self._jitter() * min(
                        self.max_delay, self.base_delay * 2 ** (attempt - 1)
                    )
                    if self._clock() - start + delay > self.deadline_seconds:
                        logger.warning(
                            "qa.provider.deadline",
                            extra={"qa": {"stage": stage, "code": error.code, "attempt": attempt}},
                        )
                        raise
                    logger.info(
                        "qa.provider.retry",
                        extra={"qa": {"stage": stage, "code": error.code, "attempt": attempt}},
                    )
                    self._sleep(delay)
        finally:
            self._slots.release()


def create_gemini_qa_provider(
    config: GeminiConfig | None = None, transport: httpx.BaseTransport | None = None, **limits
) -> ResilientQAProvider:
    """Production factory: real Gemini behind retries and limits. Never falls back to mocks.

    Raises KeyError/ValidationError when GEMINI_API_KEY or GEMINI_MODEL is missing,
    so a misconfigured deployment fails at start-up instead of answering from fixtures.
    """
    config = config or GeminiConfig.from_env()
    if config.is_retired:
        raise ValueError("configured Gemini model is retired")
    return ResilientQAProvider(GeminiQAProvider(config, transport), **limits)


class MockQAProvider:
    """Exact synthetic fixture replay keyed by question text. Never a fallback."""

    provider = "fixture"
    model = "qa-fixture-v1"
    mock = True

    def __init__(
        self,
        understandings: dict[str, dict] | None = None,
        answers: dict[str, dict] | None = None,
    ):
        self._understand = {
            k: ModelQuestionUnderstanding.model_validate(v, strict=True)
            for k, v in (understandings or {}).items()
        }
        self._answers = {
            k: ModelAnswer.model_validate(v, strict=True) for k, v in (answers or {}).items()
        }
        self.answer_requests: list[AnswerRequest] = []

    def understand(self, request: UnderstandingRequest) -> ProviderReply:
        if request.question not in self._understand:
            raise ProviderError("MOCK_FIXTURE_MISSING")
        return ProviderReply(self._understand[request.question], model_version="fixture")

    def answer(self, request: AnswerRequest) -> ProviderReply:
        self.answer_requests.append(request)
        if request.question not in self._answers:
            raise ProviderError("MOCK_FIXTURE_MISSING")
        return ProviderReply(self._answers[request.question], model_version="fixture")

    def complete(self, request: FollowUpRequest) -> ProviderReply:
        raise ProviderError("MOCK_FIXTURE_MISSING")
