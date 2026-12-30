from types import SimpleNamespace

import pytest

from ingest.embeddings import EMBEDDING_DIMENSIONS, embed_texts


class FakeEmbeddings:
    def __init__(self, vector_size: int = EMBEDDING_DIMENSIONS) -> None:
        self.vector_size = vector_size
        self.calls: list[tuple[str, list[str], int]] = []

    def create(
        self,
        *,
        model: str,
        input: list[str],
        dimensions: int,
    ) -> SimpleNamespace:
        self.calls.append((model, input, dimensions))
        data = [
            SimpleNamespace(
                index=index,
                embedding=[float(index)] * self.vector_size,
            )
            for index in reversed(range(len(input)))
        ]
        return SimpleNamespace(data=data)


class FakeOpenAI:
    def __init__(self, vector_size: int = EMBEDDING_DIMENSIONS) -> None:
        self.embeddings = FakeEmbeddings(vector_size)


def test_batches_embedding_requests_and_sorts_response_indices() -> None:
    client = FakeOpenAI()

    embeddings = embed_texts(client, ["first", "second", "third"], batch_size=2)

    assert len(client.embeddings.calls) == 2
    assert [len(call[1]) for call in client.embeddings.calls] == [2, 1]
    assert all(call[2] == EMBEDDING_DIMENSIONS for call in client.embeddings.calls)
    assert len(embeddings) == 3
    assert [vector[0] for vector in embeddings] == [0.0, 1.0, 0.0]
    assert all(len(vector) == EMBEDDING_DIMENSIONS for vector in embeddings)


def test_rejects_vectors_with_wrong_dimension() -> None:
    with pytest.raises(ValueError, match="expected 1536"):
        embed_texts(FakeOpenAI(vector_size=3), ["text"])


def test_rejects_invalid_batch_size_and_empty_text() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        embed_texts(FakeOpenAI(), ["text"], batch_size=0)

    with pytest.raises(ValueError, match="must not be empty"):
        embed_texts(FakeOpenAI(), ["  "])
