"""Ollama HTTP inference backend: streaming NDJSON over httpx."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from time import monotonic

import httpx
from aodev_core.domain import (
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    ToolMode,
)
from aodev_core.error_reporting import diagnostic_from_mapping, report_backend_failure
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import IdGenerator
from aodev_core.runtime import Uuid4IdGenerator
from loguru import logger

from aodev_inference.ollama.mapping import (
    chunks_from_message,
    done_from_response,
    messages_to_ollama,
    tools_to_ollama,
)


class OllamaBackend:
    """Streams Ollama completions and discovers models over HTTP."""

    supports_tools = True

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

    def __init__(
        self,
        *,
        backend_id: str,
        base_url: str,
        model: str | None,
        connect_timeout: float = 5.0,
        read_timeout: float = 300.0,
        keep_alive: str | None = None,
        options: Mapping[str, object] | None = None,
        api_key: str | None = None,
        think: bool | str | None = None,
        ids: IdGenerator | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._backend_id = backend_id
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._connect_timeout = connect_timeout
        self._read_timeout = read_timeout
        self._keep_alive = keep_alive
        self._options = dict(options or {})
        self._api_key = api_key
        self._think = think
        self._ids = ids or Uuid4IdGenerator()
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._api_key is not None:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self._transport,
            timeout=httpx.Timeout(
                connect=self._connect_timeout,
                read=self._read_timeout,
                write=self._connect_timeout,
                pool=self._connect_timeout,
            ),
        )

    def _build_request(self, request: CompletionRequest) -> dict[str, object]:
        model = request.model if request.model is not None else self._model
        if not model:
            raise BackendError(BackendErrorKind.MODEL_NOT_FOUND, "Ollama model is not configured")
        messages = messages_to_ollama(request.messages)
        tools = tools_to_ollama(request.tools)
        options = dict(self._options)
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        body: dict[str, object] = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        if self._think is not None:
            body["think"] = self._think
        if tools:
            body["tools"] = tools
        if self._keep_alive is not None:
            body["keep_alive"] = self._keep_alive
        if options:
            body["options"] = options
        return body

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        body = self._build_request(request)
        logger.info(
            "ollama stream start backend={} model={} messages={} tools={}",
            self._backend_id,
            body["model"],
            len(request.messages),
            len(request.tools),
        )
        logger.debug(
            "ollama request backend={} body={}",
            self._backend_id,
            body,
        )
        started = monotonic()
        try:
            async with self._client() as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/api/chat",
                    json=body,
                    headers=self._headers(),
                ) as response:
                    await self._raise_for_status(response)
                    seen_done = False
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise BackendError(
                                BackendErrorKind.BAD_RESPONSE,
                                f"malformed JSON line: {exc}",
                            ) from None
                        if not isinstance(data, Mapping):
                            raise BackendError(
                                BackendErrorKind.BAD_RESPONSE,
                                "response line is not a JSON object",
                            )
                        if data.get("done"):
                            seen_done = True
                            done = done_from_response(data)
                        message = data.get("message")
                        if isinstance(message, Mapping):
                            # Every NDJSON line arrives while generation is
                            # still running, including the final fragment.
                            for chunk in chunks_from_message(message, self._ids, incremental=True):
                                yield chunk
                        if seen_done:
                            usage = done.usage
                            logger.info(
                                "ollama stream done backend={} duration_ms={} finish_reason={} "
                                "prompt_tokens={} completion_tokens={}",
                                self._backend_id,
                                self._elapsed_ms(started),
                                done.finish_reason,
                                usage.prompt_tokens if usage else None,
                                usage.completion_tokens if usage else None,
                            )
                            yield done
                            return
                    if not seen_done:
                        raise BackendError(
                            BackendErrorKind.BAD_RESPONSE,
                            "stream ended without a final done message",
                        )
        except BackendError as exc:
            await self._log_failure(exc)
            raise
        except httpx.ConnectTimeout as exc:
            error = BackendError(
                BackendErrorKind.TIMEOUT,
                f"connect timeout to {self._base_url} after {self._connect_timeout}s",
                diagnostic="transport=connect_timeout",
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.ReadTimeout as exc:
            error = BackendError(
                BackendErrorKind.TIMEOUT,
                f"read timeout from {self._base_url} after {self._read_timeout}s",
                diagnostic="transport=read_timeout",
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.ConnectError as exc:
            error = BackendError(
                BackendErrorKind.UNAVAILABLE,
                f"cannot connect to {self._base_url}",
                diagnostic="transport=connect",
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.HTTPStatusError as exc:
            kind, detail = self._classify_status(exc.response)
            diagnostic = diagnostic_from_mapping(
                self._error_payload(exc.response), secrets=(self._api_key,)
            )
            error = BackendError(
                kind,
                detail,
                status_code=exc.response.status_code,
                diagnostic=diagnostic,
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.HTTPError as exc:
            error = BackendError(
                BackendErrorKind.UNAVAILABLE,
                f"transport error: {exc}",
                diagnostic="transport=http_error",
            )
            await self._log_failure(error)
            raise error from exc

    async def _log_failure(self, error: BackendError) -> None:
        report_backend_failure(
            self._backend_id,
            "generation",
            error,
            secrets=(self._api_key,),
        )

    async def list_models(self) -> tuple[str, ...]:
        """Read exact model identifiers from the configured Ollama instance."""
        try:
            return await self._list_models()
        except BackendError as exc:
            report_backend_failure(self._backend_id, "model_catalog", exc, secrets=(self._api_key,))
            raise

    async def _list_models(self) -> tuple[str, ...]:
        try:
            async with self._client() as client:
                response = await client.get(f"{self._base_url}/api/tags", headers=self._headers())
        except httpx.TimeoutException:
            raise BackendError(
                BackendErrorKind.TIMEOUT,
                "Ollama model catalog timed out",
                diagnostic="transport=timeout",
            ) from None
        except httpx.DecodingError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "Ollama model catalog could not be decoded",
                diagnostic="transport=decoding",
            ) from None
        except httpx.RequestError:
            raise BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Cannot reach Ollama",
                diagnostic="transport=request",
            ) from None

        if not response.is_success:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                f"Ollama model catalog returned HTTP {response.status_code}",
                status_code=response.status_code,
                diagnostic=diagnostic_from_mapping(
                    _json_or_none(response), secrets=(self._api_key,)
                ),
            )
        try:
            data = response.json()
        except ValueError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Ollama model catalog is not valid JSON"
            ) from None
        models = data.get("models") if isinstance(data, Mapping) else None
        if not isinstance(models, list):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE, "Ollama model catalog needs a models list"
            )
        names: set[str] = set()
        for entry in models:
            name = None
            if isinstance(entry, Mapping):
                name = entry.get("name")
                if not isinstance(name, str) or not name.strip():
                    name = entry.get("model")
            if not isinstance(name, str) or not name.strip():
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE, "Ollama model catalog contains an invalid entry"
                )
            names.add(name)
        return tuple(sorted(names))

    async def check(self, load: bool = False) -> BackendStatus:
        if not self._model:
            return BackendStatus(ok=False, detail="Ollama model is not configured")
        try:
            model_names = await self.list_models()
        except BackendError as exc:
            return BackendStatus(ok=False, detail=exc.detail)
        if self._model in model_names or f"{self._model}:latest" in model_names:
            return BackendStatus(ok=True, detail=f"model {self._model} is available")
        detail = f"model {self._model} not found"
        report_backend_failure(
            self._backend_id,
            "readiness",
            BackendError(BackendErrorKind.MODEL_NOT_FOUND, detail),
            secrets=(self._api_key,),
        )
        return BackendStatus(ok=False, detail=detail)

    def _elapsed_ms(self, started: float) -> int:
        return int((monotonic() - started) * 1000)

    @staticmethod
    def _error_payload(response: httpx.Response) -> object:
        try:
            return response.json()
        except (ValueError, json.JSONDecodeError):
            return None

    def _classify_status(self, response: httpx.Response) -> tuple[BackendErrorKind, str]:
        detail = self._error_detail_from_read(response)
        if "not found" in detail.lower() or response.status_code == 404:
            return BackendErrorKind.MODEL_NOT_FOUND, detail
        if 400 <= response.status_code < 500:
            return BackendErrorKind.REJECTED, detail
        return BackendErrorKind.SERVER_ERROR, detail

    def _error_detail_from_read(self, response: httpx.Response) -> str:
        """Extract error detail from an already-read response body."""

        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError):
            return response.text[:500]
        error = data.get("error") if isinstance(data, Mapping) else None
        if isinstance(error, str):
            return error[:500]
        return response.text[:500]

    async def _error_detail(self, response: httpx.Response) -> str:
        """Read a streaming response body and extract its error detail."""

        try:
            return self._error_detail_from_read(response)
        except httpx.ResponseNotRead:
            body = b""
            async for chunk in response.aiter_bytes():
                body += chunk
            response._content = body
            return self._error_detail_from_read(response)

    async def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code >= 400:
            detail = await self._error_detail(response)
            raise httpx.HTTPStatusError(
                detail,
                request=response.request,
                response=response,
            )

    async def aclose(self) -> None: ...


def _json_or_none(response: httpx.Response) -> object:
    try:
        return response.json()
    except (ValueError, json.JSONDecodeError):
        return None
