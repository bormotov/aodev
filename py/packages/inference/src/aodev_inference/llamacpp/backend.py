"""llama.cpp inference backend: streaming completion chunks in-process."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Callable
from time import monotonic
from typing import Any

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
from aodev_core.error_reporting import report_backend_failure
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

# Chat templates whose model output carries Gemma 4 tool-call frames in content.
_GEMMA_FRAME_TEMPLATES = frozenset({"gemma", "gemma-4"})

# llama_cpp and huggingface_hub are imported lazily inside _ensure_loaded,
# never at module level, so that aodev-inference can be imported without
# those dependencies installed.


def _safe_id(model_id: str) -> str:
    """Convert a Hugging Face Hub model ID to a cache-safe directory name.

    e.g. "meta-llama/Llama-2-7b-chat-hf" -> "meta-llama--Llama-2-7b-chat-hf"
    """
    return model_id.replace("/", "--")


def _resolve_model_from_hub(model_id: str) -> str:
    """Resolve a Hugging Face Hub model ID to a local GGUF file path.

    First checks the local HF cache for a cached GGUF file. If not found,
    downloads the first GGUF file found in the repo using huggingface_hub.
    Returns the resolved local file path.
    """
    from huggingface_hub import hf_hub_download, list_repo_files

    cache_dir = os.path.expanduser("~/.cache/huggingface/hub")
    safe = _safe_id(model_id)
    cache_model_dir = os.path.join(cache_dir, f"models--{safe}")

    # Check cache for GGUF files
    snapshots_dir = os.path.join(cache_model_dir, "snapshots")
    if os.path.isdir(snapshots_dir):
        for snapshot in sorted(os.listdir(snapshots_dir)):
            snapshot_dir = os.path.join(snapshots_dir, snapshot)
            if os.path.isdir(snapshot_dir):
                for f in sorted(os.listdir(snapshot_dir)):
                    if f.endswith(".gguf"):
                        return os.path.join(snapshot_dir, f)

    # Not cached - download the first GGUF file found in the repo
    try:
        files = list_repo_files(model_id)
    except Exception as exc:
        raise BackendError(
            BackendErrorKind.MODEL_NOT_FOUND,
            f"Hugging Face model {model_id!r} not found: {exc}",
        ) from exc

    gguf_files = [f for f in files if f.endswith(".gguf")]
    if not gguf_files:
        raise BackendError(
            BackendErrorKind.MODEL_NOT_FOUND,
            f"Hugging Face model {model_id!r} has no GGUF files",
        )

    try:
        return hf_hub_download(repo_id=model_id, filename=gguf_files[0])
    except Exception as exc:
        raise BackendError(
            BackendErrorKind.MODEL_NOT_FOUND,
            f"failed to download model {model_id!r}: {exc}",
        ) from exc


class LlamaCppBackend:
    """Streams completions from a local llama.cpp model."""

    def __init__(
        self,
        *,
        backend_id: str,
        model_path: str | None = None,
        model: str | None = None,
        n_ctx: int = 4096,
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

    def _resolved_model_path(self) -> str:
        """Return the local GGUF path, resolving a Hugging Face model id if needed."""

        if self._model_path is None and self._model is not None:
            self._model_path = _resolve_model_from_hub(self._model)
        if not self._model_path:
            raise BackendError(
                BackendErrorKind.MODEL_NOT_FOUND,
                "no model_path or model specified",
            )
        return self._model_path

    async def _ensure_loaded(self) -> Any:
        if self._model_obj is not None:
            return self._model_obj
        model_path = await asyncio.to_thread(self._resolved_model_path)

        # Import here so llama-cpp-python is only loaded when actually needed.
        from llama_cpp import Llama

        if self._model_factory is not None:
            start = monotonic()
            self._model_obj = self._model_factory()
            self._load_time_ms = int((monotonic() - start) * 1000)
        else:
            start = monotonic()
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
            self._load_time_ms = int((monotonic() - start) * 1000)
        return self._model_obj

    def _build_request(self, request: CompletionRequest) -> dict[str, Any]:
        messages = messages_to_llamacpp(request.messages)
        tools = tools_to_llamacpp(request.tools)
        body: dict[str, Any] = {
            "model": self._model_path,
            "messages": messages,
            "stream": True,
            "temperature": request.temperature if request.temperature is not None else 0.7,
            "max_tokens": request.max_tokens,
        }
        if tools and self._supports_tools:
            body["tools"] = tools
        return body

    def _frame_decoding_enabled(self, request: CompletionRequest) -> bool:
        """Whether response content may carry Gemma 4 tool-call frames.

        Decoding requires a recognized Gemma template (or a Gemma 4 model
        identity) and a request that actually advertises tools; markers outside
        that context stay plain assistant text.
        """

        if not request.tools:
            return False
        if self._chat_format in _GEMMA_FRAME_TEMPLATES:
            return True
        model_ref = (self._model_path or self._model or "").lower()
        return "gemma-4" in model_ref

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        if not self._supports_tools and request.tools:
            raise self._failure(
                BackendErrorKind.REJECTED,
                "tool calling is not supported by this backend",
            )
        if not self._model_path and not self._model:
            raise self._failure(
                BackendErrorKind.MODEL_NOT_FOUND,
                "no model_path or model specified",
            )

        body = self._build_request(request)
        logger.info(
            "llamacpp stream start backend={} model={} messages={} tools={}",
            self._backend_id,
            self._model_path,
            len(request.messages),
            len(request.tools),
        )
        logger.debug(
            "llamacpp request backend={} body={}",
            self._backend_id,
            body,
        )
        started = monotonic()
        try:
            model = await self._ensure_loaded()
        except Exception as exc:
            message = str(exc).lower()
            if "not found" in message or "does not exist" in message:
                raise self._failure(
                    BackendErrorKind.MODEL_NOT_FOUND,
                    f"model file not found: {self._model_path}",
                    diagnostic=f"{type(exc).__name__}: {message}",
                ) from exc
            raise self._failure(
                BackendErrorKind.LOAD_FAILED,
                f"failed to load model {self._model_path}: {message}",
                diagnostic=f"{type(exc).__name__}: {message}",
            ) from exc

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
                    GemmaFrameDecoder(self._ids) if self._frame_decoding_enabled(request) else None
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
                                model=os.path.basename(self._resolved_model_path()),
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
        except BackendError as exc:
            report_backend_failure(self._backend_id, "readiness", exc)
            return BackendStatus(ok=False, detail=str(exc))

        def _check_sync() -> tuple[bool, str]:
            if not os.path.exists(model_path):
                return False, f"model file not found: {model_path}"
            if not os.path.isfile(model_path):
                return False, f"model path is not a file: {model_path}"
            try:
                size = os.path.getsize(model_path)
            except OSError as exc:
                return False, f"cannot read model file: {exc}"
            return True, f"model {model_path} is available ({size} bytes)"

        ok, detail = await asyncio.to_thread(_check_sync)
        if not ok:
            report_backend_failure(
                self._backend_id,
                "readiness",
                BackendError(BackendErrorKind.MODEL_NOT_FOUND, detail),
            )
            return BackendStatus(ok=False, detail=detail)

        gpu_offload = "unknown"
        if self._n_gpu_layers is not None and self._n_gpu_layers != 0:
            gpu_offload = f"n_gpu_layers={self._n_gpu_layers}"

        if load:
            try:
                await self._ensure_loaded()
                detail += f", loaded in {self._load_time_ms}ms, GPU offload: {gpu_offload}"
            except Exception as exc:
                report_backend_failure(
                    self._backend_id,
                    "model_load",
                    BackendError(
                        BackendErrorKind.LOAD_FAILED,
                        "failed to load model",
                        diagnostic=f"{type(exc).__name__}: {exc}",
                    ),
                )
                return BackendStatus(
                    ok=False,
                    detail=f"failed to load model: {exc}",
                )

        return BackendStatus(ok=True, detail=detail)

    async def aclose(self) -> None:
        self._model_obj = None

    def _elapsed_ms(self, started: float) -> int:
        return int((monotonic() - started) * 1000)
