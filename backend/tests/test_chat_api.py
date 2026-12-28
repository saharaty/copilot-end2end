import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import CurrentUser, get_current_user
from app.database.chats import ThreadForbiddenError
from app.main import app


@pytest.fixture
def authenticated_client():
    user = CurrentUser(id=uuid4(), email="analyst@example.com")
    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        with TestClient(app) as client:
            yield client, user
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)


def _thread():
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=uuid4(),
        title="Quarterly filing",
        created_at=now,
        updated_at=now,
    )


def test_thread_routes_require_authentication():
    with TestClient(app) as client:
        response = client.get("/chat/threads")

    assert response.status_code == 401


def test_list_threads_is_scoped_to_authenticated_user(authenticated_client):
    client, user = authenticated_client
    thread = _thread()

    with patch("app.api.chat.list_threads", return_value=[thread]) as list_threads:
        response = client.get("/chat/threads")

    assert response.status_code == 200
    assert response.json()[0]["id"] == str(thread.id)
    list_threads.assert_called_once_with(user.id)


def test_create_thread_uses_authenticated_user(authenticated_client):
    client, user = authenticated_client
    thread = _thread()

    with patch("app.api.chat.create_thread", return_value=thread) as create_thread:
        response = client.post("/chat/threads", json={"title": thread.title})

    assert response.status_code == 201
    assert response.json()["title"] == thread.title
    create_thread.assert_called_once_with(user.id, user.email, thread.title)


def test_message_history_rejects_another_users_thread(authenticated_client):
    client, _ = authenticated_client

    with patch(
        "app.api.chat.get_thread_messages",
        side_effect=ThreadForbiddenError,
    ):
        response = client.get(f"/chat/threads/{uuid4()}/messages")

    assert response.status_code == 403


def test_stream_rejects_another_users_thread_before_streaming(authenticated_client):
    client, _ = authenticated_client

    with patch(
        "app.api.chat.assert_thread_access",
        side_effect=ThreadForbiddenError,
    ):
        response = client.post(
            "/chat/stream",
            json={
                "threadId": str(uuid4()),
                "messages": [
                    {
                        "id": "message-1",
                        "role": "user",
                        "parts": [{"type": "text", "text": "Summarize this filing"}],
                    }
                ],
            },
        )

    assert response.status_code == 403


def test_stream_sends_ui_message_events_and_persists_both_messages(
    authenticated_client,
):
    client, user = authenticated_client
    thread_id = uuid4()

    with (
        patch("app.api.chat.assert_thread_access"),
        patch("app.api.chat.persist_turn") as persist_turn,
    ):
        response = client.post(
            "/chat/stream",
            json={
                "threadId": str(thread_id),
                "messages": [
                    {
                        "id": "message-1",
                        "role": "user",
                        "parts": [{"type": "text", "text": "Summarize this filing"}],
                    }
                ],
            },
        )

    assert response.status_code == 200
    assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ") and line != "data: [DONE]"
    ]
    assert [event["type"] for event in events] == [
        "start",
        "start-step",
        "text-start",
        "text-delta",
        "text-delta",
        "text-delta",
        "text-delta",
        "text-delta",
        "text-end",
        "finish-step",
        "finish",
    ]
    assert "".join(
        event["delta"] for event in events if event["type"] == "text-delta"
    ) == "This is a stubbed assistant reply."
    assert response.text.endswith("data: [DONE]\n\n")
    persist_turn.assert_called_once_with(
        thread_id,
        user.id,
        "Summarize this filing",
        "This is a stubbed assistant reply.",
    )
