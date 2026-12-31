import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from pydantic_ai.models.test import TestModel

from app.assistant.agent import document_agent
from app.assistant.deps import DocumentAgentDeps
from app.assistant.types import GroundedAnswer, GroundedClaim
from app.chat.chat_orchestrator import (
    _to_model_history,
    generate_grounded_answer,
)
from app.retrieval.types import FusedPassage, Passage


def test_agent_produces_typed_grounded_output_without_external_calls():
    deps = DocumentAgentDeps(
        google_client=SimpleNamespace(),
        session_factory=lambda: None,
    )
    model = TestModel(
        call_tools=[],
        custom_output_args={
            "claims": [],
            "refusal_reason": "insufficient_evidence",
        },
    )

    with document_agent.override(model=model):
        run = asyncio.run(document_agent.run("Question", deps=deps))

    assert isinstance(run.output, GroundedAnswer)
    assert run.output.refusal_reason == "insufficient_evidence"


def source_passage() -> Passage:
    return Passage(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=1,
        page_number=10,
        section_title="Business",
        chunk_text="Revenue passage.",
        chunk_metadata={},
        ticker="AAPL",
        company_name="Apple Inc.",
        filing_type="10-K",
        filing_date=date(2021, 10, 29),
        fiscal_year=2021,
        accession_number="0000320193-21-000105",
        source_url="https://www.sec.gov/Archives/edgar/data/example",
    )


def test_persisted_messages_become_model_request_and_response_messages():
    history = _to_model_history(
        [
            SimpleNamespace(role="user", content="Earlier question"),
            SimpleNamespace(role="assistant", content="Earlier answer [1]"),
        ]
    )

    assert len(history) == 2
    assert history[0].kind == "request"
    assert history[0].parts[0].content == "Earlier question"
    assert history[1].kind == "response"
    assert history[1].parts[0].content == "Earlier answer [1]"


def test_orchestrator_returns_fixed_refusal_when_search_finds_nothing():
    client = SimpleNamespace(aio=SimpleNamespace(aclose=AsyncMock()), close=Mock())
    with (
        patch(
            "app.chat.chat_orchestrator.genai.Client",
            return_value=client,
        ) as create_client,
        patch(
            "app.chat.chat_orchestrator.search_filings_for_query",
            new=AsyncMock(return_value=[]),
        ),
        patch("app.chat.chat_orchestrator.document_agent.run") as agent_run,
    ):
        answer = asyncio.run(generate_grounded_answer("Question", []))

    assert answer.refusal_reason == "insufficient_evidence"
    assert answer.citations == ()
    agent_run.assert_not_called()
    create_client.assert_called_once()
    client.aio.aclose.assert_awaited_once()
    client.close.assert_called_once()


def test_orchestrator_validates_agent_citations_against_retrieved_passages():
    source = source_passage()
    fused = FusedPassage(
        passage=source,
        score=1.0,
        semantic_rank=1,
        lexical_rank=1,
    )
    client = SimpleNamespace(aio=SimpleNamespace(aclose=AsyncMock()), close=Mock())
    model_output = GroundedAnswer(
        claims=[
            GroundedClaim(
                text="Revenue was reported.",
                source_chunk_ids=[source.chunk_id],
            )
        ]
    )
    agent_run = AsyncMock(return_value=SimpleNamespace(output=model_output))

    async def search(deps, question):
        assert question == "Question"
        deps.retrieved_passages[source.chunk_id] = source
        return [fused]

    with (
        patch("app.chat.chat_orchestrator.genai.Client", return_value=client),
        patch(
            "app.chat.chat_orchestrator.search_filings_for_query",
            new=AsyncMock(side_effect=search),
        ),
        patch("app.chat.chat_orchestrator.document_agent.run", new=agent_run),
    ):
        answer = asyncio.run(generate_grounded_answer("Question", []))

    assert answer.content == "Revenue was reported. [1]"
    assert answer.citations[0].passage.chunk_id == source.chunk_id
    assert "chunk_id: " + str(source.chunk_id) in agent_run.await_args.args[0]
    client.aio.aclose.assert_awaited_once()
    client.close.assert_called_once()
