import json

import structlog

from app.logging_config import configure_logging


def test_configured_logs_are_structured_and_include_exception_context(capsys):
    configure_logging()
    try:
        raise ValueError("database unavailable")
    except ValueError:
        structlog.get_logger("test").exception(
            "Chat turn failed",
            thread_id="thread-1",
            turn_id="turn-1",
        )

    record = json.loads(capsys.readouterr().out)
    assert record["event"] == "Chat turn failed"
    assert record["level"] == "error"
    assert record["thread_id"] == "thread-1"
    assert record["turn_id"] == "turn-1"
    assert "ValueError: database unavailable" in record["exception"]
