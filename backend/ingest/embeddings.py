from __future__ import annotations

from collections import deque
from collections.abc import Sequence
import math
import re
import time

from google import genai
from google.genai import errors
from google.genai import types

from app.config import settings


EMBEDDING_DIMENSIONS = 1536
DEFAULT_BATCH_SIZE = 100
SAFE_EMBEDDING_TOKENS_PER_MINUTE = 24_000
EMBEDDING_TOKEN_WINDOW_SECONDS = 60.0
MAX_RATE_LIMIT_RETRIES = 3
DEFAULT_RETRY_DELAY_SECONDS = 60.0
_TEXT_PREFIX = "title: none | text: "


class _EmbeddingTokenBudget:
    def __init__(self) -> None:
        self._requests: deque[tuple[float, int]] = deque()

    def wait_for_capacity(self, token_count: int) -> None:
        if token_count > SAFE_EMBEDDING_TOKENS_PER_MINUTE:
            raise ValueError(
                "Embedding request exceeds the safe per-minute token budget"
            )

        while True:
            now = time.monotonic()
            while (
                self._requests
                and now - self._requests[0][0] >= EMBEDDING_TOKEN_WINDOW_SECONDS
            ):
                self._requests.popleft()

            used_tokens = sum(tokens for _, tokens in self._requests)
            if used_tokens + token_count <= SAFE_EMBEDDING_TOKENS_PER_MINUTE:
                self._requests.append((now, token_count))
                return

            oldest_request = self._requests[0][0]
            delay = EMBEDDING_TOKEN_WINDOW_SECONDS - (now - oldest_request)
            time.sleep(max(delay, 0.0))


_embedding_token_budget = _EmbeddingTokenBudget()


def _estimate_tokens(text: str, supplied_count: int | None) -> int:
    # Keep a buffer for differences between the chunking and embedding tokenizers.
    character_estimate = math.ceil(len(text) / 3)
    return max(1, character_estimate, supplied_count or 0)


def _retry_delay_seconds(error: errors.ClientError) -> float:
    details = error.details
    if isinstance(details, dict):
        error_details = details.get("error")
        if isinstance(error_details, dict):
            retry_details = error_details.get("details")
            if isinstance(retry_details, list):
                for retry_info in retry_details:
                    if not isinstance(retry_info, dict):
                        continue
                    retry_delay = retry_info.get("retryDelay")
                    if isinstance(retry_delay, str):
                        match = re.fullmatch(r"(\d+(?:\.\d+)?)s", retry_delay)
                        if match:
                            return float(match.group(1)) + 1.0
    return DEFAULT_RETRY_DELAY_SECONDS


def embed_texts(
    client: genai.Client,
    texts: Sequence[str],
    batch_size: int = DEFAULT_BATCH_SIZE,
    *,
    token_counts: Sequence[int] | None = None,
) -> list[list[float]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if any(not text.strip() for text in texts):
        raise ValueError("Embedding inputs must not be empty")
    if token_counts is not None and len(token_counts) != len(texts):
        raise ValueError("token_counts must match the number of embedding inputs")
    if token_counts is not None and any(count <= 0 for count in token_counts):
        raise ValueError("token_counts must be positive")
    if settings.google_embedding_dimensions != EMBEDDING_DIMENSIONS:
        raise ValueError(
            "GOOGLE_EMBEDDING_DIMENSIONS must be 1536 to match the database vector"
        )

    embeddings: list[list[float]] = []
    batch: list[str] = []
    batch_tokens = 0

    def embed_batch(batch_texts: list[str], estimated_tokens: int) -> list[list[float]]:
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            _embedding_token_budget.wait_for_capacity(estimated_tokens)
            try:
                response = client.models.embed_content(
                    model=settings.google_embedding_model,
                    contents=[
                        types.Content(parts=[types.Part.from_text(text=text)])
                        for text in batch_texts
                    ],
                    config=types.EmbedContentConfig(
                        output_dimensionality=EMBEDDING_DIMENSIONS,
                    ),
                )
            except errors.ClientError as exc:
                if exc.code != 429 or attempt >= MAX_RATE_LIMIT_RETRIES:
                    raise
                delay = _retry_delay_seconds(exc)
                print(
                    "Gemini embedding quota reached; "
                    f"retrying this batch in {delay:.0f}s."
                )
                time.sleep(delay)
                continue

            data = response.embeddings
            if data is None or len(data) != len(batch_texts):
                raise ValueError(
                    "Google returned an incomplete or invalid embedding batch"
                )

            batch_embeddings = []
            for item in data:
                if item.values is None or len(item.values) != EMBEDDING_DIMENSIONS:
                    returned_dimensions = 0 if item.values is None else len(item.values)
                    raise ValueError(
                        "Google returned an embedding with "
                        f"{returned_dimensions} dimensions; "
                        f"expected {EMBEDDING_DIMENSIONS}"
                    )
                batch_embeddings.append(item.values)
            return batch_embeddings

        raise RuntimeError("Embedding retry loop exited unexpectedly")

    for index, text in enumerate(texts):
        prefixed_text = f"{_TEXT_PREFIX}{text}"
        supplied_count = token_counts[index] if token_counts is not None else None
        text_tokens = _estimate_tokens(prefixed_text, supplied_count)
        if text_tokens > SAFE_EMBEDDING_TOKENS_PER_MINUTE:
            raise ValueError(
                f"Embedding input {index} exceeds the safe per-minute token budget"
            )

        if batch and (
            len(batch) >= batch_size
            or batch_tokens + text_tokens > SAFE_EMBEDDING_TOKENS_PER_MINUTE
        ):
            embeddings.extend(embed_batch(batch, batch_tokens))
            batch = []
            batch_tokens = 0
        batch.append(prefixed_text)
        batch_tokens += text_tokens

    if batch:
        embeddings.extend(embed_batch(batch, batch_tokens))

    return embeddings
