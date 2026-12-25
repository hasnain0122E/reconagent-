"""Spec 09 hardening: structured JSON logging, request IDs, and login rate-limit unit tests."""

import json
import logging

from httpx import ASGITransport, AsyncClient

from app.auth.rate_limit import LoginRateLimiter
from app.logging_config import JsonFormatter, configure_logging, request_id_var
from app.main import app


def test_json_formatter_emits_structured_record_with_request_id() -> None:
    formatter = JsonFormatter()
    token = request_id_var.set("req-abc-123")
    try:
        record = logging.LogRecord(
            name="app.http",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="request.completed",
            args=(),
            exc_info=None,
        )
        record.method = "GET"
        record.path = "/health"
        record.status_code = 200
        record.duration_ms = 12.3
        parsed = json.loads(formatter.format(record))
    finally:
        request_id_var.reset(token)

    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "app.http"
    assert parsed["message"] == "request.completed"
    assert parsed["request_id"] == "req-abc-123"
    assert parsed["method"] == "GET"
    assert parsed["path"] == "/health"
    assert parsed["status_code"] == 200
    assert parsed["duration_ms"] == 12.3
    assert "timestamp" in parsed


def test_json_formatter_includes_exception_traceback() -> None:
    formatter = JsonFormatter()
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        import sys

        record = logging.LogRecord(
            name="app.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="failed",
            args=(),
            exc_info=sys.exc_info(),
        )
    parsed = json.loads(formatter.format(record))
    assert "RuntimeError: boom" in parsed["exception"]


def test_configure_logging_attaches_json_formatter() -> None:
    configure_logging()
    root = logging.getLogger()
    assert root.handlers
    assert all(isinstance(h.formatter, JsonFormatter) for h in root.handlers)


async def test_request_id_header_echoed_or_generated() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        res1 = await http.get("/health", headers={"X-Request-ID": "trace-42"})
        assert res1.headers["x-request-id"] == "trace-42"

        res2 = await http.get("/health")
        assert len(res2.headers["x-request-id"]) == 36

        res3 = await http.get("/health", headers={"X-Request-ID": "bad id\nwith spaces"})
        assert res3.headers["x-request-id"] != "bad id\nwith spaces"
        assert len(res3.headers["x-request-id"]) == 36


def test_login_rate_limiter_sliding_window() -> None:
    now = [100.0]
    limiter = LoginRateLimiter(max_failures=5, window_seconds=60.0, clock=lambda: now[0])

    for _ in range(4):
        limiter.record_failure("Clerk@Demo.Local")
        assert limiter.retry_after("clerk@demo.local") is None

    limiter.record_failure("clerk@demo.local")
    wait = limiter.retry_after("clerk@demo.local")
    assert wait is not None and 1 <= wait <= 61
    # Unrelated email is unaffected.
    assert limiter.retry_after("other@demo.local") is None

    # After the 60s window passes, the lock expires.
    now[0] += 61.0
    assert limiter.retry_after("clerk@demo.local") is None

    # Clear resets immediately.
    for _ in range(5):
        limiter.record_failure("clerk@demo.local")
    assert limiter.retry_after("clerk@demo.local") is not None
    limiter.clear("clerk@demo.local")
    assert limiter.retry_after("clerk@demo.local") is None
