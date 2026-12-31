from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.database.chats import (
    CitationToPersist,
    ThreadForbiddenError,
    assert_thread_access,
    persist_turn,
)


def test_thread_access_rejects_a_different_owner():
    thread_id = uuid4()
    user_id = uuid4()

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def get(self, *_):
            return SimpleNamespace(user_id=uuid4())

    with patch("app.database.chats.SessionLocal", return_value=FakeSession()):
        with pytest.raises(ThreadForbiddenError):
            assert_thread_access(thread_id, user_id)


def test_persist_turn_inserts_user_and_assistant_in_order():
    thread_id = uuid4()
    user_id = uuid4()
    thread = SimpleNamespace(id=thread_id, user_id=user_id)

    class FakeSession:
        def __init__(self):
            self.scalar_calls = 0
            self.add_calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def scalar(self, _):
            self.scalar_calls += 1
            return thread if self.scalar_calls == 1 else 4

        def add_all(self, messages):
            self.add_calls.append(messages)

        def flush(self):
            return None

    session = FakeSession()
    session_factory = SimpleNamespace(begin=lambda: session)
    assistant_id = uuid4()

    with patch("app.database.chats.SessionLocal", session_factory):
        persisted_id = persist_turn(
            thread_id,
            user_id,
            "Question",
            "Answer",
            [],
            assistant_message_id=assistant_id,
        )

    assert [
        (message.position, message.role, message.content)
        for message in session.add_calls[0]
    ] == [
        (5, "user", "Question"),
        (6, "assistant", "Answer"),
    ]
    assert persisted_id == assistant_id


def test_persist_turn_links_citations_to_assistant_message():
    thread_id = uuid4()
    user_id = uuid4()
    assistant_id = uuid4()
    chunk_id = uuid4()
    thread = SimpleNamespace(id=thread_id, user_id=user_id)

    class FakeSession:
        def __init__(self):
            self.scalar_calls = 0
            self.add_calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def scalar(self, _):
            self.scalar_calls += 1
            return thread if self.scalar_calls == 1 else None

        def add_all(self, items):
            self.add_calls.append(items)

        def flush(self):
            return None

    session = FakeSession()
    session_factory = SimpleNamespace(begin=lambda: session)
    citation = CitationToPersist(1, chunk_id, "Relevant filing passage")

    with patch("app.database.chats.SessionLocal", session_factory):
        persisted_id = persist_turn(
            thread_id,
            user_id,
            "Question",
            "Answer [1]",
            [citation],
            assistant_id,
        )

    citation_row = session.add_calls[1][0]
    assert persisted_id == assistant_id
    assert citation_row.message_id == assistant_id
    assert citation_row.chunk_id == chunk_id
    assert citation_row.citation_index == 1
    assert citation_row.excerpt == "Relevant filing passage"
