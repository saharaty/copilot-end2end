import asyncio
import json
from datetime import date
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.grounding.validator import GroundedCitation, ValidatedAnswer
from app.retrieval.types import Passage


def test_stream_emits_citation_metadata_and_persists_same_citation():
    from app.chat.streaming import stream_grounded_turn

    source = Passage(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=0,
        page_number=2,
        section_title="Revenue",
        chunk_text="Filing evidence.",
        chunk_metadata={},
        ticker="AAPL",
        company_name="Apple Inc.",
        filing_type="10-K",
        filing_date=date(2021, 10, 29),
        fiscal_year=2021,
        accession_number="0000320193-21-000105",
        source_url="https://www.sec.gov/Archives/edgar/data/example",
    )
    answer = ValidatedAnswer(
        content="Revenue increased. [1]",
        citations=(GroundedCitation(1, source),),
        refusal_reason=None,
    )
    thread_id = uuid4()
    user_id = uuid4()
    persist_turn = AsyncMock(side_effect=lambda *args: args[-1])
    resume_generation: asyncio.Event | None = None

    async def generate_answer(*args, on_status=None):
        on_status("searching_filings")
        assert resume_generation is not None
        await resume_generation.wait()
        for stage in (
            "drafting_answer",
            "verifying_sources",
        ):
            on_status(stage)
        return answer

    async def collect():
        nonlocal resume_generation
        resume_generation = asyncio.Event()
        stream = stream_grounded_turn(
            thread_id,
            user_id,
            "How did revenue change?",
            [],
        )
        chunks = [await anext(stream), await anext(stream)]
        first_progress = await asyncio.wait_for(anext(stream), timeout=1)
        assert '"stage":"searching_filings"' in first_progress
        assert not resume_generation.is_set()
        resume_generation.set()
        chunks.append(first_progress)
        async for item in stream:
            chunks.append(item)
        return chunks

    with (
        patch(
            "app.chat.streaming.generate_grounded_answer",
            new=generate_answer,
        ),
        patch("app.chat.streaming.asyncio.to_thread", new=persist_turn),
    ):
        chunks = asyncio.run(collect())

    events = [
        json.loads(line.removeprefix("data: "))
        for chunk in chunks
        for line in chunk.splitlines()
        if line.startswith("data: {")
    ]
    citation_event = next(event for event in events if event["type"] == "data-citation")
    progress_stages = [
        event["data"]["stage"]
        for event in events
        if event["type"] == "data-progress"
    ]
    assert citation_event["data"]["citationIndex"] == 1
    assert citation_event["data"]["chunkId"] == str(source.chunk_id)
    assert citation_event["data"]["pageNumber"] == 2
    assert events[0]["messageId"] == str(persist_turn.await_args.args[-1])
    assert events[-1] == {"type": "finish", "finishReason": "stop"}
    assert progress_stages == [
        "searching_filings",
        "drafting_answer",
        "verifying_sources",
        "saving_answer",
        "complete",
    ]
    persisted_citations = persist_turn.await_args.args[5]
    assert persisted_citations[0].chunk_id == source.chunk_id
    assert persisted_citations[0].excerpt == source.chunk_text
