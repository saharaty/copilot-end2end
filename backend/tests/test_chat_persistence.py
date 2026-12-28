from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.database.chats import (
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
            self.added_messages = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def scalar(self, _):
            self.scalar_calls += 1
            return thread if self.scalar_calls == 1 else 4

        def add_all(self, messages):
            self.added_messages = messages

    session = FakeSession()
    session_factory = SimpleNamespace(begin=lambda: session)

    with patch("app.database.chats.SessionLocal", session_factory):
        persist_turn(thread_id, user_id, "Question", "Answer")

    assert [
        (message.position, message.role, message.content)
        for message in session.added_messages
    ] == [
        (5, "user", "Question"),
        (6, "assistant", "Answer"),
    ]
