"""Hosted embedding API client for retrieval v2.

The API key and document text never appear in logs or error details. Query-time
failures are typed so the QA endpoint can fall back to PostgreSQL full-text
search instead of taking the whole answer path down.
"""

from __future__ import annotations

import logging
import math
from typing import Protocol, Sequence

import httpx

from app.core.config import Settings
from app.core.metrics import EMBEDDING_QUERY

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    def __init__(self, code: str, message: str = "Embedding service unavailable"):
        super().__init__(message)
        self.code = code


class EmbeddingProvider(Protocol):
    model: str
    version: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class HttpEmbeddingProvider:
    """Calls a hosted embeddings endpoint; supports OpenAI and HF-style payloads."""

    def __init__(
        self,
        *,
        url: str,
        api_key: str,
        model: str,
        dimensions: int,
        version: str = "bge-m3-v1",
        style: str = "openai",
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not url.lower().startswith("https://"):
            raise EmbeddingError("EMBEDDING_NOT_CONFIGURED", "Embedding URL must use HTTPS")
        if not api_key.strip():
            raise EmbeddingError("EMBEDDING_NOT_CONFIGURED", "Embedding API key is missing")
        if style not in ("openai", "huggingface"):
            raise EmbeddingError("EMBEDDING_NOT_CONFIGURED", "Unsupported embedding API style")
        self.url = url
        self._api_key = api_key.strip()
        self.model = model
        self.version = version
        self.dimensions = dimensions
        self.style = style
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def _payload(self, texts: list[str]) -> dict:
        if self.style == "openai":
            return {"model": self.model, "input": texts}
        return {"inputs": texts, "normalize": True}

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        values = [str(text) for text in texts]
        if not values:
            return []
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                transport=self.transport,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    self.url,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=self._payload(values),
                )
        except httpx.TimeoutException as exc:
            raise EmbeddingError("EMBEDDING_TIMEOUT", "Embedding service timed out") from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError("EMBEDDING_UNAVAILABLE", "Embedding service is unavailable") from exc

        if response.status_code in (401, 403):
            raise EmbeddingError("EMBEDDING_FORBIDDEN", "Embedding provider rejected the key or model")
        if response.status_code == 429:
            raise EmbeddingError("EMBEDDING_RATE_LIMITED", "Embedding provider is rate-limited")
        if response.status_code >= 400:
            raise EmbeddingError("EMBEDDING_UNAVAILABLE", f"Embedding provider returned {response.status_code}")

        try:
            body = response.json()
        except ValueError as exc:
            raise EmbeddingError("EMBEDDING_INVALID_RESPONSE", "Embedding provider returned invalid JSON") from exc

        vectors = self._vectors(body)
        if len(vectors) != len(values):
            raise EmbeddingError("EMBEDDING_INVALID_RESPONSE", "Embedding count does not match input count")
        result: list[list[float]] = []
        for vector in vectors:
            if not isinstance(vector, list) or len(vector) != self.dimensions:
                raise EmbeddingError(
                    "EMBEDDING_DIMENSION_MISMATCH",
                    f"Expected {self.dimensions}-dimensional embedding",
                )
            try:
                floats = [float(item) for item in vector]
            except (TypeError, ValueError) as exc:
                raise EmbeddingError("EMBEDDING_INVALID_RESPONSE", "Embedding contains non-numeric values") from exc
            if not all(math.isfinite(item) for item in floats):
                raise EmbeddingError("EMBEDDING_INVALID_RESPONSE", "Embedding contains a non-finite value")
            result.append(floats)
        return result

    def _vectors(self, body: object) -> list[list[float]]:
        if self.style == "openai":
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list):
                raise EmbeddingError("EMBEDDING_INVALID_RESPONSE", "Missing data array")
            ordered = sorted(data, key=lambda item: item.get("index", 0) if isinstance(item, dict) else 0)
            return [item.get("embedding") for item in ordered if isinstance(item, dict)]
        if isinstance(body, list):
            if body and isinstance(body[0], (int, float)):
                return [body]  # one input, one vector
            if body and isinstance(body[0], dict):
                return [item.get("embedding", []) for item in body]
            return body
        raise EmbeddingError("EMBEDDING_INVALID_RESPONSE", "Unexpected embedding response shape")


def embedding_configured(settings: Settings) -> bool:
    return bool(
        settings.embedding_enabled
        and settings.embedding_api_url.strip()
        and settings.embedding_api_key.strip()
    )


def build_embedding_provider(settings: Settings) -> HttpEmbeddingProvider:
    return HttpEmbeddingProvider(
        url=settings.embedding_api_url.strip(),
        api_key=settings.embedding_api_key,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        version=settings.embedding_version,
        style=settings.embedding_api_style,
        timeout_seconds=settings.embedding_timeout_seconds,
    )


def embed_texts(
    provider: EmbeddingProvider,
    texts: Sequence[str],
    *,
    batch_size: int = 32,
) -> list[list[float]]:
    """Batch texts while preserving input order."""
    values = list(texts)
    batch = max(1, min(int(batch_size), 256))
    result: list[list[float]] = []
    for start in range(0, len(values), batch):
        result.extend(provider.embed(values[start:start + batch]))
    return result


def embed_query(settings: Settings, text: str) -> list[float] | None:
    """Best-effort query embedding; return None when not configured/unavailable."""
    if not embedding_configured(settings):
        EMBEDDING_QUERY.labels(status="not_configured").inc()
        return None
    try:
        provider = build_embedding_provider(settings)
        vectors = provider.embed([text])
    except EmbeddingError as exc:
        EMBEDDING_QUERY.labels(status=exc.code).inc()
        logger.warning("embedding.query.failed", extra={"embedding": {"code": exc.code}})
        return None
    except Exception as exc:  # noqa: BLE001 - fallback must be safe
        EMBEDDING_QUERY.labels(status="unexpected").inc()
        logger.warning(
            "embedding.query.failed", extra={"embedding": {"code": "UNEXPECTED", "type": type(exc).__name__}}
        )
        return None
    EMBEDDING_QUERY.labels(status="ok").inc()
    return vectors[0] if vectors else None
