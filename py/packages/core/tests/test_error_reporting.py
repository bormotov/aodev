"""Server-scoped error reporting: format, redaction and deduplication."""

from __future__ import annotations

import asyncio

import pytest
from aodev_core.error_reporting import (
    disable_server_error_reporting,
    enable_server_error_reporting,
    error_already_reported,
    mark_error_reported,
    report_server_error,
    safe_diagnostic,
    server_error_reporting_enabled,
)
from loguru import logger


@pytest.fixture(autouse=True)
def _reset_reporting():
    disable_server_error_reporting()
    yield
    disable_server_error_reporting()


def _capture():
    records: list[str] = []
    sink_id = logger.add(records.append, level="ERROR", format="{message}")
    return records, sink_id


def test_report_is_one_bounded_single_line_with_safe_diagnostics() -> None:
    enable_server_error_reporting()
    records, sink_id = _capture()
    try:
        report_server_error(
            "inference",
            "generation",
            kind="rejected",
            status=402,
            backend_id="reflection",
            session_id="session-1",
            turn_id="turn-1",
            request_id="request-1",
            diagnostic="line one\nline two\ttabbed\x00\u0007 secret=abc123 sk-live-1234567890",
            secrets=("abc123",),
        )
    finally:
        logger.remove(sink_id)

    assert len(records) == 1
    record = records[0].rstrip("\n")
    assert "\n" not in record
    assert "\t" not in record
    assert "component=inference" in record
    assert "operation=generation" in record
    assert "kind=rejected" in record
    assert "status=402" in record
    assert "session=session-1" in record
    assert "turn=turn-1" in record
    assert "request=request-1" in record
    assert "line one line two tabbed" in record
    assert "abc123" not in record
    assert "sk-live-1234567890" not in record
    assert len(record) < 1200


def test_report_is_bounded() -> None:
    enable_server_error_reporting()
    records, sink_id = _capture()
    try:
        report_server_error("http", "request", kind="server_error", diagnostic="x" * 10_000)
    finally:
        logger.remove(sink_id)

    record = records[0].rstrip("\n")
    assert len(record) < 1200
    assert record.endswith("...")


def test_wrapped_failure_is_reported_once() -> None:
    enable_server_error_reporting()
    records, sink_id = _capture()
    try:
        cause = RuntimeError("underlying")
        wrapper = RuntimeError("outer")
        wrapper.__cause__ = cause
        assert report_server_error("storage", "database", error=cause) is True
        assert report_server_error("storage", "database", error=wrapper) is False
    finally:
        logger.remove(sink_id)

    assert len(records) == 1
    assert "RuntimeError" in records[0]


def test_marked_error_is_not_reported_again() -> None:
    enable_server_error_reporting()
    records, sink_id = _capture()
    try:
        error = RuntimeError("already handled")
        mark_error_reported(error)
        assert error_already_reported(error)
        assert report_server_error("runtime", "turn", error=error) is False
    finally:
        logger.remove(sink_id)

    assert records == []


def test_control_signals_produce_no_record() -> None:
    enable_server_error_reporting()
    records, sink_id = _capture()
    try:

        async def cancelled() -> None:
            raise asyncio.CancelledError

        try:
            asyncio.run(cancelled())
        except asyncio.CancelledError as exc:
            assert report_server_error("runtime", "turn", error=exc) is False
    finally:
        logger.remove(sink_id)

    assert records == []


def test_reporting_is_disabled_by_default() -> None:
    assert server_error_reporting_enabled() is False
    records, sink_id = _capture()
    try:
        assert report_server_error("runtime", "turn", kind="failed") is False
    finally:
        logger.remove(sink_id)

    assert records == []


def test_safe_diagnostic_normalizes_and_redacts_explicit_secret() -> None:
    text = safe_diagnostic(
        "https://user:password@example.test\nAuthorization: Bearer top-secret",
        secrets=("top-secret",),
    )
    assert text is not None
    assert "\n" not in text
    assert "password" not in text
    assert "top-secret" not in text
    assert "[redacted]" in text


def test_file_sink_contains_one_physical_error_line(tmp_path) -> None:
    from aodev_core.logging import setup_logging

    path = tmp_path / "aodev.log"
    setup_logging(path, level="INFO")
    enable_server_error_reporting()
    try:
        report_server_error(
            "inference",
            "generation",
            kind="server_error",
            status=500,
            diagnostic="first line\r\nsecond line\x00third",
        )
    finally:
        logger.remove()

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "| ERROR |" in lines[0]
    assert "first line second line third" in lines[0]


def test_error_records_respect_the_configured_level(tmp_path) -> None:
    from aodev_core.logging import setup_logging

    path = tmp_path / "aodev.log"
    setup_logging(path, level="CRITICAL")
    enable_server_error_reporting()
    try:
        report_server_error("runtime", "turn", kind="failed")
    finally:
        logger.remove()

    assert path.read_text(encoding="utf-8") == ""
