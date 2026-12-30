from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from app.config import settings
from app.retrieval.types import FusedPassage, RankedPassage


def reciprocal_rank_fusion(
    semantic_results: Sequence[RankedPassage],
    lexical_results: Sequence[RankedPassage],
    *,
    k: int | None = None,
    limit: int | None = None,
) -> list[FusedPassage]:
    rrf_k = settings.retrieval_rrf_k if k is None else k
    if rrf_k <= 0:
        raise ValueError("k must be positive")
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")

    scores: dict[UUID, float] = {}
    passages = {}
    semantic_ranks: dict[UUID, int] = {}
    lexical_ranks: dict[UUID, int] = {}
    first_seen: dict[UUID, int] = {}
    sequence_number = 0

    for results, ranks in (
        (semantic_results, semantic_ranks),
        (lexical_results, lexical_ranks),
    ):
        seen_in_list: set[UUID] = set()
        for result in results:
            passage_id = result.passage.chunk_id
            if result.rank <= 0:
                raise ValueError("Passage ranks must be positive")
            if passage_id in seen_in_list:
                continue
            seen_in_list.add(passage_id)

            first_seen.setdefault(passage_id, sequence_number)
            sequence_number += 1
            passages.setdefault(passage_id, result.passage)
            scores[passage_id] = scores.get(passage_id, 0.0) + (
                1.0 / (rrf_k + result.rank)
            )
            ranks[passage_id] = result.rank

    ranked_ids = sorted(
        scores,
        key=lambda passage_id: (-scores[passage_id], first_seen[passage_id]),
    )
    if limit is not None:
        ranked_ids = ranked_ids[:limit]

    return [
        FusedPassage(
            passage=passages[passage_id],
            score=scores[passage_id],
            semantic_rank=semantic_ranks.get(passage_id),
            lexical_rank=lexical_ranks.get(passage_id),
        )
        for passage_id in ranked_ids
    ]
