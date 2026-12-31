from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from typing import Annotated
from uuid import UUID

from google.genai import types
from pydantic import BaseModel, Field, StringConstraints
from pydantic_ai import Agent, RunContext
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.assistant.deps import DocumentAgentDeps
from app.config import settings
from app.database.models import DocumentChunk, SourceDocument
from app.retrieval.retriever import retrieve_passages
from app.retrieval.types import FusedPassage, Passage, passage_from_models


class _SearchTerms(BaseModel):
    terms: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    ] = Field(min_length=1, max_length=5)


_search_terms_agent: Agent[None, _SearchTerms] = Agent(
    GoogleModel(
        settings.google_chat_model,
        provider=GoogleProvider(
            api_key=settings.google_ai_studio_api_key.get_secret_value(),
        ),
    ),
    output_type=_SearchTerms,
    instructions=(
        "Extract 3 to 5 concise keywords or short phrases for full-text search "
        "from the user's query. Keep company names, tickers, financial metrics, "
        "and business concepts. Remove conversational wording and do not invent terms."
    ),
)


def _serialize_passage(passage: Passage) -> dict[str, object]:
    return {
        "chunk_id": str(passage.chunk_id),
        "ticker": passage.ticker,
        "company_name": passage.company_name,
        "filing_type": passage.filing_type,
        "filing_date": passage.filing_date.isoformat(),
        "fiscal_year": passage.fiscal_year,
        "accession_number": passage.accession_number,
        "page_number": passage.page_number,
        "section_title": passage.section_title,
        "source_url": passage.source_url,
        "text": passage.chunk_text,
    }


async def search_filings_for_query(
    deps: DocumentAgentDeps,
    query: str,
) -> list[FusedPassage]:
    if not query.strip():
        raise ValueError("Search query must not be empty")

    terms_response = await _search_terms_agent.run(query)
    search_terms = terms_response.output.terms

    response = await deps.google_client.aio.models.embed_content(
        model=settings.google_embedding_model,
        contents=types.Content(
            parts=[
                types.Part.from_text(text=f"task: search result | query: {query}")
            ]
        ),
        config=types.EmbedContentConfig(
            output_dimensionality=settings.google_embedding_dimensions,
        ),
    )
    if (
        response.embeddings is None
        or len(response.embeddings) != 1
        or response.embeddings[0].values is None
        or len(response.embeddings[0].values) != settings.google_embedding_dimensions
    ):
        raise ValueError("Google returned an invalid query embedding")

    results = await asyncio.to_thread(
        _retrieve,
        deps.session_factory,
        query,
        response.embeddings[0].values,
        " OR ".join(search_terms),
    )
    for result in results:
        deps.retrieved_passages[result.passage.chunk_id] = result.passage
        for neighbor in result.neighbors:
            deps.retrieved_passages[neighbor.chunk_id] = neighbor
    return results


def _retrieve(
    session_factory: Callable[[], Session],
    query: str,
    query_embedding: Sequence[float],
    keyword_query: str,
) -> list[FusedPassage]:
    with session_factory() as session:
        return retrieve_passages(
            session,
            query,
            query_embedding,
            keyword_query=keyword_query,
        )


async def search_filings(
    ctx: RunContext[DocumentAgentDeps],
    query: str,
) -> list[dict[str, object]]:
    """Search SEC filings for passages relevant to a focused query."""
    results = await search_filings_for_query(ctx.deps, query)
    return [_serialize_passage(result.passage) for result in results]


async def read_chunk(
    ctx: RunContext[DocumentAgentDeps],
    chunk_id: UUID,
) -> dict[str, object]:
    """Read a chunk previously returned by a filing search."""
    passage = ctx.deps.retrieved_passages.get(chunk_id)
    if passage is None:
        raise ValueError("Chunk must be returned by search_filings first")
    return _serialize_passage(passage)


async def read_surrounding_chunks(
    ctx: RunContext[DocumentAgentDeps],
    chunk_id: UUID,
) -> list[dict[str, object]]:
    """Read a retrieved chunk with adjacent chunks from the same filing."""
    passage = ctx.deps.retrieved_passages.get(chunk_id)
    if passage is None:
        raise ValueError("Chunk must be returned by search_filings first")

    rows = await asyncio.to_thread(
        _read_surrounding,
        ctx.deps.session_factory,
        passage,
    )
    for surrounding in rows:
        ctx.deps.retrieved_passages[surrounding.chunk_id] = surrounding
    return [_serialize_passage(item) for item in rows]


def _read_surrounding(
    session_factory: Callable[[], Session],
    center: Passage,
) -> list[Passage]:
    neighbor_count = settings.retrieval_neighbor_count
    if neighbor_count == 0:
        return [center]

    statement = (
        select(DocumentChunk, SourceDocument)
        .join(SourceDocument, DocumentChunk.document_id == SourceDocument.id)
        .where(
            and_(
                DocumentChunk.document_id == center.document_id,
                DocumentChunk.chunk_index
                >= max(0, center.chunk_index - neighbor_count),
                DocumentChunk.chunk_index
                <= center.chunk_index + neighbor_count,
            )
        )
        .order_by(DocumentChunk.chunk_index)
    )
    with session_factory() as session:
        rows = session.execute(statement).all()
    return [passage_from_models(chunk, document) for chunk, document in rows]
