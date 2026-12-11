"""llama.cpp inference backend: streaming completion chunks in-process."""

from __future__ import annotations

import asyncio
import os
import re
import stat
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from time import monotonic
from typing import Any

import httpx
from aodev_core.domain import (
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMode,
)
from aodev_core.error_reporting import report_backend_failure, safe_diagnostic
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import IdGenerator
from aodev_core.runtime import Uuid4IdGenerator
from loguru import logger

from aodev_inference.llamacpp.mapping import (
    GemmaFrameDecoder,
    ToolCallAssembler,
    messages_to_llamacpp,
    reconcile_calls,
    tools_to_llamacpp,
)
from aodev_inference.model_selection import model_reference

# Chat templates whose model output carries Gemma 4 tool-call frames in content.
_MODEL_SOURCE_REQUIRED = (
    "A llama.cpp backend model source is required. Set model_path to a GGUF file "
    "or model to a Hugging Face model ID in the backend configuration."
)
_ABSOLUTE_PATH = re.compile(r"(?<![\w.])(?:[A-Za-z]:[\\/]|/)(?:[^\s:]+[/\\])*[^\s:]*")
_QUANT_SELECTOR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

# llama_cpp and huggingface_hub are imported lazily inside _ensure_loaded,
# never at module level, so that aodev-inference can be imported without
# those dependencies installed.


def _safe_id(model_id: str) -> str:
    """Convert a Hugging Face Hub model ID to a cache-safe directory name.

    e.g. "meta-llama/Llama-2-7b-chat-hf" -> "meta-llama--Llama-2-7b-chat-hf"
    """
    return model_id.replace("/", "--")


def _safe_load_diagnostic(error: Exception) -> str:
    """Keep useful native load errors while removing credentials and local paths."""

    message = safe_diagnostic(str(error), limit=200)
    if message is None:
        return type(error).__name__
    message = _ABSOLUTE_PATH.sub("<path>", message)
    return f"{type(error).__name__}: {message}"


def _resolve_model_from_hub(model_id: str) -> str:
    """Resolve a Hub model selector to a local GGUF file path.

    Selectors may use the llama.cpp ``repo:QUANT`` suffix to choose a specific
    quantization. The resolver checks the local HF cache first and downloads the
    first matching GGUF only when it is not cached.
    """
    from huggingface_hub import hf_hub_download, list_repo_files

    repo_id, separator, quant = model_id.rpartition(":")
    if separator and quant and _QUANT_SELECTOR.fullmatch(quant):
        selector_quant = quant
    else:
        repo_id = model_id
        selector_quant = None

    cache_dir = os.path.expanduser("~/.cache/huggingface/hub")
    safe = _safe_id(repo_id)
    cache_model_dir = os.path.join(cache_dir, f"models--{safe}")

    # Check cache for GGUF files
    snapshots_dir = os.path.join(cache_model_dir, "snapshots")
    if os.path.isdir(snapshots_dir):
        for snapshot in sorted(os.listdir(snapshots_dir)):
            snapshot_dir = os.path.join(snapshots_dir, snapshot)
            if os.path.isdir(snapshot_dir):
                matches = _matching_gguf_files(os.listdir(snapshot_dir), selector_quant)
                if matches:
                    return os.path.join(snapshot_dir, matches[0])

    # Not cached - download the first matching GGUF file in the repo.
    try:
        files = list_repo_files(repo_id)
    except Exception as exc:
        raise _hub_failure(exc, model_id, downloading=False) from None

    gguf_files = _matching_gguf_files(files, selector_quant)
    if not gguf_files:
        if selector_quant:
            raise BackendError(
                BackendErrorKind.MODEL_NOT_FOUND,
                f"Hugging Face model {model_reference(repo_id)} has no GGUF file for "
                f"quantization {selector_quant!r}. Choose a quantization present in the repo.",
            )
        raise BackendError(
            BackendErrorKind.MODEL_NOT_FOUND,
            f"Hugging Face model {model_reference(repo_id)} has no GGUF files. "
            "Choose a repository with a GGUF file or set model_path.",
        )

    try:
        return hf_hub_download(repo_id=repo_id, filename=gguf_files[0])
    except Exception as exc:
        raise _hub_failure(exc, model_id, downloading=True) from None


def _matching_gguf_files(files: Any, quant: str | None) -> list[str]:
    gguf_files = sorted(name for name in files if name.endswith(".gguf"))
    if quant is None:
        return gguf_files
    suffix = f"-{quant}.gguf".casefold()
    return [name for name in gguf_files if name.casefold().endswith(suffix)]


def _hub_failure(exc: Exception, model_id: str, *, downloading: bool) -> BackendError:
    from huggingface_hub.utils import (
        EntryNotFoundError,
        GatedRepoError,
        HfHubHTTPError,
        LocalEntryNotFoundError,
        RepositoryNotFoundError,
    )

    reference = model_reference(model_id)
    status = (
        exc.response.status_code
        if isinstance(exc, HfHubHTTPError) and exc.response is not None
        else None
    )
    if isinstance(exc, GatedRepoError) or status in (401, 403):
        kind = BackendErrorKind.REJECTED
        detail = (
            f"Hugging Face denied access to {reference}. Verify credentials and repository access."
        )
    elif isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        kind = BackendErrorKind.TIMEOUT
        detail = f"The Hugging Face request for {reference} timed out."
    elif isinstance(exc, (httpx.TransportError, ConnectionError, LocalEntryNotFoundError)) or (
        status is not None and status >= 500
    ):
        kind = BackendErrorKind.UNAVAILABLE
        detail = f"Could not reach Hugging Face to resolve {reference}. Verify connectivity."
    elif isinstance(exc, (RepositoryNotFoundError, EntryNotFoundError)):
        kind = BackendErrorKind.MODEL_NOT_FOUND
        detail = f"Hugging Face could not find {reference} or its GGUF file. Check the model ID."
    elif downloading:
        kind = BackendErrorKind.LOAD_FAILED
        detail = f"Could not download the GGUF for {reference}. Check Hub access and local storage."
    else:
        kind = BackendErrorKind.REJECTED
        detail = f"Could not list Hub files for {reference}. Check the repository ID and access."
    return BackendError(kind, detail, status_code=status, diagnostic=type(exc).__name__)


def _gguf_size(path: str) -> int:
    reference = model_reference(os.path.basename(path))
    try:
        info = os.stat(path)
    except FileNotFoundError:
        detail = f"llama.cpp model file {reference} was not found. Verify the backend model source."
    except OSError:
        detail = f"Cannot read llama.cpp model file {reference}. Check its path and permissions."
    else:
        if stat.S_ISREG(info.st_mode) and os.access(path, os.R_OK):
            return info.st_size
        detail = f"llama.cpp model file {reference} must be a readable regular file."
    raise BackendError(BackendErrorKind.MODEL_NOT_FOUND, detail)


class LlamaCppBackend:
    """Streams completions from a local llama.cpp model."""

    def __init__(
        self,
        *,
        backend_id: str,
        model_path: str | None = None,
        model: str | None = None,
        n_ctx: int = 0,
        n_gpu_layers: int = -1,
        n_batch: int = 512,
        n_threads: int | None = None,
        seed: int = -1,
        chat_format: str | None = None,
        supports_tools: bool = False,
        verbose: bool = False,
        ids: IdGenerator | None = None,
        model_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._backend_id = backend_id
        self._model = model
        if model_path:
            self._model_path = os.path.expanduser(model_path)
            if not os.path.isabs(self._model_path):
                self._model_path = os.path.abspath(self._model_path)
        else:
            self._model_path = None
        self._n_ctx = n_ctx
        self._n_gpu_layers = n_gpu_layers
        self._n_batch = n_batch
        self._n_threads = n_threads
        self._seed = seed
        self._chat_format = chat_format
        self._supports_tools = supports_tools
        self._verbose = verbose
        self._ids = ids or Uuid4IdGenerator()
        self._model_factory = model_factory
        self._model_obj: Any = None
        self._loaded_model_path: str | None = None
        self._load_time_ms: int | None = None
        self._lock = asyncio.Lock()

    @property
    def supports_tools(self) -> bool:
        """Whether the model can be asked to emit tool calls."""

        return self._supports_tools

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            tool_mode=ToolMode.client if self._supports_tools else ToolMode.none,
            stateful=False,
            reports_usage=False,
        )

    def _resolved_model_path(self, model_id: str | None = None) -> str:
        """Return the local GGUF path, resolving a Hugging Face model id if needed."""

        if model_id is not None:
            try:
                return _resolve_model_from_hub(model_id)
            except OSError as exc:
                raise BackendError(
                    BackendErrorKind.LOAD_FAILED,
                    "Cannot read the Hugging Face cache. Verify local storage and permissions.",
                    diagnostic=type(exc).__name__,
                ) from None
        if self._model_path is None and self._model is not None:
            try:
                self._model_path = _resolve_model_from_hub(self._model)
            except OSError as exc:
                raise BackendError(
                    BackendErrorKind.LOAD_FAILED,
                    "Cannot read the Hugging Face cache. Verify local storage and permissions.",
                    diagnostic=type(exc).__name__,
                ) from None
        if not self._model_path:
            raise BackendError(
                BackendErrorKind.MODEL_REQUIRED,
                _MODEL_SOURCE_REQUIRED,
            )
        return self._model_path

    async def _ensure_loaded(self, model_id: str | None = None) -> Any:
        model_path = await asyncio.to_thread(self._resolved_model_path, model_id)
        if self._model_obj is not None and self._loaded_model_path == model_path:
            return self._model_obj
        if self._model_obj is not None:
            await self._release_loaded_model()
        if self._model_factory is None:
            await asyncio.to_thread(_gguf_size, model_path)

        start = monotonic()
        try:
            if self._model_factory is not None:
                self._model_obj = self._model_factory()
            else:
                from llama_cpp import Llama

                self._model_obj = await asyncio.to_thread(
                    Llama,
                    model_path=model_path,
                    n_ctx=self._n_ctx,
                    n_gpu_layers=self._n_gpu_layers,
                    n_batch=self._n_batch,
                    n_threads=self._n_threads,
                    seed=self._seed,
                    chat_format=self._chat_format,
                    verbose=self._verbose,
                )
        except BackendError:
            raise
        except Exception as exc:
            if self._model_factory is None:
                await asyncio.to_thread(_gguf_size, model_path)
            reference = model_reference(os.path.basename(model_path))
            diagnostic = _safe_load_diagnostic(exc)
            raise BackendError(
                BackendErrorKind.LOAD_FAILED,
                f"Failed to load llama.cpp model {reference}. Check the GGUF file and resources. "
                f"Diagnostic: {diagnostic}",
                diagnostic=diagnostic,
            ) from None
        self._loaded_model_path = model_path
        self._load_time_ms = int((monotonic() - start) * 1000)
        return self._model_obj

    async def _release_loaded_model(self) -> None:
        model = self._model_obj
        self._model_obj = None
        self._loaded_model_path = None
        if model is None:
            return
        close = getattr(model, "close", None)
        if not callable(close):
            close = getattr(model, "destroy", None)
        if callable(close):
            await asyncio.to_thread(close)

    def _build_request(self, request: CompletionRequest) -> dict[str, Any]:
        messages = messages_to_llamacpp(request.messages)
        tools = tools_to_llamacpp(request.tools)
        body: dict[str, Any] = {
            "model": request.model or self._model_path or self._model,
            "messages": messages,
            "stream": True,
            "temperature": request.temperature if request.temperature is not None else 0.7,
            "max_tokens": request.max_tokens,
        }
        if tools and self._supports_tools:
            body["tools"] = tools
        return body

    def _frame_decoding_enabled(self, request: CompletionRequest) -> bool:
        """Whether response content may carry a supported tool-call frame."""

        return bool(request.tools)

    def _gemma_frame_decoding_enabled(self, request: CompletionRequest) -> bool:
        if self._chat_format in {"gemma", "gemma-4"}:
            return True
        model_ref = (request.model or self._model_path or self._model or "").lower()
        return "gemma-4" in model_ref

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        if request.model is None and not self._model_path and not self._model:
            raise self._failure(BackendErrorKind.MODEL_REQUIRED, _MODEL_SOURCE_REQUIRED)
        if not self._supports_tools and request.tools:
            raise self._failure(
                BackendErrorKind.REJECTED,
                "tool calling is not supported by this backend",
            )

        async with self._lock:
            async with aclosing(self._stream_locked(request)) as stream:
                async for chunk in stream:
                    yield chunk

    async def _stream_locked(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:

        body = self._build_request(request)
        logger.debug(
            "llamacpp request backend={} body={}",
            self._backend_id,
            body,
        )
        started = monotonic()
        try:
            model = await self._ensure_loaded(request.model)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "generation", exc)
            raise
        logger.info(
            "llamacpp stream start backend={} model={} messages={} tools={}",
            self._backend_id,
            os.path.basename(self._loaded_model_path or ""),
            len(request.messages),
            len(request.tools),
        )

        queue: asyncio.Queue[Any] = asyncio.Queue()
        cancel = asyncio.Event()
        done_seen = asyncio.Event()
        loop = asyncio.get_running_loop()

        def _enqueue(item: Any) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, item)

        def _worker() -> None:
            try:
                stream = model.create_chat_completion(
                    messages=body["messages"],
                    stream=True,
                    temperature=body.get("temperature", 0.7),
                    max_tokens=body.get("max_tokens"),
                    tools=body.get("tools"),
                )
                assembler = ToolCallAssembler(self._ids)
                decoder = (
                    GemmaFrameDecoder(
                        self._ids,
                        allow_gemma=self._gemma_frame_decoding_enabled(request),
                    )
                    if self._frame_decoding_enabled(request)
                    else None
                )
                for chunk in stream:
                    if cancel.is_set():
                        return
                    try:
                        data = chunk["choices"][0]
                    except (KeyError, IndexError, TypeError):
                        continue
                    delta = data.get("delta", {})
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        if decoder is None:
                            _enqueue(TextDelta(content, incremental=True))
                        else:
                            visible = decoder.feed(content)
                            if visible:
                                _enqueue(TextDelta(visible, incremental=True))
                    raw_calls = delta.get("tool_calls")
                    if raw_calls:
                        for raw_call in raw_calls:
                            assembler.add(raw_call)
                    finish_reason = data.get("finish_reason")
                    if isinstance(finish_reason, str) and finish_reason:
                        # Validate the complete set before emitting any call,
                        # then emit the calls in order before the terminal chunk.
                        structured = assembler.complete()
                        framed: list[ToolCall] = []
                        if decoder is not None:
                            tail, framed = decoder.complete()
                            if tail:
                                _enqueue(TextDelta(tail, incremental=True))
                        for call in reconcile_calls(structured, framed):
                            _enqueue(ToolCallChunk(call))
                        _enqueue(
                            Done(
                                finish_reason=finish_reason,
                                model=os.path.basename(self._loaded_model_path or ""),
                            )
                        )
                        done_seen.set()
                        return
            except Exception as exc:  # noqa: BLE001 - propagate to queue
                _enqueue(exc)
            finally:
                if not done_seen.is_set():
                    _enqueue(None)

        worker_task = asyncio.ensure_future(asyncio.to_thread(_worker))
        try:
            seen_done = False
            while not seen_done:
                if cancel.is_set():
                    break
                try:
                    chunk = await asyncio.wait_for(queue.get(), timeout=0.5)
                except TimeoutError:
                    continue
                if isinstance(chunk, Exception):
                    if isinstance(chunk, BackendError):
                        report_backend_failure(self._backend_id, "generation", chunk)
                        raise chunk
                    raise self._failure(
                        BackendErrorKind.LOAD_FAILED,
                        f"generation failed: {chunk}",
                        diagnostic=f"{type(chunk).__name__}: {chunk}",
                    )
                if chunk is None:
                    if not done_seen.is_set():
                        raise self._failure(
                            BackendErrorKind.BAD_RESPONSE,
                            "stream ended without a final done message",
                        )
                    break
                if isinstance(chunk, Done):
                    seen_done = True
                    usage = chunk.usage
                    logger.info(
                        "llamacpp stream done backend={} duration_ms={} finish_reason={} "
                        "prompt_tokens={} completion_tokens={}",
                        self._backend_id,
                        self._elapsed_ms(started),
                        chunk.finish_reason,
                        usage.prompt_tokens if usage else None,
                        usage.completion_tokens if usage else None,
                    )
                    yield chunk
                    break
                yield chunk
        except asyncio.CancelledError:
            cancel.set()
            raise
        finally:
            cancel.set()
            try:
                await worker_task
            except Exception:
                pass

    def _failure(
        self,
        kind: BackendErrorKind,
        detail: str,
        *,
        status: int | None = None,
        diagnostic: str | None = None,
    ) -> BackendError:
        error = BackendError(kind, detail, status, diagnostic=diagnostic)
        report_backend_failure(self._backend_id, "generation", error)
        return error

    async def check(self, load: bool = False) -> BackendStatus:
        try:
            model_path = await asyncio.to_thread(self._resolved_model_path)
            size = await asyncio.to_thread(_gguf_size, model_path)
        except BackendError as exc:
            report_backend_failure(self._backend_id, "readiness", exc)
            return BackendStatus(ok=False, detail=str(exc))

        reference = model_reference(os.path.basename(model_path))
        detail = f"llama.cpp model {reference} is available ({size} bytes)"

        gpu_offload = "unknown"
        if self._n_gpu_layers is not None and self._n_gpu_layers != 0:
            gpu_offload = f"n_gpu_layers={self._n_gpu_layers}"

        if load:
            try:
                async with self._lock:
                    await self._ensure_loaded()
                detail += f", loaded in {self._load_time_ms}ms, GPU offload: {gpu_offload}"
            except BackendError as exc:
                report_backend_failure(self._backend_id, "model_load", exc)
                return BackendStatus(ok=False, detail=exc.detail)

        return BackendStatus(ok=True, detail=detail)

    async def aclose(self) -> None:
        async with self._lock:
            await self._release_loaded_model()

    def _elapsed_ms(self, started: float) -> int:
        return int((monotonic() - started) * 1000)
