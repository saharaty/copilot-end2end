"""Chat thread endpoints and grounded assistant streaming."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.auth.dependencies import CurrentUser, get_current_user
from app.chat.streaming import stream_grounded_turn
from app.database.chats import (
    ThreadForbiddenError,
    ThreadNotFoundError,
    create_thread,
    get_thread_messages,
    list_threads,
)
from app.database.models import ChatThread

router = APIRouter(prefix="/chat", tags=["chat"])


class ThreadCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)


class ThreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class CitationResponse(BaseModel):
    citation_index: int
    chunk_id: UUID
    excerpt: str
    ticker: str
    company_name: str
    filing_type: str
    filing_date: date
    fiscal_year: int | None
    accession_number: str
    page_number: int | None
    section_title: str | None
    source_url: str


class MessageResponse(BaseModel):
    id: UUID
    position: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    citations: list[CitationResponse]


class UIMessagePart(BaseModel):
    type: str
    text: str | None = None


class UIMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    role: Literal["user", "assistant"]
    parts: list[UIMessagePart]


class ChatStreamRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    thread_id: UUID = Field(alias="threadId")
    messages: list[UIMessage] = Field(min_length=1)


def _raise_thread_access_error(error: Exception) -> NoReturn:
    if isinstance(error, ThreadNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat thread not found",
        ) from error
    if isinstance(error, ThreadForbiddenError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this chat thread",
        ) from error
    raise error


def _latest_user_text(messages: list[UIMessage]) -> str:
    latest = messages[-1]
    if latest.role != "user":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The last message must be from the user",
        )

    content = "".join(
        part.text for part in latest.parts if part.type == "text" and part.text
    )
    if not content.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The latest user message must contain text",
        )
    return content


@router.get("/threads", response_model=list[ThreadResponse])
async def get_threads(
    user: CurrentUser = Depends(get_current_user),
) -> list[ChatThread]:
    return await asyncio.to_thread(list_threads, user.id)


@router.post(
    "/threads",
    response_model=ThreadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_thread(
    request: ThreadCreate,
    user: CurrentUser = Depends(get_current_user),
) -> ChatThread:
    return await asyncio.to_thread(create_thread, user.id, user.email, request.title)


@router.get(
    "/threads/{thread_id}/messages",
    response_model=list[MessageResponse],
)
async def get_messages(
    thread_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> list[MessageResponse]:
    try:
        messages = await asyncio.to_thread(get_thread_messages, thread_id, user.id)
    except (ThreadForbiddenError, ThreadNotFoundError) as exc:
        _raise_thread_access_error(exc)
    return [
        MessageResponse(
            id=message.id,
            position=message.position,
            role=message.role,
            content=message.content,
            created_at=message.created_at,
            citations=[
                CitationResponse(
                    citation_index=citation.citation_index,
                    chunk_id=citation.chunk_id,
                    excerpt=citation.excerpt,
                    ticker=citation.chunk.document.ticker,
                    company_name=citation.chunk.document.company_name,
                    filing_type=citation.chunk.document.filing_type,
                    filing_date=citation.chunk.document.filing_date,
                    fiscal_year=citation.chunk.document.fiscal_year,
                    accession_number=citation.chunk.document.accession_number,
                    page_number=citation.chunk.page_number,
                    section_title=citation.chunk.section_title,
                    source_url=citation.chunk.document.source_url,
                )
                for citation in message.citations
            ],
        )
        for message in messages
    ]


@router.post("/stream")
async def post_chat_stream(
    request: ChatStreamRequest,
    user: CurrentUser = Depends(get_current_user),
) -> StreamingResponse:
    user_content = _latest_user_text(request.messages)
    try:
        conversation = await asyncio.to_thread(
            get_thread_messages,
            request.thread_id,
            user.id,
        )
    except (ThreadForbiddenError, ThreadNotFoundError) as exc:
        _raise_thread_access_error(exc)

    return StreamingResponse(
        stream_grounded_turn(
            request.thread_id,
            user.id,
            user_content,
            conversation,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "x-vercel-ai-ui-message-stream": "v1",
        },
    )
