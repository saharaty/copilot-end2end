import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.assistant.deps import DocumentAgentDeps
from app.assistant.tools import (
    read_chunk,
    read_surrounding_chunks,
    search_filings,
    search_filings_for_query,
)
from app.config import settings
from app.retrieval.types import FusedPassage, Passage


def passage(chunk_index: int) -> Passage:
    return Passage(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=chunk_index,
        page_number=3,
        section_title="Revenue",
        chunk_text=f"Passage {chunk_index}",
        chunk_metadata={},
        ticker="AAPL",
        company_name="Apple Inc.",
        filing_type="10-K",
        filing_date=date(2021, 10, 29),
        fiscal_year=2021,
        accession_number="0000320193-21-000105",
        source_url="https://www.sec.gov/Archives/edgar/data/example",
    )


def test_search_tool_embeds_query_and_records_only_returned_passages():
    source = passage(1)
    neighbor = passage(2)
    fused = FusedPassage(
        passage=source,
        score=1.0,
        semantic_rank=1,
        lexical_rank=1,
        neighbors=(neighbor,),
    )
    embedding = [0.25] * settings.openai_embedding_dimensions
    embeddings = SimpleNamespace(
        create=AsyncMock(
            return_value=SimpleNamespace(
                data=[SimpleNamespace(index=0, embedding=embedding)]
            )
        )
    )
    chat_completions = SimpleNamespace(
        create=AsyncMock(
            return_value=SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content='{"terms":["Apple","Services revenue","net sales"]}'
                        )
                    )
                ]
            )
        )
    )
    deps = DocumentAgentDeps(
        openai_client=SimpleNamespace(
            embeddings=embeddings,
            chat=SimpleNamespace(completions=chat_completions),
        ),
        session_factory=lambda: None,
    )

    async def run():
        thread_call = AsyncMock(return_value=[fused])
        with patch("app.assistant.tools.asyncio.to_thread", new=thread_call):
            result = await search_filings_for_query(deps, "Apple revenue")
        with patch(
            "app.assistant.tools.search_filings_for_query",
            new=AsyncMock(return_value=[fused]),
        ):
            rendered = await search_filings(SimpleNamespace(deps=deps), "Apple revenue")
        return result, rendered, thread_call

    results, rendered, thread_call = asyncio.run(run())

    assert results == [fused]
    assert rendered[0]["chunk_id"] == str(source.chunk_id)
    assert rendered[0]["text"] == source.chunk_text
    assert set(deps.retrieved_passages) == {source.chunk_id, neighbor.chunk_id}
    embeddings.create.assert_awaited_with(
        model=settings.openai_embedding_model,
        input="Apple revenue",
        dimensions=settings.openai_embedding_dimensions,
    )
    assert thread_call.await_args.args[2:] == (
        "Apple revenue",
        embedding,
        "Apple OR Services revenue OR net sales",
    )
    assert chat_completions.create.await_args.kwargs["model"] == settings.openai_chat_model

def test_read_tools_only_expose_passages_from_this_turn():
    source = passage(1)
    neighbor = passage(2)
    deps = DocumentAgentDeps(
        openai_client=SimpleNamespace(),
        session_factory=lambda: None,
        retrieved_passages={source.chunk_id: source},
    )

    async def run():
        with patch(
            "app.assistant.tools.asyncio.to_thread",
            new=AsyncMock(return_value=[source, neighbor]),
        ):
            surrounding = await read_surrounding_chunks(
                SimpleNamespace(deps=deps),
                source.chunk_id,
            )
        read = await read_chunk(SimpleNamespace(deps=deps), source.chunk_id)
        return surrounding, read

    surrounding, read = asyncio.run(run())

    assert [item["chunk_id"] for item in surrounding] == [
        str(source.chunk_id),
        str(neighbor.chunk_id),
    ]
    assert read["text"] == source.chunk_text
    assert neighbor.chunk_id in deps.retrieved_passages

    with pytest.raises(ValueError, match="search_filings first"):
        asyncio.run(read_chunk(SimpleNamespace(deps=deps), uuid4()))
