"""Persistence operations for chat threads and messages."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.database.models import (
    ChatMessage,
    ChatThread,
    DocumentChunk,
    MessageCitation,
    User,
)
from app.database.session import SessionLocal


@dataclass(frozen=True, slots=True)
class CitationToPersist:
    citation_index: int
    chunk_id: UUID
    excerpt: str


class ThreadNotFoundError(Exception):
    pass


class ThreadForbiddenError(Exception):
    pass


def _owned_thread(session: Session, thread_id: UUID, user_id: UUID) -> ChatThread:
    thread = session.get(ChatThread, thread_id)
    if thread is None:
        raise ThreadNotFoundError
    if thread.user_id != user_id:
        raise ThreadForbiddenError
    return thread


def list_threads(user_id: UUID) -> list[ChatThread]:
    with SessionLocal() as session:
        return list(
            session.scalars(
                select(ChatThread)
                .where(ChatThread.user_id == user_id)
                .order_by(ChatThread.updated_at.desc(), ChatThread.created_at.desc())
            ).all()
        )


def create_thread(user_id: UUID, email: str, title: str | None) -> ChatThread:
    with SessionLocal.begin() as session:
        user_insert = insert(User).values(id=user_id, email=email)
        session.execute(
            user_insert.on_conflict_do_update(
                index_elements=[User.id],
                set_={"email": email},
            )
        )

        thread = ChatThread(user_id=user_id, title=title)
        session.add(thread)
        session.flush()
        session.refresh(thread)
        return thread


def assert_thread_access(thread_id: UUID, user_id: UUID) -> None:
    with SessionLocal() as session:
        _owned_thread(session, thread_id, user_id)


def get_thread_messages(thread_id: UUID, user_id: UUID) -> list[ChatMessage]:
    with SessionLocal() as session:
        _owned_thread(session, thread_id, user_id)
        return list(
            session.scalars(
                select(ChatMessage)
                .options(
                    selectinload(ChatMessage.citations)
                    .joinedload(MessageCitation.chunk)
                    .joinedload(DocumentChunk.document)
                )
                .where(ChatMessage.thread_id == thread_id)
                .order_by(ChatMessage.position)
            ).all()
        )


def persist_turn(
    thread_id: UUID,
    user_id: UUID,
    user_content: str,
    assistant_content: str,
    citations: Sequence[CitationToPersist],
    assistant_message_id: UUID,
) -> UUID:
    with SessionLocal.begin() as session:
        thread = session.scalar(
            select(ChatThread)
            .where(ChatThread.id == thread_id)
            .with_for_update()
        )
        if thread is None:
            raise ThreadNotFoundError
        if thread.user_id != user_id:
            raise ThreadForbiddenError

        last_position = session.scalar(
            select(func.max(ChatMessage.position)).where(
                ChatMessage.thread_id == thread_id
            )
        )
        first_position = 0 if last_position is None else last_position + 1
        thread.updated_at = datetime.now(UTC)
        assistant_message = ChatMessage(
            id=assistant_message_id,
            thread_id=thread_id,
            position=first_position + 1,
            role="assistant",
            content=assistant_content,
        )
        session.add_all(
            [
                ChatMessage(
                    thread_id=thread_id,
                    position=first_position,
                    role="user",
                    content=user_content,
                ),
                assistant_message,
            ]
        )
        session.flush()
        session.add_all(
            [
                MessageCitation(
                    message_id=assistant_message.id,
                    chunk_id=citation.chunk_id,
                    citation_index=citation.citation_index,
                    excerpt=citation.excerpt,
                )
                for citation in citations
            ]
        )
        return assistant_message.id
