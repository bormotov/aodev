"""OpenRouter Chat Completions and model discovery over HTTP."""

from __future__ import annotations

import asyncio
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
from aodev_inference.chat_completions_config import DEFAULT_CONNECT_TIMEOUT, DEFAULT_READ_TIMEOUT
from aodev_inference.model_selection import (
    model_reference,
    require_catalog_model,
    unset_default_status,
)
from aodev_inference.openrouter.streaming import StreamState, sse_data
from aodev_inference.openrouter.wire import provider_error

_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterBackend:
    """Stateless chat with client tools and provider-reported token usage."""

    supports_tools = True
    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=True)

    def __init__(
        self,
        *,
        backend_id: str,
        api_key: str,
        model: str | None = None,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = DEFAULT_READ_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._backend_id = backend_id
        self._api_key = api_key
        self._model = model
        self._timeout = httpx.Timeout(
            connect=connect_timeout,
            read=read_timeout,
            write=connect_timeout,
            pool=connect_timeout,
        )
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        key = self._api_key
        if not key or any(not 33 <= ord(character) <= 126 for character in key):
            raise BackendError(BackendErrorKind.REJECTED, "OpenRouter API key is invalid")
        return httpx.AsyncClient(
            base_url=_BASE_URL,
            headers={"Authorization": f"Bearer {key}"},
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
            body["provider"] = {"require_parameters": True}
        return body

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        try:
            body = self._request_body(request)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "generation", exc, secrets=(self._api_key,))
            raise
        started = monotonic()
        state = StreamState()
        retried_provider_404 = False
        try:
            while True:
                async with (
                    self._client() as client,
                    client.stream("POST", "chat/completions", json=body) as response,
                ):
                    if not response.is_success:
                        await response.aread()
                        error = _response_error(response, chat=True)
                        if _retryable_provider_404(error) and not retried_provider_404:
                            retried_provider_404 = True
                            await asyncio.sleep(0.25)
                            continue
                        raise error
                    async for payload in sse_data(response.aiter_lines()):
                        if payload == "[DONE]":
                            break
                        for delta in state.accept(payload):
                            yield delta
                    else:
                        raise BackendError(
                            BackendErrorKind.BAD_RESPONSE,
                            "OpenRouter stream ended without [DONE]",
                        )
                break
            finish, calls = state.finish()
        except BackendError as exc:
            if exc.kind is BackendErrorKind.MODEL_NOT_FOUND:
                reference = model_reference(body["model"], secret=self._api_key)
                error = BackendError(
                    exc.kind,
                    f"OpenRouter could not access model {reference}. Check the model catalog.",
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
            "openrouter stream done backend={} duration_ms={} finish_reason={} "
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
        """Return exact catalog IDs for models with text input and output."""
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
                if not isinstance(await _get_data(client, "key"), dict):
                    raise BackendError(
                        BackendErrorKind.BAD_RESPONSE, "OpenRouter key metadata must be an object"
                    )
                models = await self._list_models(client)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "readiness", exc, secrets=(self._api_key,))
            return BackendStatus(
                ok=False,
                detail=f"Could not check OpenRouter default model {reference}. {exc.detail}",
            )
        if self._model not in models:
            detail = (
                f"OpenRouter default model {reference} is absent from the catalog. "
                "Verify the model ID or change the backend default."
            )
            report_backend_failure(
                self._backend_id,
                "readiness",
                BackendError(BackendErrorKind.MODEL_NOT_FOUND, detail),
                secrets=(self._api_key,),
            )
            return BackendStatus(ok=False, detail=detail)
        return BackendStatus(ok=True, detail=f"OpenRouter default model {reference} is available")

    async def _list_models(self, client: httpx.AsyncClient) -> tuple[str, ...]:
        entries = await _get_data(
            client, "models", params={"input_modalities": "text", "output_modalities": "text"}
        )
        if not isinstance(entries, list):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "OpenRouter catalog needs a data list"
            )
        ids: set[str] = set()
        for entry in entries:
            model_id = entry.get("id") if isinstance(entry, dict) else None
            if not isinstance(model_id, str) or not model_id.strip():
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE, "OpenRouter catalog entry is missing a model id"
                )
            ids.add(model_id)
        return tuple(sorted(ids))


async def _get_data(
    client: httpx.AsyncClient, path: str, *, params: dict[str, str] | None = None
) -> Any:
    try:
        response = await client.get(path, params=params)
    except httpx.HTTPError as exc:
        raise _transport_error(exc) from None
    if not response.is_success:
        raise _response_error(response)
    try:
        document = response.json()
    except (ValueError, RecursionError):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE, "OpenRouter metadata response is invalid JSON"
        ) from None
    if not isinstance(document, dict):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, "OpenRouter metadata must be an object")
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


def _retryable_provider_404(error: BackendError) -> bool:
    """OpenRouter sometimes wraps a temporary upstream outage as a generic 404."""

    return (
        error.status_code == 404
        and error.kind is BackendErrorKind.REJECTED
        and error.diagnostic is not None
        and "message=Provider returned error" in error.diagnostic
    )


def _transport_error(exc: httpx.HTTPError) -> BackendError:
    if isinstance(exc, httpx.TimeoutException):
        return BackendError(BackendErrorKind.TIMEOUT, "OpenRouter request timed out")
    if isinstance(exc, (httpx.RemoteProtocolError, httpx.DecodingError)):
        return BackendError(
            BackendErrorKind.BAD_RESPONSE, "OpenRouter response was interrupted or invalid"
        )
    return BackendError(BackendErrorKind.UNAVAILABLE, "OpenRouter connection failed")
