"""OpenCode inference gateway: chat completions and model discovery over HTTP."""

from __future__ import annotations

from collections.abc import AsyncIterator
from time import monotonic
from typing import Any

import httpx
from aodev_core.domain import (
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.error_reporting import report_backend_failure
from aodev_core.errors import BackendError, BackendErrorKind
from loguru import logger

from aodev_inference.chat_completions import chat_messages, chat_tools
from aodev_inference.model_selection import (
    model_reference,
    require_catalog_model,
    unset_default_status,
)
from aodev_inference.opencode.config import (
    DEFAULT_BASE_URL,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
)
from aodev_inference.opencode.streaming import StreamState, sse_data
from aodev_inference.opencode.wire import provider_error

_NON_CHAT_TYPES = frozenset(
    {
        "image",
        "images",
        "video",
        "videos",
        "embedding",
        "embeddings",
        "transcription",
        "speech",
        "audio",
    }
)


class OpenCodeBackend:
    """Stateless chat with client tools and provider-reported token usage."""

    supports_tools = True
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=True)

    def __init__(
        self,
        *,
        backend_id: str,
        api_key: str,
        model: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = DEFAULT_READ_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._backend_id = backend_id
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/") + "/"
        self._timeout = httpx.Timeout(
            connect=connect_timeout,
            read=read_timeout,
            write=connect_timeout,
            pool=connect_timeout,
        )
        self._transport = transport

    def _client(self, session_id: str | None = None) -> httpx.AsyncClient:
        key = self._api_key
        if not key or any(not 33 <= ord(character) <= 126 for character in key):
            raise BackendError(BackendErrorKind.REJECTED, "OpenCode API key is invalid")
        headers = {"Authorization": f"Bearer {key}"}
        if session_id:
            headers["x-opencode-session"] = session_id
        return httpx.AsyncClient(
            base_url=self._base_url,
            headers=headers,
            transport=self._transport,
            follow_redirects=False,
            timeout=self._timeout,
        )

    def _request_body(self, request: CompletionRequest) -> dict[str, Any]:
        model = require_catalog_model(request.model, self._model)
        body: dict[str, Any] = {
            "model": model,
            "messages": chat_messages(request.messages),
            "stream": True,
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.max_tokens is not None:
            body["max_completion_tokens"] = request.max_tokens
        if request.tools:
            body["tools"] = chat_tools(request.tools)
        return body

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        try:
            body = self._request_body(request)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "generation", exc, secrets=(self._api_key,))
            raise
        started = monotonic()
        state = StreamState()
        try:
            async with (
                self._client(request.conversation_id) as client,
                client.stream("POST", "openai/v1/chat/completions", json=body) as response,
            ):
                if not response.is_success:
                    await response.aread()
                    raise _response_error(response, chat=True)
                async for payload in sse_data(response.aiter_lines()):
                    if payload == "[DONE]":
                        break
                    for delta in state.accept(payload):
                        yield delta
                else:
                    raise BackendError(
                        BackendErrorKind.BAD_RESPONSE, "OpenCode stream ended without [DONE]"
                    )
            finish, calls = state.finish()
        except BackendError as exc:
            if exc.kind is BackendErrorKind.MODEL_NOT_FOUND:
                reference = model_reference(body["model"], secret=self._api_key)
                error = BackendError(
                    exc.kind,
                    f"OpenCode could not access model {reference}. Check the model catalog.",
                    status_code=exc.status_code,
                    diagnostic=exc.diagnostic,
                )
                report_backend_failure(
                    self._backend_id, "generation", error, secrets=(self._api_key,)
                )
                raise error from None
            report_backend_failure(self._backend_id, "generation", exc, secrets=(self._api_key,))
            raise
        except httpx.HTTPError as exc:
            error = _transport_error(exc)
            report_backend_failure(self._backend_id, "generation", error, secrets=(self._api_key,))
            raise error from None

        for call in calls:
            yield ToolCallChunk(call)
        logger.info(
            "opencode stream done backend={} duration_ms={} finish_reason={} "
            "prompt_tokens={} completion_tokens={}",
            self._backend_id,
            int((monotonic() - started) * 1000),
            finish,
            state.usage.prompt_tokens if state.usage else None,
            state.usage.completion_tokens if state.usage else None,
        )
        yield Done(finish_reason=finish, usage=state.usage, model=state.model)

    async def aclose(self) -> None:
        """Requests own their HTTP clients."""

    async def list_models(self) -> tuple[str, ...]:
        """Return exact catalog IDs for chat models."""
        try:
            async with self._client() as client:
                return await self._list_models(client)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "model_catalog", exc, secrets=(self._api_key,))
            raise

    async def check(self, load: bool = False) -> BackendStatus:
        if not self._model:
            return unset_default_status()
        reference = model_reference(self._model, secret=self._api_key)
        try:
            async with self._client() as client:
                models = await self._list_models(client)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "readiness", exc, secrets=(self._api_key,))
            return BackendStatus(
                ok=False,
                detail=f"Could not check OpenCode default model {reference}. {exc.detail}",
            )
        if self._model not in models:
            detail = (
                f"OpenCode default model {reference} is absent from the catalog. "
                "Verify the model ID or change the backend default."
            )
            report_backend_failure(
                self._backend_id,
                "readiness",
                BackendError(BackendErrorKind.MODEL_NOT_FOUND, detail),
                secrets=(self._api_key,),
            )
            return BackendStatus(ok=False, detail=detail)
        return BackendStatus(ok=True, detail=f"OpenCode default model {reference} is available")

    async def _list_models(self, client: httpx.AsyncClient) -> tuple[str, ...]:
        entries = await _get_data(client, "v1/models")
        if not isinstance(entries, list):
            raise BackendError(BackendErrorKind.BAD_RESPONSE, "OpenCode catalog needs a data list")
        ids: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE, "OpenCode catalog entry must be an object"
                )
            entry_type = entry.get("type")
            if isinstance(entry_type, str) and entry_type.strip().lower() in _NON_CHAT_TYPES:
                continue
            model_id = entry.get("id")
            if not isinstance(model_id, str) or not model_id.strip():
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE, "OpenCode catalog entry is missing a model id"
                )
            ids.add(model_id)
        return tuple(sorted(ids))


async def _get_data(client: httpx.AsyncClient, path: str) -> Any:
    try:
        response = await client.get(path)
    except httpx.HTTPError as exc:
        raise _transport_error(exc) from None
    if not response.is_success:
        raise _response_error(response)
    try:
        document = response.json()
    except (ValueError, RecursionError):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE, "OpenCode metadata response is invalid JSON"
        ) from None
    if not isinstance(document, dict):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, "OpenCode metadata must be an object")
    if document.get("error") is not None:
        raise provider_error(document["error"])
    return document.get("data")


def _response_error(response: httpx.Response, *, chat: bool = False) -> BackendError:
    try:
        data = response.json()
    except (ValueError, RecursionError):
        data = None
    error = data.get("error") if isinstance(data, dict) else None
    return provider_error(error, status=response.status_code, chat=chat)


def _transport_error(exc: httpx.HTTPError) -> BackendError:
    if isinstance(exc, httpx.TimeoutException):
        return BackendError(BackendErrorKind.TIMEOUT, "OpenCode request timed out")
    if isinstance(exc, (httpx.RemoteProtocolError, httpx.DecodingError)):
        return BackendError(
            BackendErrorKind.BAD_RESPONSE, "OpenCode response was interrupted or invalid"
        )
    return BackendError(BackendErrorKind.UNAVAILABLE, "OpenCode connection failed")
