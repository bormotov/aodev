"""Reflection HTTP inference backend: streaming SSE over httpx."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from time import monotonic
from typing import Any
from urllib.parse import quote

import httpx
from aodev_core.domain import (
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    ReasoningDelta,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
    Usage,
)
from aodev_core.error_reporting import (
    diagnostic_from_mapping,
    report_backend_failure,
    safe_diagnostic,
)
from aodev_core.errors import BackendError, BackendErrorKind
from loguru import logger

from aodev_inference.model_selection import (
    model_reference,
    require_catalog_model,
    unset_default_status,
)
from aodev_inference.reflection.config import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
)
from aodev_inference.reflection.mapping import (
    has_assistant_history,
    messages_to_reflection,
    tools_to_reflection,
)

DEFAULT_BASE_URL = "https://api.reflection.ai/openai/v1"

# Fixed local diagnostics: public details never embed provider payloads.
_DETAILS = {
    BackendErrorKind.MODEL_NOT_FOUND: "Reflection model not found",
    BackendErrorKind.CONTEXT_LENGTH_EXCEEDED: "Reflection request exceeds the model context length",
    BackendErrorKind.RATE_LIMITED: "Reflection rate limit exceeded",
    BackendErrorKind.UNAVAILABLE: "Reflection service unavailable",
    BackendErrorKind.REJECTED: "Reflection request rejected",
    BackendErrorKind.SERVER_ERROR: "Reflection server error",
}


class ReflectionBackend:
    """Streams Reflection chat completions and discovers models over HTTP."""

    supports_tools = True

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=True)

    def __init__(
        self,
        *,
        backend_id: str,
        model: str | None = None,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = DEFAULT_READ_TIMEOUT,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._backend_id = backend_id
        self._model = model
        self._connect_timeout = connect_timeout
        self._read_timeout = read_timeout
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def _headers(self, request: CompletionRequest) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._api_key is not None:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if has_assistant_history(request.messages):
            headers["Reflection-Missing-Reasoning-Strategy"] = "auto"
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self._transport,
            follow_redirects=False,
            timeout=httpx.Timeout(
                connect=self._connect_timeout,
                read=self._read_timeout,
                write=self._connect_timeout,
                pool=self._connect_timeout,
            ),
        )

    def _build_request(self, request: CompletionRequest) -> dict[str, Any]:
        model = require_catalog_model(request.model, self._model)
        body: dict[str, Any] = {
            "model": model,
            "messages": messages_to_reflection(request.messages),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.max_tokens is not None:
            body["max_completion_tokens"] = request.max_tokens
        tools = tools_to_reflection(request.tools)
        if tools:
            body["tools"] = tools
        return body

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        try:
            body = self._build_request(request)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "generation", exc, secrets=(self._api_key,))
            raise
        headers = self._headers(request)
        logger.info(
            "reflection stream start backend={} model={} messages={} tools={}",
            self._backend_id,
            body["model"],
            len(request.messages),
            len(request.tools),
        )
        started = monotonic()
        try:
            async with self._client() as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    json=body,
                    headers=headers,
                ) as response:
                    await self._raise_for_status(response, body["model"])
                    finish_reason: str | None = None
                    usage: Usage | None = None
                    model: str | None = None
                    fragments: dict[int, dict[str, str]] = {}
                    seen_done = False
                    async for line in response.aiter_lines():
                        payload = _data_payload(line)
                        if payload is None:
                            continue
                        if payload == "[DONE]":
                            seen_done = True
                            break
                        data = _decode_object(payload, "stream event")
                        error = data.get("error")
                        if isinstance(error, Mapping):
                            raise self._classify_in_stream_error(error, body["model"])
                        model = _string(data.get("model")) or model
                        choice = _first_choice(data)
                        delta = choice.get("delta") if isinstance(choice, Mapping) else None
                        if isinstance(delta, Mapping):
                            content = delta.get("content")
                            if isinstance(content, str) and content:
                                yield TextDelta(content, incremental=True)
                            reasoning = delta.get("reasoning_content")
                            if isinstance(reasoning, str) and reasoning:
                                yield ReasoningDelta(reasoning, incremental=True)
                            calls = delta.get("tool_calls")
                            if isinstance(calls, list):
                                _accumulate_tool_fragments(fragments, calls)
                            elif calls is not None:
                                raise BackendError(
                                    BackendErrorKind.BAD_RESPONSE,
                                    "Reflection tool_calls must be a list",
                                )
                        if isinstance(choice, Mapping):
                            reason = choice.get("finish_reason")
                            if isinstance(reason, str) and reason:
                                finish_reason = reason
                        raw_usage = data.get("usage")
                        if raw_usage is not None:
                            if not isinstance(raw_usage, Mapping):
                                raise BackendError(
                                    BackendErrorKind.BAD_RESPONSE,
                                    "Reflection usage must be an object",
                                )
                            usage = _usage_from(raw_usage)
                    if not seen_done or finish_reason is None:
                        raise BackendError(
                            BackendErrorKind.BAD_RESPONSE,
                            "Reflection stream ended without a finish and [DONE]",
                        )
                    for call in _validated_tool_calls(fragments):
                        yield ToolCallChunk(call)
                    logger.info(
                        "reflection stream done backend={} duration_ms={} finish_reason={} "
                        "prompt_tokens={} completion_tokens={}",
                        self._backend_id,
                        int((monotonic() - started) * 1000),
                        finish_reason,
                        usage.prompt_tokens if usage else None,
                        usage.completion_tokens if usage else None,
                    )
                    yield Done(finish_reason=finish_reason, usage=usage, model=model)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "generation", exc, secrets=(self._api_key,))
            raise
        except httpx.TimeoutException as exc:
            error = BackendError(
                BackendErrorKind.TIMEOUT,
                "Reflection request timed out",
                diagnostic="transport=timeout",
            )
            report_backend_failure(self._backend_id, "generation", error, secrets=(self._api_key,))
            raise error from exc
        except httpx.ConnectError as exc:
            error = BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Cannot connect to Reflection. Verify the configured endpoint.",
                diagnostic="transport=connect",
            )
            report_backend_failure(self._backend_id, "generation", error, secrets=(self._api_key,))
            raise error from exc
        except httpx.RemoteProtocolError as exc:
            error = BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "Reflection stream terminated unexpectedly",
                diagnostic="transport=remote_protocol",
            )
            report_backend_failure(self._backend_id, "generation", error, secrets=(self._api_key,))
            raise error from exc
        except httpx.HTTPError as exc:
            error = BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Reflection transport failed. Verify the configured endpoint.",
                diagnostic="transport=http_error",
            )
            report_backend_failure(self._backend_id, "generation", error, secrets=(self._api_key,))
            raise error from exc

    async def list_models(self) -> tuple[str, ...]:
        """Read exact model identifiers from the Reflection catalog."""

        try:
            return await self._list_models()
        except BackendError as exc:
            report_backend_failure(self._backend_id, "model_catalog", exc, secrets=(self._api_key,))
            raise

    async def _list_models(self) -> tuple[str, ...]:
        try:
            async with self._client() as client:
                response = await client.get(
                    f"{self._base_url}/models", headers=self._auth_headers()
                )
        except httpx.TimeoutException:
            raise BackendError(
                BackendErrorKind.TIMEOUT,
                "Reflection catalog timed out",
                diagnostic="transport=timeout",
            ) from None
        except httpx.ConnectError:
            raise BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Cannot connect to Reflection. Verify the configured endpoint.",
                diagnostic="transport=connect",
            ) from None
        except httpx.HTTPError:
            raise BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Reflection transport failed. Verify the configured endpoint.",
                diagnostic="transport=http_error",
            ) from None

        if response.status_code >= 400:
            kind, detail, diagnostic = self._classify_status(response)
            raise BackendError(
                kind,
                detail,
                status_code=response.status_code,
                diagnostic=diagnostic,
            )
        try:
            data = response.json()
        except ValueError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Reflection catalog is not valid JSON"
            ) from None
        entries = data.get("data") if isinstance(data, Mapping) else None
        if not isinstance(entries, list):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Reflection catalog needs a data list"
            )
        names: set[str] = set()
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE,
                    "Reflection catalog contains an invalid entry",
                )
            model_id = entry.get("id")
            if not isinstance(model_id, str) or not model_id:
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE,
                    "Reflection catalog entry is missing an id",
                )
            names.add(model_id)
        return tuple(sorted(names))

    async def check(self, load: bool = False) -> BackendStatus:
        if not self._model:
            return unset_default_status()
        reference = model_reference(self._model, secret=self._api_key)
        url = f"{self._base_url}/models/{quote(self._model, safe='')}"

        def failed(
            detail: str,
            kind: BackendErrorKind,
            *,
            status: int | None = None,
            diagnostic: str | None = None,
        ) -> BackendStatus:
            report_backend_failure(
                self._backend_id,
                "readiness",
                BackendError(kind, detail, status, diagnostic=diagnostic),
                secrets=(self._api_key,),
            )
            return BackendStatus(
                ok=False, detail=f"Could not check Reflection default model {reference}. {detail}"
            )

        try:
            async with self._client() as client:
                response = await client.get(url, headers=self._auth_headers())
        except httpx.TimeoutException:
            return failed(
                "Reflection model check timed out",
                BackendErrorKind.TIMEOUT,
                diagnostic="transport=timeout",
            )
        except httpx.HTTPError:
            return failed(
                "Cannot reach Reflection. Verify the configured endpoint.",
                BackendErrorKind.UNAVAILABLE,
                diagnostic="transport=http_error",
            )
        if response.status_code >= 400:
            kind, detail, diagnostic = self._classify_status(response, retrieval=True)
            if kind is BackendErrorKind.MODEL_NOT_FOUND:
                detail = "Check model access for this key or change the backend default."
            return failed(detail, kind, status=response.status_code, diagnostic=diagnostic)
        try:
            data = response.json()
        except ValueError:
            return failed(
                "Reflection model metadata is not valid JSON",
                BackendErrorKind.BAD_RESPONSE,
            )
        identified = data.get("id") if isinstance(data, Mapping) else None
        if identified != self._model:
            return failed(
                "Reflection model metadata did not identify the configured model",
                BackendErrorKind.BAD_RESPONSE,
                diagnostic=f"identified={safe_diagnostic(identified)}",
            )
        return BackendStatus(ok=True, detail=f"Reflection default model {reference} is available")

    async def aclose(self) -> None: ...

    def _auth_headers(self) -> dict[str, str]:
        if self._api_key is None:
            return {}
        return {"Authorization": f"Bearer {self._api_key}"}

    async def _raise_for_status(self, response: httpx.Response, model: str) -> None:
        if response.status_code < 400:
            return
        await response.aread()
        kind, detail, diagnostic = self._classify_status(response)
        if kind is BackendErrorKind.MODEL_NOT_FOUND:
            detail = self._missing_model_detail(model)
        raise BackendError(
            kind,
            detail,
            status_code=response.status_code,
            diagnostic=diagnostic,
        )

    def _classify_status(
        self, response: httpx.Response, *, retrieval: bool = False
    ) -> tuple[BackendErrorKind, str, str | None]:
        """Classify an HTTP failure from structured metadata and fixed local text."""

        code = None
        try:
            data = response.json()
        except ValueError:
            data = None
        if isinstance(data, Mapping):
            error = data.get("error")
            if isinstance(error, Mapping):
                code = _string(error.get("code"))
        status = response.status_code
        kind = classify_http_error(status, code=code, retrieval=retrieval)
        if kind is BackendErrorKind.REJECTED and status in (401, 403):
            detail = (
                f"Reflection rejected access (HTTP {status}). Verify the API key and permissions."
            )
        elif kind in (BackendErrorKind.REJECTED, BackendErrorKind.SERVER_ERROR):
            detail = f"{_DETAILS[kind]} (HTTP {status})"
        else:
            detail = _DETAILS[kind]
        diagnostic = diagnostic_from_mapping(
            data if isinstance(data, Mapping) else None,
            secrets=(self._api_key,),
            include_message=False,
        )
        return kind, detail, diagnostic

    def _missing_model_detail(self, model: str) -> str:
        reference = model_reference(model, secret=self._api_key)
        return f"Reflection could not access model {reference}. Verify it in the model catalog."

    def _classify_in_stream_error(self, error: Mapping[str, Any], model: str) -> BackendError:
        """Map a documented in-stream error event without echoing its payload."""

        code = _string(error.get("code"))
        error_type = _string(error.get("type"))
        kind = classify_stream_error(code, error_type)
        detail = _DETAILS.get(kind, "Reflection stream reported an error")
        if kind is BackendErrorKind.MODEL_NOT_FOUND:
            detail = self._missing_model_detail(model)
        elif kind in (BackendErrorKind.REJECTED, BackendErrorKind.SERVER_ERROR):
            detail = f"{detail} (stream error)"
        diagnostic = diagnostic_from_mapping(error, secrets=(self._api_key,), include_message=False)
        return BackendError(kind, detail, diagnostic=diagnostic)


def classify_http_error(
    status: int, *, code: str | None = None, retrieval: bool = False
) -> BackendErrorKind:
    """Classify a documented Reflection HTTP failure into a shared backend kind.

    Structured codes are checked before status fallbacks, per the provider's
    error catalogue; ``retrieval`` maps a 404 on model metadata to
    ``model_not_found``.
    """

    if code == "model_not_found":
        return BackendErrorKind.MODEL_NOT_FOUND
    if code == "context_length_exceeded":
        return BackendErrorKind.CONTEXT_LENGTH_EXCEEDED
    if status == 404 and retrieval:
        return BackendErrorKind.MODEL_NOT_FOUND
    if status == 429:
        return BackendErrorKind.RATE_LIMITED
    if status == 503:
        return BackendErrorKind.UNAVAILABLE
    if 400 <= status < 500:
        return BackendErrorKind.REJECTED
    if status >= 500:
        return BackendErrorKind.SERVER_ERROR
    return BackendErrorKind.UNAVAILABLE


def classify_stream_error(code: str | None, error_type: str | None) -> BackendErrorKind:
    """Classify a documented in-stream error event."""

    if code == "model_not_found":
        return BackendErrorKind.MODEL_NOT_FOUND
    if code == "context_length_exceeded":
        return BackendErrorKind.CONTEXT_LENGTH_EXCEEDED
    if error_type == "upstream_unavailable_error":
        return BackendErrorKind.UNAVAILABLE
    return BackendErrorKind.SERVER_ERROR


def _data_payload(line: str) -> str | None:
    """Extract the payload of an SSE ``data:`` line, ignoring comments and blanks."""

    stripped = line.strip()
    if not stripped or stripped.startswith(":"):
        return None
    if not stripped.startswith("data:"):
        return None
    return stripped[5:].strip()


def _decode_object(payload: str, label: str) -> dict[str, Any]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE, f"Reflection {label} is not valid JSON"
        ) from None
    if not isinstance(data, dict):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, f"Reflection {label} is not an object")
    return data


def _first_choice(data: Mapping[str, Any]) -> Mapping[str, Any] | None:
    choices = data.get("choices")
    if choices is None:
        return None
    if not isinstance(choices, list):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, "Reflection choices must be a list")
    if not choices:
        return None
    first = choices[0]
    if not isinstance(first, Mapping):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, "Reflection choice must be an object")
    return first


def _accumulate_tool_fragments(fragments: dict[int, dict[str, str]], calls: list[Any]) -> None:
    """Accumulate streamed tool-call fragments by their index."""

    for fragment in calls:
        if not isinstance(fragment, Mapping):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Reflection tool call must be an object"
            )
        index = fragment.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise BackendError(BackendErrorKind.BAD_RESPONSE, "Reflection tool call needs an index")
        bucket = fragments.setdefault(index, {"id": "", "name": "", "arguments": ""})
        call_id = _string(fragment.get("id"))
        if call_id:
            bucket["id"] = call_id
        function = fragment.get("function")
        if function is None:
            continue
        if not isinstance(function, Mapping):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Reflection tool call function must be an object"
            )
        name = _string(function.get("name"))
        if name:
            bucket["name"] += name
        arguments = _string(function.get("arguments"))
        if arguments:
            bucket["arguments"] += arguments


def _validated_tool_calls(fragments: dict[int, dict[str, str]]) -> list[ToolCall]:
    """Validate the complete indexed batch before any call is exposed."""

    calls: list[ToolCall] = []
    for index in sorted(fragments):
        bucket = fragments[index]
        if not bucket["id"]:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Reflection tool call is missing an id"
            )
        if not bucket["name"]:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Reflection tool call is missing a name"
            )
        try:
            arguments = json.loads(bucket["arguments"])
        except json.JSONDecodeError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "Reflection tool call arguments are not valid JSON",
            ) from None
        if not isinstance(arguments, dict):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "Reflection tool call arguments are not a JSON object",
            )
        calls.append(ToolCall(id=bucket["id"], name=bucket["name"], arguments=arguments))
    return calls


def _usage_from(data: Mapping[str, Any]) -> Usage:
    prompt = data.get("prompt_tokens")
    completion = data.get("completion_tokens")
    if isinstance(prompt, bool) or not isinstance(prompt, int):
        prompt = None
    if isinstance(completion, bool) or not isinstance(completion, int):
        completion = None
    return Usage(prompt_tokens=prompt, completion_tokens=completion)


def _string(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None
