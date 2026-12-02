"""The Apple Foundation Models inference backend.

Wraps the ``applefoundationmodels`` SDK (see :mod:`.sdk` for the interop
boundary).  The backend is a native tool mode backend: the SDK executes tool
calls inline during generation through callables that hand each call to the
loop-owned executor and return its result text to the model.

The supplied message history is always authoritative.  The backend keeps a
bounded LRU cache of SDK sessions keyed by conversation and reuses a session
only when its absorbed canonical history, system instructions, recalled memory
and tool definitions match the request exactly; anything else is rebuilt from
the flattened history in a fresh session.  Failed or cancelled turns discard
their cached session.
"""

from __future__ import annotations

import asyncio
import platform
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from aodev_core.domain import (
    AssistantMessage,
    BackendStatus,
    Capabilities,
    CompletionChunk,
    CompletionRequest,
    Done,
    Message,
    SystemMessage,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolMessage,
    ToolMode,
    ToolSpec,
    UserMessage,
)
from aodev_core.error_reporting import report_backend_failure
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.memory import MemoryPromptMessage
from loguru import logger

from aodev_inference.apple_fm import sdk as apple_fm_sdk
from aodev_inference.apple_fm.config import DEFAULT_MAX_SESSIONS
from aodev_inference.apple_fm.sdk import (
    attach_exact_schema,
    capture_stream_push,
    classify_error,
    is_supported_tool_schema,
    json_arguments,
    synthesize_tool_callable,
)

CAPABILITIES = Capabilities(tool_mode=ToolMode.native, stateful=True, reports_usage=False)


class _Bridge:
    """Per-session mutable state shared with the synthesized tool callables.

    Tool callables live as long as the SDK session; the executor and stream
    sink belong to the request currently generating.  Generations are
    serialized behind the backend lock, so the fields are only mutated while
    the lock is held.
    """

    def __init__(self) -> None:
        self.sink: Any = None
        self.executor: Any = None
        self.produced: list[str] = []


@dataclass
class _SessionEntry:
    """A cached SDK session with its absorbed canonical history."""

    session: Any
    fingerprint: tuple[Any, ...]
    absorbed: tuple[str, ...]
    bridge: _Bridge


# -- canonical renderings (fingerprint and prompt format) -------------------


def _render_assistant(text: str, calls: Sequence[ToolCall]) -> str:
    lines: list[str] = []
    if text:
        lines.append(f"Assistant: {text}")
    for call in calls:
        lines.append(f"Tool call {call.id}: {call.name} {json_arguments(call.arguments)}")
    return "\n".join(lines)


def _render_message(message: Message) -> str:
    if isinstance(message, ToolMessage):
        return f"Tool result {message.tool_call_id}: {message.text}"
    if isinstance(message, UserMessage):
        return f"User: {message.text}"
    if isinstance(message, AssistantMessage):
        return _render_assistant(message.text, message.tool_calls)
    return f"System: {message.text}"


def _render_tool_result(tool_call_id: str, content: str) -> str:
    return f"Tool result {tool_call_id}: {content}"


def _render_tool(spec: ToolSpec) -> str:
    return (
        f"Tool {spec.name}: {spec.description} "
        f"{json_arguments(spec.parameters if isinstance(spec.parameters, Mapping) else {})}"
    )


def _split_messages(
    messages: Sequence[Message],
) -> tuple[str | None, tuple[str, ...], tuple[Message, ...]]:
    """Split a request into session instructions, recalled memory and history.

    An initial system instruction configures the SDK session. Typed recall
    messages are per-turn context even when they appear first.
    """

    first = messages[0] if messages else None
    if isinstance(first, SystemMessage) and not isinstance(first, MemoryPromptMessage):
        instructions: str | None = first.text
        rest = messages[1:]
    else:
        instructions = None
        rest = messages
    memory = tuple(message.text for message in rest if isinstance(message, SystemMessage))
    history = tuple(message for message in rest if not isinstance(message, SystemMessage))
    return instructions, memory, history


class AppleFmBackend:
    """Inference backend backed by on-device Apple Foundation Models."""

    capabilities = CAPABILITIES

    def __init__(
        self,
        backend_id: str,
        *,
        model: str | None = None,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        sdk: Any = None,
    ) -> None:
        self._backend_id = backend_id
        self._model = model
        self._max_sessions = max_sessions
        self._sdk = sdk
        self._disabled_reason: str | None = None
        self._sessions: OrderedDict[str, _SessionEntry] = OrderedDict()
        self._generation_lock = asyncio.Lock()

    # -- public API -----------------------------------------------------

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        """Stream one native turn against a reused or rebuilt SDK session."""

        if self._disabled_reason is not None:
            error = BackendError(BackendErrorKind.UNAVAILABLE, self._disabled_reason)
            report_backend_failure(self._backend_id, "generation", error)
            raise error

        wait_started = time.monotonic()
        async with self._generation_lock:
            waited_ms = int((time.monotonic() - wait_started) * 1000)
            if waited_ms > 0:
                logger.info("apple-fm generation waited ms={}", waited_ms)
            sdk = self._require_sdk()
            # aclosing guarantees the inner generator's cleanup (session
            # discard on failure or cancellation) runs deterministically.
            async with aclosing(self._stream_locked(sdk, request)) as chunks:
                async for chunk in chunks:
                    yield chunk

    async def check(self, load: bool = False) -> BackendStatus:
        """Report whether Apple Foundation Models can serve requests here."""

        if self._disabled_reason is not None:
            return BackendStatus(ok=False, detail=self._disabled_reason)

        sdk = self._sdk
        if sdk is None:
            try:
                sdk = apple_fm_sdk.load_sdk()
            except ImportError as exc:
                return BackendStatus(ok=False, detail=_missing_sdk_detail(exc))
        try:
            availability = sdk.Session.check_availability()
            reason = sdk.Session.get_availability_reason()
            ready = sdk.Session.is_ready()
        except Exception as exc:  # noqa: BLE001 - availability probe is best effort
            report_backend_failure(
                self._backend_id,
                "readiness",
                BackendError(
                    BackendErrorKind.UNAVAILABLE,
                    "apple-foundation-models availability check failed",
                    diagnostic=_sdk_diagnostic(exc),
                ),
            )
            return BackendStatus(
                ok=False,
                detail=(
                    "apple-foundation-models availability check failed: "
                    f"{type(exc).__name__}: {exc}"
                ),
            )
        if int(availability) != 1:
            return BackendStatus(
                ok=False,
                detail=f"apple intelligence unavailable: {reason or availability}",
            )
        if not ready:
            return BackendStatus(
                ok=False,
                detail=f"apple intelligence model is not ready: {reason or 'model not ready'}",
            )
        model_label = self._model or "<default>"
        return BackendStatus(
            ok=True,
            detail=f"apple-fm backend '{self._backend_id}' ready (model={model_label})",
        )

    def check_startup_eligibility(
        self,
        *,
        platform_eligible: bool | None = None,
        sdk_loader: Any = None,
    ) -> BackendStatus:
        """Check platform and SDK readiness once and retain any runtime disablement."""
        if platform_eligible is None:
            platform_eligible = platform.system() == "Darwin" and platform.machine().lower() in {
                "arm64",
                "aarch64",
            }
        if not platform_eligible:
            self._disabled_reason = "apple-fm requires macOS on Apple Silicon"
            return BackendStatus(ok=False, detail=self._disabled_reason)
        if sdk_loader is None:
            sdk_loader = apple_fm_sdk.load_sdk
        try:
            sdk = sdk_loader()
        except ImportError as exc:
            self._disabled_reason = _missing_sdk_detail(exc)
            return BackendStatus(ok=False, detail=self._disabled_reason)
        try:
            availability = sdk.Session.check_availability()
            reason = sdk.Session.get_availability_reason()
            ready = sdk.Session.is_ready()
        except Exception as exc:  # noqa: BLE001 - startup eligibility is best effort
            self._disabled_reason = (
                f"apple-foundation-models availability check failed: {type(exc).__name__}: {exc}"
            )
            return BackendStatus(ok=False, detail=self._disabled_reason)
        if int(availability) != 1:
            self._disabled_reason = f"apple intelligence unavailable: {reason or availability}"
        elif not ready:
            message = reason or "model not ready"
            self._disabled_reason = f"apple intelligence model is not ready: {message}"
        else:
            self._sdk = sdk
            self._disabled_reason = None
            return BackendStatus(ok=True, detail="apple-fm platform and SDK are eligible")
        return BackendStatus(ok=False, detail=self._disabled_reason)

    async def aclose(self) -> None:
        for entry in list(self._sessions.values()):
            await self._close_session(entry.session)
        self._sessions.clear()

    # -- streaming internals --------------------------------------------

    def _require_sdk(self) -> Any:
        if self._sdk is not None:
            return self._sdk
        try:
            return apple_fm_sdk.load_sdk()
        except ImportError as exc:
            error = BackendError(BackendErrorKind.UNAVAILABLE, _missing_sdk_detail(exc))
            report_backend_failure(self._backend_id, "model_load", error)
            raise error from exc

    async def _stream_locked(
        self, sdk: Any, request: CompletionRequest
    ) -> AsyncIterator[CompletionChunk]:
        instructions, memory, history = _split_messages(request.messages)
        tools, omitted = _select_tools(request.tools)
        for name in omitted:
            logger.warning("apple-fm tool omitted: unsupported schema name={}", name)
        fingerprint = (instructions, memory, tuple(_render_tool(spec) for spec in tools))
        rendered = tuple(_render_message(message) for message in history)

        conversation_id = request.conversation_id
        entry = self._sessions.get(conversation_id) if conversation_id is not None else None
        newest_is_user = bool(history) and isinstance(history[-1], UserMessage)
        reuse = (
            entry is not None
            and newest_is_user
            and entry.fingerprint == fingerprint
            and entry.absorbed == rendered[:-1]
        )
        is_new = not reuse
        if reuse and entry is not None:
            self._sessions.move_to_end(conversation_id)  # type: ignore[arg-type]
            prompt = _render_message(history[-1])
            logger.debug("apple-fm session reused conversation_id={}", conversation_id)
        else:
            if entry is not None:
                logger.info("apple-fm session rebuilt conversation_id={}", conversation_id)
                await self._discard(conversation_id, entry)
                entry = None
            entry = await self._open_session(sdk, fingerprint, tools, instructions)
            prompt = "\n".join(part for part in rendered if part)
        if memory:
            prompt = "Recalled memory:\n" + "\n".join(memory) + "\n\n" + prompt

        bridge = entry.bridge
        bridge.executor = request.tool_executor
        bridge.sink = capture_stream_push(entry.session)
        bridge.produced = []
        if is_new and conversation_id is not None:
            await self._remember(conversation_id, entry)

        completed = False
        started = time.monotonic()
        finish_reason = "stop"
        segment_text = ""
        try:
            stream = entry.session.generate(
                prompt,
                stream=True,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
            )
            async with aclosing(stream) as sdk_chunks:
                async for chunk in sdk_chunks:
                    content = chunk.content
                    if isinstance(content, ToolCall):
                        bridge.produced.append(_render_assistant(segment_text, (content,)))
                        segment_text = ""
                        yield ToolCallChunk(call=content)
                        continue
                    if not isinstance(content, str):
                        raise BackendError(
                            BackendErrorKind.BAD_RESPONSE,
                            f"unexpected stream content {type(content).__name__}",
                        )
                    if content:
                        segment_text += content
                        yield TextDelta(content, incremental=True)
                    if chunk.finish_reason is not None:
                        finish_reason = chunk.finish_reason
            bridge.produced.append(_render_assistant(segment_text, ()))
            entry.absorbed = rendered + tuple(bridge.produced)
            completed = True
            duration_ms = int((time.monotonic() - started) * 1000)
            yield Done(
                finish_reason=finish_reason,
                model=self._model,
                duration_ms=duration_ms,
            )
        except BackendError:
            raise
        except Exception as exc:  # noqa: BLE001 - classified into a backend error
            kind = classify_error(exc)
            error = BackendError(
                kind,
                f"{type(exc).__name__}: {exc}",
                diagnostic=_sdk_diagnostic(exc),
            )
            report_backend_failure(self._backend_id, "generation", error)
            logger.debug("apple-fm generation failure detail={}", exc)
            raise error from exc
        finally:
            bridge.sink = None
            bridge.executor = None
            if not completed:
                await self._discard(conversation_id, entry)
            elif conversation_id is None:
                # No-id requests use uncached sessions.
                await self._close_session(entry.session)

    async def _remember(self, conversation_id: str, entry: _SessionEntry) -> None:
        self._sessions[conversation_id] = entry
        self._sessions.move_to_end(conversation_id)
        while len(self._sessions) > self._max_sessions:
            _, evicted = self._sessions.popitem(last=False)
            logger.info("apple-fm session evicted max_sessions={}", self._max_sessions)
            await self._close_session(evicted.session)

    async def _discard(self, conversation_id: str | None, entry: _SessionEntry | None) -> None:
        if conversation_id is not None and entry is not None:
            if self._sessions.get(conversation_id) is entry:
                del self._sessions[conversation_id]
        if entry is not None:
            await self._close_session(entry.session)

    async def _open_session(
        self,
        sdk: Any,
        fingerprint: tuple[Any, ...],
        tools: Sequence[ToolSpec],
        instructions: str | None,
    ) -> _SessionEntry:
        bridge = _Bridge()
        callables = [synthesize_tool_callable(spec, self._make_on_call(bridge)) for spec in tools]
        try:
            session = await asyncio.to_thread(
                sdk.AsyncSession, instructions=instructions, tools=callables or None
            )
        except Exception as exc:  # noqa: BLE001 - classified into a backend error
            kind = classify_error(exc)
            error = BackendError(
                kind,
                f"{type(exc).__name__}: {exc}",
                diagnostic=_sdk_diagnostic(exc),
            )
            report_backend_failure(self._backend_id, "model_load", error)
            raise error from exc
        for func, spec in zip(callables, tools, strict=True):
            attach_exact_schema(func, spec)
        return _SessionEntry(session=session, fingerprint=fingerprint, absorbed=(), bridge=bridge)

    def _make_on_call(self, bridge: _Bridge) -> Any:
        def on_call(call: ToolCall) -> str:
            # Runs on the SDK stream thread.  Push the call marker into the
            # chunk stream first (it orders the call among the deltas), then
            # block until the loop executed the call and returned its result.
            if bridge.sink is None or not bridge.sink(call):
                return "[tool error] internal: no stream channel for the tool call"
            if bridge.executor is None:
                return "[tool error] internal: no tool executor for the tool call"
            result = bridge.executor.submit(call)
            bridge.produced.append(_render_tool_result(result.tool_call_id, result.content))
            return result.content

        return on_call

    async def _close_session(self, session: Any) -> None:
        try:
            aclose = getattr(session, "aclose", None)
            if aclose is not None:
                await aclose()
        except Exception as exc:  # noqa: BLE001 - closing must never fail a turn
            report_backend_failure(
                self._backend_id,
                "session_close",
                BackendError(
                    BackendErrorKind.UNAVAILABLE,
                    "apple-fm session close failed",
                    diagnostic=_sdk_diagnostic(exc),
                ),
            )
            logger.debug("apple-fm session close failed", exc_info=True)


def _select_tools(
    specs: Sequence[ToolSpec],
) -> tuple[list[ToolSpec], list[str]]:
    supported: list[ToolSpec] = []
    omitted: list[str] = []
    for spec in specs:
        if is_supported_tool_schema(spec.parameters):
            supported.append(spec)
        else:
            omitted.append(spec.name)
    return supported, omitted


def _missing_sdk_detail(exc: BaseException) -> str:
    return (
        "apple-foundation-models SDK is not installed; "
        "install the optional extra: uv sync --all-packages --extra apple-fm "
        f"(import error: {exc})"
    )


def _sdk_diagnostic(exc: BaseException) -> str:
    """Safe native SDK failure metadata: class plus available status/code."""

    parts = [type(exc).__name__]
    for attribute in ("status", "status_code", "code", "error_code"):
        value = getattr(exc, attribute, None)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            parts.append(f"{attribute}={value}")
    return " ".join(parts)
