"""Translate OpenCode gateway errors without exposing upstream details."""

from __future__ import annotations

from typing import Any

from aodev_core.errors import BackendError, BackendErrorKind

_HTTP_KINDS = {
    400: BackendErrorKind.REJECTED,
    401: BackendErrorKind.REJECTED,
    402: BackendErrorKind.REJECTED,
    403: BackendErrorKind.REJECTED,
    408: BackendErrorKind.TIMEOUT,
    413: BackendErrorKind.CONTEXT_LENGTH_EXCEEDED,
    429: BackendErrorKind.RATE_LIMITED,
    503: BackendErrorKind.UNAVAILABLE,
}
_CODE_KINDS = {
    "context_length_exceeded": BackendErrorKind.CONTEXT_LENGTH_EXCEEDED,
    "model_not_found": BackendErrorKind.MODEL_NOT_FOUND,
    "rate_limited": BackendErrorKind.RATE_LIMITED,
    "rate_limit_exceeded": BackendErrorKind.RATE_LIMITED,
}
_DETAILS = {
    BackendErrorKind.BAD_RESPONSE: "OpenCode returned an unexpected HTTP status",
    BackendErrorKind.CONTEXT_LENGTH_EXCEEDED: "OpenCode request exceeds the model context length",
    BackendErrorKind.MODEL_NOT_FOUND: "OpenCode model not found",
    BackendErrorKind.RATE_LIMITED: "OpenCode rate limit exceeded",
    BackendErrorKind.REJECTED: "OpenCode rejected the request",
    BackendErrorKind.SERVER_ERROR: "OpenCode service reported an error",
    BackendErrorKind.TIMEOUT: "OpenCode request timed out",
    BackendErrorKind.UNAVAILABLE: "OpenCode service is unavailable",
}


def provider_error(error: Any, *, status: int | None = None, chat: bool = False) -> BackendError:
    code = error.get("code") if isinstance(error, dict) else None
    if isinstance(code, str):
        if kind := _CODE_KINDS.get(code):
            return BackendError(
                kind, _DETAILS[kind], status_code=status, diagnostic=_diagnostic(error, status)
            )
    if type(code) is int and 400 <= code <= 599 and status is None:
        status = code
    if status == 404 and chat:
        return BackendError(
            BackendErrorKind.MODEL_NOT_FOUND,
            _DETAILS[BackendErrorKind.MODEL_NOT_FOUND],
            status,
            diagnostic=_diagnostic(error, status),
        )
    if status == 401:
        return BackendError(
            BackendErrorKind.REJECTED,
            "OpenCode rejected the API key",
            status,
            diagnostic=_diagnostic(error, status),
        )
    if status == 403:
        return BackendError(
            BackendErrorKind.REJECTED,
            "OpenCode denied access (HTTP 403). Verify API key permissions.",
            status,
            diagnostic=_diagnostic(error, status),
        )
    if status is None:
        kind = BackendErrorKind.SERVER_ERROR
    else:
        kind = _HTTP_KINDS.get(status)
        if kind is None:
            if 400 <= status < 500:
                kind = BackendErrorKind.REJECTED
            elif status >= 500:
                kind = BackendErrorKind.SERVER_ERROR
            else:
                kind = BackendErrorKind.BAD_RESPONSE
    return BackendError(
        kind, _DETAILS[kind], status_code=status, diagnostic=_diagnostic(error, status)
    )


def _diagnostic(error: Any, status: int | None) -> str | None:
    """Safe structured metadata from a provider error envelope."""

    if not isinstance(error, dict):
        return f"status={status}" if status is not None else None
    parts: list[str] = []
    if status is not None:
        parts.append(f"status={status}")
    for key in ("code", "type"):
        value = error.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (str, int)):
            parts.append(f"{key}={value}")
    return " ".join(parts) or None
