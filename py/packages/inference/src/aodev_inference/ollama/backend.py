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

from aodev_inference.model_selection import (
    model_reference,
    require_catalog_model,
    unset_default_status,
)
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
        model = require_catalog_model(request.model, self._model)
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
        try:
            body = self._build_request(request)
        except BackendError as exc:
            await self._log_failure(exc)
            raise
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
                    if response.status_code >= 400:
                        await response.aread()
                        raise self._response_error(response, str(body["model"]))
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
                f"Ollama connect timeout after {self._connect_timeout}s",
                diagnostic="transport=connect_timeout",
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.ReadTimeout as exc:
            error = BackendError(
                BackendErrorKind.TIMEOUT,
                f"Ollama read timeout after {self._read_timeout}s",
                diagnostic="transport=read_timeout",
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.ConnectError as exc:
            error = BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Cannot connect to Ollama. Verify the configured endpoint.",
                diagnostic="transport=connect",
            )
            await self._log_failure(error)
            raise error from exc
        except httpx.HTTPError as exc:
            error = BackendError(
                BackendErrorKind.UNAVAILABLE,
                "Ollama transport failed. Verify the configured endpoint.",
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
            status = response.status_code
            detail = f"Ollama model catalog returned HTTP {status}"
            if status in (401, 403):
                detail += ". Verify the backend credentials and permissions."
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                detail,
                status_code=status,
                diagnostic=diagnostic_from_mapping(
                    _json_or_none(response), secrets=(self._api_key,), include_message=False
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
            return unset_default_status()
        reference = model_reference(self._model, secret=self._api_key)
        try:
            model_names = await self._list_models()
        except BackendError as exc:
            report_backend_failure(self._backend_id, "readiness", exc, secrets=(self._api_key,))
            return BackendStatus(
                ok=False, detail=f"Could not check Ollama default model {reference}. {exc.detail}"
            )
        if self._model in model_names or f"{self._model}:latest" in model_names:
            return BackendStatus(ok=True, detail=f"Ollama default model {reference} is available")
        detail = (
            f"Ollama default model {reference} is absent from the catalog. "
            "Install the model on the configured Ollama instance or change the backend default."
        )
        report_backend_failure(
            self._backend_id,
            "readiness",
            BackendError(BackendErrorKind.MODEL_NOT_FOUND, detail),
            secrets=(self._api_key,),
        )
        return BackendStatus(ok=False, detail=detail)

    def _elapsed_ms(self, started: float) -> int:
        return int((monotonic() - started) * 1000)

    def _response_error(self, response: httpx.Response, model: str) -> BackendError:
        payload = _json_or_none(response)
        error = payload.get("error") if isinstance(payload, Mapping) else None
        message = error.casefold() if isinstance(error, str) else ""
        names = (model, f"'{model}'", f'"{model}"')
        status = response.status_code
        if status == 404 and (
            message == "model not found"
            or message.startswith(tuple(f"model {name.casefold()} not found" for name in names))
        ):
            kind = BackendErrorKind.MODEL_NOT_FOUND
            reference = model_reference(model, secret=self._api_key)
            detail = f"Ollama could not find model {reference}. Verify it in the model catalog."
        elif status == 404:
            kind = BackendErrorKind.REJECTED
            detail = "Ollama chat endpoint returned HTTP 404. Verify the configured endpoint."
        elif status in (401, 403):
            kind = BackendErrorKind.REJECTED
            detail = f"Ollama rejected access (HTTP {status}). Verify credentials and permissions."
        elif 400 <= status < 500:
            kind = BackendErrorKind.REJECTED
            detail = f"Ollama rejected the chat request (HTTP {status})."
            if "does not support tools" in message:
                detail += " Select a model that supports tools."
        else:
            kind = BackendErrorKind.SERVER_ERROR
            detail = f"Ollama chat failed (HTTP {status})."
        return BackendError(
            kind,
            detail,
            status_code=status,
            diagnostic=diagnostic_from_mapping(
                payload, secrets=(self._api_key,), include_message=False
            ),
        )

    async def aclose(self) -> None: ...


def _json_or_none(response: httpx.Response) -> object:
    try:
        return response.json()
    except (ValueError, json.JSONDecodeError):
        return None
