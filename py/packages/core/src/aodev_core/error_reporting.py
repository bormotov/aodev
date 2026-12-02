"""Server-scoped operational error reporting.

The HTTP server reports every failed operation exactly once as one bounded,
single-line ``ERROR`` record through the configured Loguru sinks. Reports are
opt-in per process: the standalone CLI keeps its existing warning behaviour by
leaving reporting disabled. Backend and storage boundaries use
:func:`report_server_error` before translating a failure; a private marker on
the exception carries the "already reported" identity across layers so a
wrapping handler does not emit a second record.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from loguru import logger

MAX_DIAGNOSTIC_CHARS = 500
MAX_FIELD_CHARS = 160
_REPORTED_ATTRIBUTE = "_aodev_server_error_reported"
_CONTEXT: ContextVar[Mapping[str, str | None] | None] = ContextVar(
    "aodev_server_error_context", default=None
)

_reported = False


@contextmanager
def server_error_context(
    *,
    request_id: str | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    backend_id: str | None = None,
) -> Iterator[None]:
    """Attach correlation identifiers to reports emitted in this context."""

    current = dict(_CONTEXT.get() or {})
    for key, value in (
        ("request_id", request_id),
        ("session_id", session_id),
        ("turn_id", turn_id),
        ("backend_id", backend_id),
    ):
        if value is not None:
            current[key] = value
    token = _CONTEXT.set(current)
    try:
        yield
    finally:
        _CONTEXT.reset(token)


def enable_server_error_reporting() -> None:
    """Enable server failure records for the current process."""

    global _reported
    _reported = True


def disable_server_error_reporting() -> None:
    """Disable server failure records (used by CLI paths and tests)."""

    global _reported
    _reported = False


def server_error_reporting_enabled() -> bool:
    """Whether failures should be written as server ``ERROR`` records."""

    return _reported


def mark_error_reported(error: BaseException | None) -> None:
    """Remember that ``error`` already produced its one server error record."""

    if error is not None:
        try:
            setattr(error, _REPORTED_ATTRIBUTE, True)
        except (AttributeError, TypeError):  # pragma: no cover - exotic exceptions
            pass


def _exception_chain(error: BaseException) -> Iterable[BaseException]:
    """Yield ``error`` and its explicit/implicit causes without cycling."""

    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        cause = current.__cause__
        if cause is not None:
            current = cause
        elif not current.__suppress_context__:
            current = current.__context__
        else:
            current = None


def error_already_reported(error: BaseException | None) -> bool:
    """True when this failure or one of its causes has a server error record."""

    if error is None:
        return False
    return any(getattr(item, _REPORTED_ATTRIBUTE, False) for item in _exception_chain(error))


def _is_control_signal(error: BaseException) -> bool:
    """Iteration and cancellation signals are not failures."""

    import asyncio

    return isinstance(
        error,
        (asyncio.CancelledError, StopAsyncIteration, StopIteration, GeneratorExit),
    ) or not isinstance(error, Exception)


_SECRET_PATTERNS = (
    (re.compile(r"(?i)(bearer\s+)[^\s,;]+"), r"\1[redacted]"),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|access[_-]?token|auth[_-]?token|token|password|secret)"
            r"\s*[:=]\s*)[^\s,;]+"
        ),
        r"\1[redacted]",
    ),
    (re.compile(r"(://[^/\s:@]+:)[^@\s]+@"), r"\1[redacted]@"),
    (re.compile(r"\b(sk-[A-Za-z0-9_.-]{8,})\b"), "[redacted]"),
)


def _redact(text: str, secrets: Iterable[str]) -> str:
    for secret in sorted((item for item in secrets if item), key=len, reverse=True):
        if secret in text:
            text = text.replace(secret, "[redacted]")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def normalize_text(value: Any, *, limit: int = MAX_DIAGNOSTIC_CHARS) -> str | None:
    """Return bounded single-line printable text, or None when unusable."""

    if value is None:
        return None
    try:
        text = value if isinstance(value, str) else str(value)
    except Exception:  # noqa: BLE001 - diagnostics must never raise
        return None
    text = "".join(" " if ord(char) < 32 or ord(char) == 127 else char for char in text)
    text = " ".join(text.split())
    if not text:
        return None
    if len(text) > limit:
        text = text[: max(0, limit - 3)].rstrip() + "..."
    return text


def safe_diagnostic(
    value: Any,
    *,
    secrets: Iterable[str] = (),
    limit: int = MAX_DIAGNOSTIC_CHARS,
) -> str | None:
    """Normalize external diagnostic text and redact resolved credentials."""

    text = normalize_text(value, limit=limit)
    if text is None:
        return None
    return normalize_text(_redact(text, secrets), limit=limit)


def diagnostic_from_mapping(
    payload: Any,
    *,
    secrets: Iterable[str] = (),
    include_message: bool = True,
) -> str | None:
    """Extract recognized safe diagnostic fields from a provider error body.

    Only known identifiers and an optional provider message are considered;
    arbitrary fields and raw payloads are never echoed. The caller decides
    whether the provider message is considered safe for its adapter.
    """

    if not isinstance(payload, Mapping):
        return None
    error = payload.get("error")
    source = error if isinstance(error, Mapping) else payload
    parts: list[str] = []
    for key in ("status", "status_code", "code", "type", "error_code", "error_type"):
        value = source.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (str, int)):
            text = safe_diagnostic(value, limit=80)
            if text is not None:
                parts.append(f"{key}={text}")
    if include_message:
        message = source.get("message")
        if isinstance(message, str):
            text = safe_diagnostic(message, secrets=secrets)
            if text is not None:
                parts.append(f"message={text}")
    return " ".join(parts) or None


def _field(value: Any, *, limit: int = MAX_FIELD_CHARS) -> str:
    text = normalize_text(value, limit=limit)
    return text if text is not None else "-"


def report_server_error(
    component: str,
    operation: str,
    *,
    error: BaseException | None = None,
    kind: str | None = None,
    status: int | None = None,
    diagnostic: Any = None,
    backend_id: str | None = None,
    request_id: str | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    secrets: Iterable[str] = (),
) -> bool:
    """Write one server failure record, unless disabled or already reported.

    Returns True when a record was written.
    """

    if not _reported:
        return False
    if error is not None:
        if _is_control_signal(error) or error_already_reported(error):
            return False

    context = _CONTEXT.get() or {}
    backend_id = backend_id if backend_id is not None else context.get("backend_id")
    request_id = request_id if request_id is not None else context.get("request_id")
    session_id = session_id if session_id is not None else context.get("session_id")
    turn_id = turn_id if turn_id is not None else context.get("turn_id")

    kind_value = kind
    status_value = status
    diagnostic_value = diagnostic
    if error is not None:
        if kind_value is None:
            candidate = getattr(error, "kind", None)
            kind_value = getattr(candidate, "value", candidate)
        if status_value is None:
            candidate_status = getattr(error, "status_code", None)
            if isinstance(candidate_status, int):
                status_value = candidate_status
        if diagnostic_value is None:
            diagnostic_value = getattr(error, "diagnostic", None)
            if diagnostic_value is None:
                # Backend and storage details are built from safe metadata;
                # arbitrary exception text may echo content and is not used.
                diagnostic_value = getattr(error, "detail", None)

    error_class = type(error).__name__ if error is not None else "Failure"
    parts = [
        f"component={_field(component)}",
        f"operation={_field(operation)}",
        f"error={_field(error_class)}",
        f"kind={_field(kind_value)}" if kind_value is not None else None,
        f"status={_field(status_value)}" if status_value is not None else None,
        f"backend={_field(backend_id)}" if backend_id is not None else None,
        f"request={_field(request_id)}" if request_id is not None else None,
        f"session={_field(session_id)}" if session_id is not None else None,
        f"turn={_field(turn_id)}" if turn_id is not None else None,
    ]
    text = "server failure " + " ".join(part for part in parts if part is not None)
    detail = safe_diagnostic(diagnostic_value, secrets=secrets)
    if detail is not None:
        text += f" detail={detail}"
    logger.bind(
        session_id=session_id or "-",
        turn_id=turn_id or "-",
        request_id=request_id or "-",
    ).error(text)
    mark_error_reported(error)
    return True


def report_backend_failure(
    backend_id: str,
    operation: str,
    error: BaseException,
    *,
    component: str = "inference",
    secrets: Iterable[str] = (),
) -> bool:
    """Report a backend failure once, or keep the CLI's warning outside the server."""

    if server_error_reporting_enabled():
        return report_server_error(
            component,
            operation,
            error=error,
            backend_id=backend_id,
            secrets=secrets,
        )
    kind = getattr(error, "kind", None)
    kind_value = getattr(kind, "value", kind)
    logger.warning(
        "{} failure backend={} operation={} kind={}",
        component,
        _field(backend_id),
        _field(operation),
        _field(kind_value),
    )
    return False
