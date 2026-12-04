"""Translate OpenRouter errors without exposing upstream details."""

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
}
_DETAILS = {
    BackendErrorKind.BAD_RESPONSE: "OpenRouter returned an unexpected HTTP status",
    BackendErrorKind.CONTEXT_LENGTH_EXCEEDED: "OpenRouter request exceeds the model context length",
    BackendErrorKind.MODEL_NOT_FOUND: "OpenRouter model not found",
    BackendErrorKind.RATE_LIMITED: "OpenRouter rate limit exceeded",
    BackendErrorKind.REJECTED: "OpenRouter rejected the request",
    BackendErrorKind.SERVER_ERROR: "OpenRouter service reported an error",
    BackendErrorKind.TIMEOUT: "OpenRouter request timed out",
    BackendErrorKind.UNAVAILABLE: "OpenRouter service is unavailable",
}


def provider_error(error: Any, *, status: int | None = None, chat: bool = False) -> BackendError:
    code = error.get("code") if isinstance(error, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    if isinstance(code, str):
        if kind := _CODE_KINDS.get(code):
            return BackendError(
                kind, _DETAILS[kind], status_code=status, diagnostic=_diagnostic(error, status)
            )
    if type(code) is int and 400 <= code <= 599 and status is None:
        status = code
    if status == 404 and chat:
        if isinstance(message, str) and message.lower().startswith(
            "no endpoints found that support tool use"
        ):
            return BackendError(
                BackendErrorKind.REJECTED,
                "OpenRouter model has no endpoint that supports tools",
                status,
                diagnostic=_diagnostic(error, status),
            )
        return BackendError(
            BackendErrorKind.REJECTED,
            "OpenRouter returned HTTP 404 for the chat request. Verify the model ID "
            "and that it has an endpoint available to this request.",
            status,
            diagnostic=_diagnostic(error, status),
        )
    if status == 401:
        return BackendError(
            BackendErrorKind.REJECTED,
            "OpenRouter rejected the API key",
            status,
            diagnostic=_diagnostic(error, status),
        )
    if status == 402:
        return BackendError(
            BackendErrorKind.REJECTED,
            "OpenRouter requires available credits",
            status,
            diagnostic=_diagnostic(error, status),
        )
    if status == 403:
        return BackendError(
            BackendErrorKind.REJECTED,
            "OpenRouter denied access (HTTP 403). Verify API key permissions.",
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
    message = error.get("message")
    if isinstance(message, str) and message.strip():
        text = " ".join(message.split())[:300]
        parts.append(f"message={text}")
    return " ".join(parts) or None
