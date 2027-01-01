from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from uuid import UUID, uuid4

from google.genai.errors import APIError
import structlog
from pydantic_ai.exceptions import AgentRunError
from sqlalchemy.exc import SQLAlchemyError

from app.chat.chat_orchestrator import (
    GroundingFailure,
    RetrievalFailure,
    generate_grounded_answer,
)
from app.database.chats import (
    CitationToPersist,
    ChatMessage,
    ThreadForbiddenError,
    ThreadNotFoundError,
    persist_turn,
)
from app.grounding.validator import GroundedCitation

logger = structlog.get_logger(__name__)


def _sse_part(part: dict[str, object]) -> str:
    return f"data: {json.dumps(part, separators=(',', ':'))}\n\n"


def _citation_part(citation: GroundedCitation) -> dict[str, object]:
    passage = citation.passage
    return {
        "type": "data-citation",
        "id": str(passage.chunk_id),
        "data": {
            "citationIndex": citation.citation_index,
            "chunkId": str(passage.chunk_id),
            "ticker": passage.ticker,
            "companyName": passage.company_name,
            "filingType": passage.filing_type,
            "filingDate": passage.filing_date.isoformat(),
            "fiscalYear": passage.fiscal_year,
            "accessionNumber": passage.accession_number,
            "pageNumber": passage.page_number,
            "sectionTitle": passage.section_title,
            "sourceUrl": passage.source_url,
            "excerpt": passage.chunk_text,
        },
    }


async def stream_grounded_turn(
    thread_id: UUID,
    user_id: UUID,
    user_content: str,
    conversation: Sequence[ChatMessage],
) -> AsyncIterator[str]:
    assistant_message_id = uuid4()
    text_id = str(uuid4())
    yield _sse_part({"type": "start", "messageId": str(assistant_message_id)})
    yield _sse_part({"type": "start-step"})

    progress_events: asyncio.Queue[str] = asyncio.Queue()
    generation = asyncio.create_task(
        generate_grounded_answer(
            user_content,
            conversation,
            on_status=progress_events.put_nowait,
        )
    )

    try:
        while not generation.done() or not progress_events.empty():
            try:
                stage = await asyncio.wait_for(progress_events.get(), timeout=0.1)
            except TimeoutError:
                continue
            yield _sse_part(
                {
                    "type": "data-progress",
                    "data": {"stage": stage},
                }
            )
        answer = generation.result()
    except RetrievalFailure:
        logger.exception(
            "Filing retrieval failed",
            thread_id=str(thread_id),
            user_id=str(user_id),
            turn_id=str(assistant_message_id),
        )
        yield _sse_part(
            {
                "type": "error",
                "errorText": "Filing retrieval failed. No source passages could be loaded; please retry.",
            }
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return
    except GroundingFailure:
        logger.exception(
            "Grounding verification failed",
            thread_id=str(thread_id),
            user_id=str(user_id),
            turn_id=str(assistant_message_id),
        )
        yield _sse_part(
            {
                "type": "error",
                "errorText": "Grounding verification failed. The answer could not be verified against its filing sources.",
            }
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return
    except (APIError, AgentRunError, SQLAlchemyError, ValueError):
        logger.exception(
            "Could not generate grounded answer",
            thread_id=str(thread_id),
            user_id=str(user_id),
            turn_id=str(assistant_message_id),
        )
        yield _sse_part(
            {"type": "error", "errorText": "Could not generate an answer from filings."}
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return
    finally:
        if not generation.done():
            generation.cancel()

    yield _sse_part({"type": "text-start", "id": text_id})

    for offset in range(0, len(answer.content), 48):
        yield _sse_part(
            {
                "type": "text-delta",
                "id": text_id,
                "delta": answer.content[offset : offset + 48],
            }
        )
        await asyncio.sleep(0)

    yield _sse_part({"type": "text-end", "id": text_id})
    for citation in answer.citations:
        yield _sse_part(_citation_part(citation))

    yield _sse_part(
        {"type": "data-progress", "data": {"stage": "saving_answer"}}
    )
    try:
        persisted_id = await asyncio.to_thread(
            persist_turn,
            thread_id,
            user_id,
            user_content,
            answer.content,
            [
                CitationToPersist(
                    citation_index=citation.citation_index,
                    chunk_id=citation.passage.chunk_id,
                    excerpt=citation.passage.chunk_text,
                )
                for citation in answer.citations
            ],
            assistant_message_id,
        )
        if persisted_id != assistant_message_id:
            raise RuntimeError("Persisted assistant message ID did not match stream ID")
    except RuntimeError:
        logger.exception(
            "Persisted assistant message ID did not match stream ID",
            thread_id=str(thread_id),
            user_id=str(user_id),
            turn_id=str(assistant_message_id),
        )
        yield _sse_part(
            {"type": "error", "errorText": "Could not save the chat response."}
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return
    except (ThreadForbiddenError, ThreadNotFoundError):
        logger.warning(
            "Chat thread access changed while streaming",
            thread_id=str(thread_id),
            user_id=str(user_id),
            turn_id=str(assistant_message_id),
        )
        yield _sse_part(
            {"type": "error", "errorText": "The chat thread is no longer available."}
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return
    except SQLAlchemyError:
        logger.exception(
            "Could not persist chat turn",
            thread_id=str(thread_id),
            user_id=str(user_id),
            turn_id=str(assistant_message_id),
        )
        yield _sse_part(
            {"type": "error", "errorText": "Could not save the chat response."}
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return

    yield _sse_part({"type": "data-progress", "data": {"stage": "complete"}})
    yield _sse_part({"type": "finish-step"})
    yield _sse_part({"type": "finish", "finishReason": "stop"})
    yield "data: [DONE]\n\n"
