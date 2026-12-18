from __future__ import annotations

import json
import math

import httpx
import pytest

from app.core.config import Settings
from app.services.embeddings import (
    EmbeddingError,
    HttpEmbeddingProvider,
    build_embedding_provider,
    embed_texts,
    embedding_configured,
)


def _provider(handler, **overrides):
    values = dict(
        url="https://embed.example.com/v1/embeddings",
        api_key="embed-key",
        model="BAAI/bge-m3",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    values.update(overrides)
    return HttpEmbeddingProvider(**values)


def test_openai_style_payload_and_order():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={
            "data": [
                {"index": 1, "embedding": [0.4, 0.5, 0.6, 0.7]},
                {"index": 0, "embedding": [0.1, 0.2, 0.3, 0.4]},
            ]
        })

    provider = _provider(handler)
    vectors = provider.embed(["first", "second"])
    assert [vector[0] for vector in vectors] == [0.1, 0.4]
    request = seen[0]
    assert request.headers["authorization"] == "Bearer embed-key"
    assert json.loads(request.content) == {"model": "BAAI/bge-m3", "input": ["first", "second"]}


def test_huggingface_style_batch():
    def handler(request):
        assert json.loads(request.content)["inputs"] == ["one", "two"]
        return httpx.Response(200, json=[[0.1, 0.2, 0.3, 0.4], [0.5, 0.6, 0.7, 0.8]])

    provider = _provider(handler, style="huggingface")
    assert provider.embed(["one", "two"])[1] == [0.5, 0.6, 0.7, 0.8]


def test_embedding_errors_are_typed_and_do_not_echo_key():
    def handler(request):
        return httpx.Response(403, json={"error": "forbidden"})

    provider = _provider(handler)
    with pytest.raises(EmbeddingError) as error:
        provider.embed(["text"])
    assert error.value.code == "EMBEDDING_FORBIDDEN"
    assert "embed-key" not in str(error.value)


def test_dimension_mismatch_is_rejected():
    def handler(request):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]})

    with pytest.raises(EmbeddingError) as error:
        _provider(handler).embed(["text"])
    assert error.value.code == "EMBEDDING_DIMENSION_MISMATCH"


def test_timeout_maps_to_typed_error():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(EmbeddingError) as error:
        _provider(handler).embed(["text"])
    assert error.value.code == "EMBEDDING_TIMEOUT"


def test_batching_preserves_order():
    calls = []

    class Provider:
        model = "m"
        version = "v"
        dimensions = 2

        def embed(self, texts):
            calls.append(list(texts))
            return [[float(i), 1.0] for i, _ in enumerate(texts)]

    vectors = embed_texts(Provider(), ["a", "b", "c"], batch_size=2)
    assert calls == [["a", "b"], ["c"]]
    assert len(vectors) == 3


def test_embedding_configuration_requires_all_fields():
    settings = Settings(
        app_env="test", enable_dev_auth=True, jwt_dev_secret="x",
        embedding_enabled=True, embedding_api_url="https://embed.example.com",
        embedding_api_key="key", embedding_dimensions=64,
    )
    assert embedding_configured(settings) is True
    assert embedding_configured(settings.model_copy(update={"embedding_api_key": ""})) is False


def test_gemini_sends_one_request_per_text_and_uses_the_app_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"embeddings": [{"values": [1, 0, 0, 0]}, {"values": [0, 1, 0, 0]}]})

    assert _provider(handler, style="gemini", model="gemini-embedding-2").embed(["a", "b"])[1] == [0, 1, 0, 0]
    assert seen[0].headers["x-goog-api-key"] == "embed-key" and "authorization" not in seen[0].headers
    sent = json.loads(seen[0].content)["requests"]
    assert [item["content"]["parts"][0]["text"] for item in sent] == ["a", "b"]
    assert sent[0]["model"] == "models/gemini-embedding-2" and sent[0]["outputDimensionality"] == 4

    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", embedding_enabled=True,
                        gemini_api_key="app-key", embedding_api_key="", embedding_api_url="")
    assert embedding_configured(settings)
    provider = build_embedding_provider(settings)
    assert provider.url.endswith("/gemini-embedding-2:batchEmbedContents") and provider._api_key == "app-key"
    assert not embedding_configured(settings.model_copy(update={"gemini_api_key": ""}))
