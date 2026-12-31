from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import DocumentChunk, SourceDocument
from app.retrieval.types import RankedPassage, passage_from_models


def semantic_search(
    session: Session,
    query_embedding: Sequence[float],
    limit: int | None = None,
) -> list[RankedPassage]:
    if len(query_embedding) != settings.google_embedding_dimensions:
        raise ValueError(
            "Query embedding must have "
            f"{settings.google_embedding_dimensions} dimensions"
        )
    result_limit = settings.retrieval_candidate_limit if limit is None else limit
    if result_limit <= 0:
        raise ValueError("limit must be positive")

    distance = DocumentChunk.embedding.cosine_distance(list(query_embedding))
    statement = (
        select(DocumentChunk, SourceDocument)
        .join(SourceDocument, DocumentChunk.document_id == SourceDocument.id)
        .where(DocumentChunk.embedding.is_not(None))
        .where(
            DocumentChunk.chunk_metadata["embedding_model"].as_string()
            == settings.google_embedding_model
        )
        .order_by(distance.asc())
        .limit(result_limit)
    )
    rows = session.execute(statement).all()
    return [
        RankedPassage(
            passage=passage_from_models(chunk, document),
            rank=rank,
        )
        for rank, (chunk, document) in enumerate(rows, start=1)
    ]


def full_text_search(
    session: Session,
    query_text: str,
    limit: int | None = None,
) -> list[RankedPassage]:
    if not query_text.strip():
        raise ValueError("query_text must not be empty")
    result_limit = settings.retrieval_candidate_limit if limit is None else limit
    if result_limit <= 0:
        raise ValueError("limit must be positive")

    ts_query = func.websearch_to_tsquery("english", query_text)
    rank = func.ts_rank_cd(DocumentChunk.search_vector, ts_query)
    statement = (
        select(DocumentChunk, SourceDocument)
        .join(SourceDocument, DocumentChunk.document_id == SourceDocument.id)
        .where(DocumentChunk.search_vector.op("@@")(ts_query))
        .order_by(rank.desc())
        .limit(result_limit)
    )
    rows = session.execute(statement).all()
    return [
        RankedPassage(
            passage=passage_from_models(chunk, document),
            rank=rank_position,
        )
        for rank_position, (chunk, document) in enumerate(rows, start=1)
    ]
