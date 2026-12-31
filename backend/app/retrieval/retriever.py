from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import DocumentChunk, SourceDocument
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.queries import full_text_search, semantic_search
from app.retrieval.types import FusedPassage, Passage, passage_from_models


def _with_neighbor_chunks(
    session: Session,
    results: list[FusedPassage],
    neighbor_count: int,
) -> list[FusedPassage]:
    if neighbor_count == 0 or not results:
        return results

    windows = [
        and_(
            DocumentChunk.document_id == result.passage.document_id,
            DocumentChunk.chunk_index
            >= max(0, result.passage.chunk_index - neighbor_count),
            DocumentChunk.chunk_index
            <= result.passage.chunk_index + neighbor_count,
            DocumentChunk.chunk_index != result.passage.chunk_index,
        )
        for result in results
    ]
    statement = (
        select(DocumentChunk, SourceDocument)
        .join(SourceDocument, DocumentChunk.document_id == SourceDocument.id)
        .where(or_(*windows))
        .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
    )
    rows = session.execute(statement).all()
    passages_by_document: dict[object, list[Passage]] = {}
    for chunk, document in rows:
        passage = passage_from_models(chunk, document)
        passages_by_document.setdefault(passage.document_id, []).append(passage)

    return [
        replace(
            result,
            neighbors=tuple(
                passage
                for passage in passages_by_document.get(result.passage.document_id, [])
                if abs(passage.chunk_index - result.passage.chunk_index)
                <= neighbor_count
            ),
        )
        for result in results
    ]


def retrieve_passages(
    session: Session,
    query_text: str,
    query_embedding: Sequence[float],
    *,
    keyword_query: str | None = None,
    candidate_limit: int | None = None,
    result_limit: int | None = None,
    neighbor_count: int | None = None,
) -> list[FusedPassage]:
    if not query_text.strip():
        raise ValueError("query_text must not be empty")
    candidates = (
        settings.retrieval_candidate_limit
        if candidate_limit is None
        else candidate_limit
    )
    results = (
        settings.retrieval_result_limit if result_limit is None else result_limit
    )
    neighbors = (
        settings.retrieval_neighbor_count
        if neighbor_count is None
        else neighbor_count
    )
    if candidates <= 0 or results <= 0 or neighbors < 0:
        raise ValueError("Retrieval limits must be positive; neighbor_count may be zero")

    semantic = semantic_search(session, query_embedding, limit=candidates)
    lexical = full_text_search(
        session,
        query_text if keyword_query is None else keyword_query,
        limit=candidates,
    )
    fused = reciprocal_rank_fusion(
        semantic,
        lexical,
        limit=results,
    )
    return _with_neighbor_chunks(session, fused, neighbors)
