from types import SimpleNamespace

import pytest
from google.genai import errors
from google.genai import types

from app.config import settings
import ingest.embeddings as embeddings
from ingest.embeddings import EMBEDDING_DIMENSIONS, embed_texts


class FakeModels:
    def __init__(self, vector_size: int = EMBEDDING_DIMENSIONS) -> None:
        self.vector_size = vector_size
        self.calls: list[tuple[str, list[types.Content], int]] = []

    def embed_content(
        self,
        *,
        model: str,
        contents: list[types.Content],
        config: types.EmbedContentConfig,
    ) -> SimpleNamespace:
        self.calls.append((model, contents, config.output_dimensionality))
        embeddings = [
            SimpleNamespace(values=[float(index)] * self.vector_size)
            for index in range(len(contents))
        ]
        return SimpleNamespace(embeddings=embeddings)


class FakeGoogleGenAI:
    def __init__(self, vector_size: int = EMBEDDING_DIMENSIONS) -> None:
        self.models = FakeModels(vector_size)


class RateLimitedModels(FakeModels):
    def __init__(self) -> None:
        super().__init__()
        self.rate_limit_once = True

    def embed_content(
        self,
        *,
        model: str,
        contents: list[types.Content],
        config: types.EmbedContentConfig,
    ) -> SimpleNamespace:
        if self.rate_limit_once:
            self.rate_limit_once = False
            raise errors.ClientError(
                429,
                {
                    "error": {
                        "details": [
                            {
                                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                                "retryDelay": "56s",
                            }
                        ]
                    }
                },
            )
        return super().embed_content(
            model=model,
            contents=contents,
            config=config,
        )


def test_batches_gemini_embedding_requests_and_preserves_input_order() -> None:
    client = FakeGoogleGenAI()

    embeddings = embed_texts(client, ["first", "second", "third"], batch_size=2)

    assert len(client.models.calls) == 2
    assert [len(call[1]) for call in client.models.calls] == [2, 1]
    assert all(call[2] == EMBEDDING_DIMENSIONS for call in client.models.calls)
    assert all(
        call[0] == settings.google_embedding_model for call in client.models.calls
    )
    assert len(embeddings) == 3
    assert [vector[0] for vector in embeddings] == [0.0, 1.0, 0.0]
    assert all(len(vector) == EMBEDDING_DIMENSIONS for vector in embeddings)
    assert client.models.calls[0][1][0].parts[0].text == "title: none | text: first"


def test_splits_batches_and_waits_for_safe_token_budget(monkeypatch) -> None:
    now = [0.0]
    sleeps = []
    monkeypatch.setattr(embeddings.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(
        embeddings.time,
        "sleep",
        lambda delay: (sleeps.append(delay), now.__setitem__(0, now[0] + delay)),
    )
    monkeypatch.setattr(
        embeddings,
        "_embedding_token_budget",
        embeddings._EmbeddingTokenBudget(),
    )
    client = FakeGoogleGenAI()

    embed_texts(
        client,
        ["first", "second", "third"],
        token_counts=[12_000, 13_000, 5_000],
    )

    assert [len(call[1]) for call in client.models.calls] == [1, 2]
    assert sleeps == [60.0]


def test_retries_rate_limited_batch_after_google_retry_delay(monkeypatch) -> None:
    sleeps = []
    monkeypatch.setattr(embeddings.time, "sleep", sleeps.append)
    monkeypatch.setattr(
        embeddings,
        "_embedding_token_budget",
        embeddings._EmbeddingTokenBudget(),
    )
    client = FakeGoogleGenAI()
    client.models = RateLimitedModels()

    embed_texts(client, ["first"])

    assert len(client.models.calls) == 1
    assert sleeps == [57.0]


def test_rejects_vectors_with_wrong_dimension() -> None:
    with pytest.raises(ValueError, match="expected 1536"):
        embed_texts(FakeGoogleGenAI(vector_size=3), ["text"])


def test_rejects_invalid_batch_size_and_empty_text() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        embed_texts(FakeGoogleGenAI(), ["text"], batch_size=0)

    with pytest.raises(ValueError, match="must not be empty"):
        embed_texts(FakeGoogleGenAI(), ["  "])
