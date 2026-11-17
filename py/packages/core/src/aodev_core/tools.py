"""Tool implementations owned by the core package."""

from __future__ import annotations

import concurrent.futures
import threading
from collections.abc import Iterable, Sequence

from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.errors import ToolNotFound
from aodev_core.protocols import Tool


class StubTool:
    """A deterministic tool that echoes its name and the arguments it received."""

    def __init__(self, name: str, description: str = "") -> None:
        self.spec = ToolSpec(name=name, description=description or f"Stub tool {name!r}.")

    async def invoke(self, call: ToolCall) -> ToolResult:
        return ToolResult(
            tool_call_id=call.id,
            content=(
                f"[stub-tool name={self.spec.name}] "
                f"received arguments={dict(call.arguments)!r} and would run here."
            ),
        )


class ToolRegistry:
    """An in-memory tool registry keyed by tool name."""

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools = {tool.spec.name: tool for tool in tools}

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolNotFound(name) from None

    def specs(self) -> Sequence[ToolSpec]:
        return tuple(tool.spec for tool in self._tools.values())


class NativeToolExecutor:
    """Loop-owned executor bridging native tool callbacks to the registry.

    A native backend registers callables with its SDK; each callable runs on
    the SDK's worker thread and calls :meth:`submit`, which blocks that thread
    until the loop has run the call through :meth:`execute`.  Tool failures are
    returned to the model as error-text results so generation can continue.
    """

    def __init__(self, tools: ToolRegistry) -> None:
        self._tools = tools
        self._lock = threading.Lock()
        self._waiters: dict[str, concurrent.futures.Future[ToolResult]] = {}
        self._settled: dict[str, ToolResult] = {}
        self._closed = False
        self._abort_detail = "tool executor is closed"

    # -- backend side (worker threads) ---------------------------------

    def submit(self, call: ToolCall) -> ToolResult:
        """Submit a call and block until the loop executed or rejected it."""
        with self._lock:
            if self._closed:
                return ToolResult(tool_call_id=call.id, content=f"[aborted] {self._abort_detail}")
            settled = self._settled.pop(call.id, None)
            if settled is not None:
                return settled
            future: concurrent.futures.Future[ToolResult] = concurrent.futures.Future()
            self._waiters[call.id] = future
        return future.result()

    # -- loop side -----------------------------------------------------

    async def execute(self, call: ToolCall) -> ToolResult:
        """Run a submitted call through the registry and release its caller."""
        try:
            tool = self._tools.get(call.name)
            try:
                result = await tool.invoke(call)
            except Exception as exc:  # noqa: BLE001 - tool failures become error text
                result = _error_result(call, f"{type(exc).__name__}: {exc}")
        except ToolNotFound as exc:
            result = _error_result(call, str(exc))
        self._release(call.id, result)
        return result

    def reject(self, call: ToolCall, detail: str) -> None:
        """Release a caller without executing its call."""
        self._release(call.id, _error_result(call, detail))

    def abort(self, detail: str) -> None:
        """Release every blocked caller and refuse later submissions."""
        with self._lock:
            self._closed = True
            self._abort_detail = detail
            waiters = list(self._waiters.items())
            self._waiters.clear()
            self._settled.clear()
        for call_id, future in waiters:
            if not future.done():
                future.set_result(ToolResult(tool_call_id=call_id, content=f"[aborted] {detail}"))

    def _release(self, call_id: str, result: ToolResult) -> None:
        with self._lock:
            future = self._waiters.pop(call_id, None)
            if future is None:
                self._settled[call_id] = result
        if future is not None:
            future.set_result(result)


def _error_result(call: ToolCall, detail: str) -> ToolResult:
    return ToolResult(tool_call_id=call.id, content=f"[tool error] {detail}")
