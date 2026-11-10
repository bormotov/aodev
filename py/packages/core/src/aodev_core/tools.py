"""Tool implementations owned by the core package."""

from __future__ import annotations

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
