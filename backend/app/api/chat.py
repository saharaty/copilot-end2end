"""Chat thread endpoints and AI SDK-compatible stub streaming."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Literal, NoReturn
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from app.auth.dependencies import CurrentUser, get_current_user
from app.database.chats import (
    ThreadForbiddenError,
    ThreadNotFoundError,
    assert_thread_access,
    create_thread,
    get_thread_messages,
    list_threads,
    persist_turn,
)
from app.database.models import ChatMessage, ChatThread

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])


class ThreadCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)


class ThreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    position: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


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


def _sse_part(part: dict[str, str]) -> str:
    return f"data: {json.dumps(part, separators=(',', ':'))}\n\n"


async def _stub_stream(
    request: ChatStreamRequest,
    user: CurrentUser,
    user_content: str,
) -> AsyncIterator[str]:
    assistant_content = "This is a stubbed assistant reply."
    message_id = str(uuid4())
    text_id = str(uuid4())

    yield _sse_part({"type": "start", "messageId": message_id})
    yield _sse_part({"type": "start-step"})
    yield _sse_part({"type": "text-start", "id": text_id})

    for offset in range(0, len(assistant_content), 8):
        yield _sse_part(
            {
                "type": "text-delta",
                "id": text_id,
                "delta": assistant_content[offset : offset + 8],
            }
        )
        await asyncio.sleep(0)

    yield _sse_part({"type": "text-end", "id": text_id})

    try:
        await asyncio.to_thread(
            persist_turn,
            request.thread_id,
            user.id,
            user_content,
            assistant_content,
        )
    except (ThreadForbiddenError, ThreadNotFoundError):
        logger.warning(
            "Chat thread access changed while streaming",
            thread_id=str(request.thread_id),
        )
        yield _sse_part(
            {"type": "error", "errorText": "The chat thread is no longer available."}
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return
    except SQLAlchemyError:
        logger.exception("Could not persist chat turn", thread_id=str(request.thread_id))
        yield _sse_part(
            {"type": "error", "errorText": "Could not save the chat response."}
        )
        yield _sse_part({"type": "finish-step"})
        yield _sse_part({"type": "finish", "finishReason": "error"})
        yield "data: [DONE]\n\n"
        return

    yield _sse_part({"type": "finish-step"})
    yield _sse_part({"type": "finish", "finishReason": "stop"})
    yield "data: [DONE]\n\n"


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
) -> list[ChatMessage]:
    try:
        return await asyncio.to_thread(get_thread_messages, thread_id, user.id)
    except (ThreadForbiddenError, ThreadNotFoundError) as exc:
        _raise_thread_access_error(exc)


@router.post("/stream")
async def post_chat_stream(
    request: ChatStreamRequest,
    user: CurrentUser = Depends(get_current_user),
) -> StreamingResponse:
    user_content = _latest_user_text(request.messages)
    try:
        await asyncio.to_thread(assert_thread_access, request.thread_id, user.id)
    except (ThreadForbiddenError, ThreadNotFoundError) as exc:
        _raise_thread_access_error(exc)

    return StreamingResponse(
        _stub_stream(request, user, user_content),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "x-vercel-ai-ui-message-stream": "v1",
        },
    )
