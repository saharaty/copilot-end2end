from __future__ import annotations

from collections.abc import Sequence

from openai import OpenAI

from app.config import settings


EMBEDDING_DIMENSIONS = 1536
DEFAULT_BATCH_SIZE = 100


def embed_texts(
    client: OpenAI,
    texts: Sequence[str],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[list[float]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if any(not text.strip() for text in texts):
        raise ValueError("Embedding inputs must not be empty")
    if settings.openai_embedding_dimensions != EMBEDDING_DIMENSIONS:
        raise ValueError(
            "OPENAI_EMBEDDING_DIMENSIONS must be 1536 to match the database vector"
        )

    embeddings: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        response = client.embeddings.create(
            model=settings.openai_embedding_model,
            input=batch,
            dimensions=EMBEDDING_DIMENSIONS,
        )
        data = sorted(response.data, key=lambda item: item.index)
        if [item.index for item in data] != list(range(len(batch))):
            raise ValueError("OpenAI returned an incomplete or invalid embedding batch")

        for item in data:
            if len(item.embedding) != EMBEDDING_DIMENSIONS:
                raise ValueError(
                    "OpenAI returned an embedding with "
                    f"{len(item.embedding)} dimensions; expected {EMBEDDING_DIMENSIONS}"
                )
            embeddings.append(item.embedding)

    return embeddings
