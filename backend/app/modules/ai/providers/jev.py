"""TypeSafe System One (Jev) HTTP provider with typed, sanitised failures.

Status handling follows https://docs.typesafe.ai/api/errors (checked 2026-11-18):
400 request rule / ``max_tokens_exceeded``, 401 bad key, 413 body > 32 MiB,
415 bad encoding, 422 validation, 429 rate limit, 529 overloaded. 403/404/5xx
are taken from the SDK's exception classes. Error bodies, API keys and
evidence text are never placed in exception messages or logs.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import warnings
from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

import httpx
from pydantic import ValidationError

from ..config import JEVConfig
from ..jev_schemas import (
    JEVChoiceAnswer,
    JEVChoiceQuestion,
    JEVNoulAnswer,
    JEVNoulQuestion,
    JEVScoreAnswer,
    JEVScoreQuestion,
    JEVSystemOneRequest,
    JEVSystemOneResponse,
    JEVUsage,
)
from .base import ProviderError

logger = logging.getLogger(__name__)

MODEL_ALIASES = frozenset({"jev-latest", "jev-preview"})
REQUEST_ID_HEADER = "x-typesafe-request-id"

# List prices quoted from https://typesafe.ai/pricing (input billable; output free).
INPUT_PRICE_USD_PER_MTOK = 0.042
OUTPUT_PRICE_USD_PER_MTOK = 0.0


def estimated_cost_usd(
    usage: JEVUsage,
    *,
    input_price_usd_per_mtok: float = INPUT_PRICE_USD_PER_MTOK,
    output_price_usd_per_mtok: float = OUTPUT_PRICE_USD_PER_MTOK,
) -> float:
    """Estimated API cost for a System One response, from provider-reported tokens."""
    return (
        usage.input_tokens / 1_000_000 * input_price_usd_per_mtok
        + usage.output_tokens / 1_000_000 * output_price_usd_per_mtok
    )


# status -> (code, retryable)
_STATUS_ERRORS: dict[int, tuple[str, bool]] = {
    400: ("BAD_REQUEST", False),
    401: ("AUTHENTICATION_FAILED", False),
    403: ("PERMISSION_DENIED", False),
    404: ("ENDPOINT_NOT_FOUND", False),
    413: ("REQUEST_TOO_LARGE", False),
    415: ("UNSUPPORTED_ENCODING", False),
    422: ("REQUEST_REJECTED", False),
    429: ("RATE_LIMITED", True),
    500: ("SERVER_ERROR", True),
    502: ("SERVER_ERROR", True),
    503: ("SERVER_ERROR", True),
    504: ("SERVER_ERROR", True),
    529: ("OVERLOADED", True),
}


class JEVProviderError(ProviderError):
    """Sanitised failure from the System One provider."""

    def __init__(
        self,
        code: str,
        retryable: bool = False,
        *,
        status: int | None = None,
        request_id: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(code, retryable)
        self.status = status
        self.request_id = request_id
        self.retry_after = retry_after


@runtime_checkable
class JEVSystemOneProvider(Protocol):
    provider: str
    model: str
    mock: bool

    def evaluate(self, request: JEVSystemOneRequest) -> JEVSystemOneResponse: ...


def validate_answers(request: JEVSystemOneRequest, response: JEVSystemOneResponse) -> None:
    """Every question answered exactly once, with the matching type, inside its criteria."""
    if set(response.answers) != set(request.questions):
        raise JEVProviderError("ANSWER_SET_MISMATCH")
    for name, question in request.questions.items():
        answer = response.answers[name]
        if isinstance(question, JEVChoiceQuestion):
            if not isinstance(answer, JEVChoiceAnswer):
                raise JEVProviderError("ANSWER_TYPE_MISMATCH")
            if answer.choice not in question.criteria or not set(answer.probabilities) <= set(
                question.criteria
            ):
                raise JEVProviderError("ANSWER_OUTSIDE_CRITERIA")
        elif isinstance(question, JEVNoulQuestion):
            if not isinstance(answer, JEVNoulAnswer):
                raise JEVProviderError("ANSWER_TYPE_MISMATCH")
        elif isinstance(question, JEVScoreQuestion):
            if not isinstance(answer, JEVScoreAnswer):
                raise JEVProviderError("ANSWER_TYPE_MISMATCH")
            levels = {str(level) for level in range(len(question.criteria))}
            if not set(answer.probabilities) <= levels:
                raise JEVProviderError("ANSWER_OUTSIDE_CRITERIA")


# Every code JEVProviderError can carry (registry for citizen messages).
JEV_ERROR_CODES: tuple[str, ...] = tuple(sorted({
    *(code for code, _ in _STATUS_ERRORS.values()),
    "ANSWER_OUTSIDE_CRITERIA",
    "ANSWER_SET_MISMATCH",
    "ANSWER_TYPE_MISMATCH",
    "CONCURRENCY_LIMIT",
    "CONTEXT_LENGTH_EXCEEDED",
    "DISABLED",
    "HTTP_ERROR",
    "INVALID_RESPONSE",
    "MISSING_CREDENTIALS",
    "MODEL_MISMATCH",
    "NETWORK_ERROR",
    "PROVIDER_UNAVAILABLE",
    "RESPONSE_TOO_LARGE",
    "SERVER_ERROR",
    "TIMEOUT",
    "UNSUPPORTED_MODEL",
}))


def _error_for_status(response: httpx.Response, request_id: str | None) -> JEVProviderError:
    code, retryable = _STATUS_ERRORS.get(
        response.status_code,
        ("SERVER_ERROR", True) if response.status_code >= 500 else ("HTTP_ERROR", False),
    )
    if response.status_code in {400, 422}:
        detail = _safe_detail(response)
        if response.status_code == 400 and "max_tokens_exceeded" in json.dumps(detail):
            code = "CONTEXT_LENGTH_EXCEEDED"
        elif response.status_code == 422 and _validation_error_on_field(detail, "model"):
            # Not documented explicitly by the vendor; inferred from the 422 schema.
            code = "UNSUPPORTED_MODEL"
    return JEVProviderError(
        code,
        retryable,
        status=response.status_code,
        request_id=request_id,
        retry_after=_retry_after_seconds(response) if retryable else None,
    )


def _safe_detail(response: httpx.Response) -> Any:
    if len(response.content) > 16384:
        return None
    try:
        return response.json().get("detail")
    except (ValueError, AttributeError):
        return None


def _validation_error_on_field(detail: Any, field: str) -> bool:
    if not isinstance(detail, list):
        return False
    return any(isinstance(item, dict) and field in (item.get("loc") or []) for item in detail)


def _retry_after_seconds(response: httpx.Response) -> float | None:
    raw_ms = response.headers.get("retry-after-ms")
    raw = response.headers.get("retry-after")
    try:
        if raw_ms is not None:
            return max(float(raw_ms) / 1000.0, 0.0)
        if raw is not None:
            return max(float(raw), 0.0)
    except ValueError:
        return None  # HTTP-date form: fall back to exponential backoff
    return None


class JEVProvider:
    """Live HTTP client for ``POST /v1/systemone``. Never produces mock output."""

    provider: str = "jev"
    mock: bool = False

    def __init__(
        self,
        config: JEVConfig,
        client: httpx.Client | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.model = config.model
        self._sleep = sleep
        self._slots = threading.BoundedSemaphore(config.max_concurrency)
        if self.model in MODEL_ALIASES:
            warnings.warn(
                f"JEV model '{self.model}' is a moving alias; pin a versioned model such as "
                "'jev-1.14.0' so tuned thresholds remain reproducible.",
                UserWarning,
                stacklevel=2,
            )
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(config.timeout_seconds, connect=min(config.timeout_seconds, 3.0)),
            follow_redirects=False,
        )

    def evaluate(self, request: JEVSystemOneRequest) -> JEVSystemOneResponse:
        if not self.config.enabled:
            raise JEVProviderError("DISABLED")
        if not self.config.has_credentials:
            raise JEVProviderError("MISSING_CREDENTIALS")
        if not self._slots.acquire(timeout=self.config.acquire_timeout_seconds):
            logger.warning("JEV provider saturated", extra={"jev": {"code": "CONCURRENCY_LIMIT"}})
            raise JEVProviderError("CONCURRENCY_LIMIT", retryable=True)
        try:
            return self._evaluate(request)
        finally:
            self._slots.release()

    def _evaluate(self, request: JEVSystemOneRequest) -> JEVSystemOneResponse:
        headers = {
            "Authorization": f"Bearer {self.config.api_key.get_secret_value().strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = request.to_payload()
        if len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) > self.config.max_request_bytes:
            raise JEVProviderError("REQUEST_TOO_LARGE")

        for attempt in range(self.config.max_retries + 1):
            delay: float | None = None
            try:
                response = self._client.post(
                    self.config.endpoint,
                    headers=headers,
                    json=payload,
                    timeout=self.config.timeout_seconds,
                )
                return self._parse(request, response)
            except JEVProviderError as error:
                if not error.retryable or attempt >= self.config.max_retries:
                    raise
                delay = error.retry_after
            except httpx.TimeoutException:
                if attempt >= self.config.max_retries:
                    raise JEVProviderError("TIMEOUT", retryable=True) from None
            except httpx.TransportError:
                if attempt >= self.config.max_retries:
                    raise JEVProviderError("NETWORK_ERROR", retryable=True) from None
            backoff = min(0.1 * (2**attempt), 0.5)
            wait = backoff if delay is None else delay
            self._sleep(min(wait, self.config.max_retry_after_seconds))

        raise JEVProviderError("PROVIDER_UNAVAILABLE")  # pragma: no cover - loop always exits

    def _parse(self, request: JEVSystemOneRequest, response: httpx.Response) -> JEVSystemOneResponse:
        request_id = response.headers.get(REQUEST_ID_HEADER)
        request_id = request_id[:128] if request_id else None

        if response.status_code != 200:
            error = _error_for_status(response, request_id)
            logger.warning(
                "JEV request failed: code=%s status=%s request_id=%s",
                error.code, response.status_code, request_id,
            )
            raise error

        declared = response.headers.get("content-length")
        if (declared and declared.isdigit() and int(declared) > self.config.max_response_bytes) or len(
            response.content
        ) > self.config.max_response_bytes:
            raise JEVProviderError("RESPONSE_TOO_LARGE", request_id=request_id)

        try:
            parsed = JEVSystemOneResponse.model_validate(response.json())
        except (ValueError, ValidationError):
            raise JEVProviderError("INVALID_RESPONSE", request_id=request_id) from None

        if request.model not in MODEL_ALIASES and parsed.model != request.model:
            raise JEVProviderError("MODEL_MISMATCH", request_id=request_id)
        try:
            validate_answers(request, parsed)
        except JEVProviderError as error:
            raise JEVProviderError(error.code, request_id=request_id) from None
        return parsed.model_copy(update={"request_id": request_id})


def create_jev_provider(
    config: JEVConfig, client: httpx.Client | None = None
) -> JEVProvider | None:
    """Return a live provider only when JEV is enabled and has credentials."""
    return JEVProvider(config, client) if config.is_usable else None


class MockJEVProvider:
    """Deterministic offline test double. Its outputs are always labelled ``mock``.

    Construct it explicitly in tests and evaluations; configuration never selects it.
    """

    provider: str = "jev"

    def __init__(
        self,
        fixtures: dict[str, JEVSystemOneResponse] | None = None,
        default_response: JEVSystemOneResponse | None = None,
        model: str = "jev-mock",
    ) -> None:
        self.fixtures = fixtures or {}
        self.default_response = default_response
        self.model = model
        self.mock: bool = True
        self.recorded_requests: list[JEVSystemOneRequest] = []

    def evaluate(self, request: JEVSystemOneRequest) -> JEVSystemOneResponse:
        self.recorded_requests.append(request)
        state_key = (
            request.state
            if isinstance(request.state, str)
            else json.dumps(request.state, ensure_ascii=False, sort_keys=True)
        )
        if state_key in self.fixtures:
            return self.fixtures[state_key]
        for key, value in self.fixtures.items():
            if key in state_key:
                return value
        if self.default_response is not None:
            return self.default_response
        return self._uncertain(request)

    def _uncertain(self, request: JEVSystemOneRequest) -> JEVSystemOneResponse:
        """Spec-shaped, deliberately uncertain answers that always route to review."""
        answers: dict[str, Any] = {}
        for name, question in request.questions.items():
            if isinstance(question, JEVChoiceQuestion):
                options = list(question.criteria)
                share = 1.0 / len(options)
                fallback = next(
                    (opt for opt in ("INSUFFICIENT_EVIDENCE", "NONE") if opt in options), options[0]
                )
                answers[name] = JEVChoiceAnswer(
                    choice=fallback,
                    confidence=0.0,
                    probabilities={opt: share for opt in options},
                )
            elif isinstance(question, JEVNoulQuestion):
                answers[name] = JEVNoulAnswer(noul=0.5)
            else:
                levels = [str(i) for i in range(len(question.criteria))]
                answers[name] = JEVScoreAnswer(
                    score=0.0,
                    confidence=1.0,
                    legend=dict(zip(levels, question.criteria, strict=True)),
                    probabilities={lvl: (1.0 if lvl == "0" else 0.0) for lvl in levels},
                )
        return JEVSystemOneResponse(
            model=self.model,
            answers=answers,
            usage=JEVUsage(input_tokens=0, output_tokens=0),
        )
