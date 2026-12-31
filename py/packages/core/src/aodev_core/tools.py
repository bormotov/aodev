"""Tool implementations owned by the core package."""

from __future__ import annotations

import concurrent.futures
import threading
from collections.abc import Iterable, Sequence
from dataclasses import replace

from aodev_core.authors import (
    BUILTIN_SOURCE_INSTANCE,
    BUILTIN_SOURCE_TYPE,
    TOOL_KIND,
    native_executor_author,
    tool_author_id,
)
from aodev_core.domain import Author, Skill, ToolCall, ToolResult, ToolSpec
from aodev_core.errors import ToolArgumentError, ToolExecutionError, ToolNotFound
from aodev_core.protocols import Tool
from aodev_core.skill_refs import built_in_skill_path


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


class LoadSkillTool:
    """Read one skill body from the turn-start agent configuration."""

    spec = ToolSpec(
        name="load_skill",
        description="Load an available Skill by its listed skill_id or unique name.",
        parameters={
            "type": "object",
            "properties": {"skill_id": {"type": "string"}},
            "required": ["skill_id"],
            "additionalProperties": False,
        },
    )

    def __init__(self, skills: tuple[Skill, ...], origins: tuple[str, ...] = ()) -> None:
        self._skills = {skill.id: skill for skill in skills}
        self._aliases: dict[str, Skill | None] = {}
        for index, skill in enumerate(skills):
            aliases = [skill.name]
            if index < len(origins) and origins[index] == "built-in":
                aliases.append(built_in_skill_path(skill.name))
            for alias in aliases:
                self._aliases[alias] = None if alias in self._aliases else skill

    def _resolve(self, value: object) -> Skill | None:
        if not isinstance(value, str):
            return None
        return self._skills.get(value) or self._aliases.get(value)

    def call_label(self, call: ToolCall) -> str | None:
        """Name the requested Skill for display, or ``None`` when unattached."""
        skill_id = call.arguments.get("skill_id")
        skill = self._resolve(skill_id)
        return skill.name if skill is not None else None

    async def invoke(self, call: ToolCall) -> ToolResult:
        skill_id = call.arguments.get("skill_id")
        skill = self._resolve(skill_id)
        if skill is None:
            raise ToolArgumentError("requested skill is not attached to this session")
        return ToolResult(tool_call_id=call.id, content=skill.body, loaded_skill_id=skill.id)


class ToolRegistry:
    """An in-memory tool registry keyed by tool name.

    Each entry records the identity of the producer behind it, encoded from the
    source type, the source instance and a producer key. Built-in registrations
    default the producer key to the tool's own name, which is exactly the
    identity the SQLite backfill assigns, so a tool keeps one identity across an
    upgrade. An agent-backed registration passes the agent's stable id instead,
    so the identity does not depend on the tool's advertised alias.

    Identity is fixed when the entry is registered and read back with
    :meth:`author_for`, so a provider-reported name or a call alias can never
    select it.
    """

    def __init__(
        self,
        tools: Iterable[Tool] = (),
        *,
        source_type: str = BUILTIN_SOURCE_TYPE,
        source_instance: str = BUILTIN_SOURCE_INSTANCE,
        producer_key: str | None = None,
    ) -> None:
        self._tools: dict[str, Tool] = {}
        self._authors: dict[str, Author] = {}
        for tool in tools:
            key = producer_key if producer_key is not None else tool.spec.name
            self._tools[tool.spec.name] = tool
            self._authors[tool.spec.name] = Author(
                kind=TOOL_KIND,
                id=tool_author_id(source_type, source_instance, key),
            )

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolNotFound(name) from None

    def author_for(self, name: str) -> Author:
        """The identity of the producer behind the registered entry ``name``."""

        try:
            return self._authors[name]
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

    def __init__(self) -> None:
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
                return ToolResult(
                    tool_call_id=call.id,
                    content=f"[aborted] {self._abort_detail}",
                    author=native_executor_author(),
                )
            settled = self._settled.pop(call.id, None)
            if settled is not None:
                return settled
            future: concurrent.futures.Future[ToolResult] = concurrent.futures.Future()
            self._waiters[call.id] = future
        return future.result()

    # -- loop side -----------------------------------------------------

    async def execute(
        self,
        call: ToolCall,
        resolved: tuple[Tool, Author] | Exception,
        *,
        reviewed_result: ToolResult | None = None,
        release: bool = True,
    ) -> ToolResult:
        """Run the resolved tool (or return a lookup diagnostic) and release its caller."""
        if reviewed_result is not None:
            result = reviewed_result
        elif isinstance(resolved, Exception):
            result = tool_failure_result(call, resolved, native_executor_author())
        else:
            tool, author = resolved
            try:
                result = replace(await tool.invoke(call), author=author)
            except Exception as exc:  # noqa: BLE001 - tool failures become error text
                result = tool_failure_result(call, exc, native_executor_author())
        if release:
            self.release_result(call.id, result)
        return result

    def release_result(self, call_id: str, result: ToolResult) -> None:
        if result.loaded_skill_id is not None:
            result = replace(result, loaded_skill_id=None)
        self._release(call_id, result)

    def reject(self, call: ToolCall, detail: str) -> None:
        """Release a caller without executing its call."""
        self._release(
            call.id, tool_failure_result(call, ToolExecutionError(detail), native_executor_author())
        )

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
                future.set_result(
                    ToolResult(
                        tool_call_id=call_id,
                        content=f"[aborted] {detail}",
                        author=native_executor_author(),
                    )
                )

    def _release(self, call_id: str, result: ToolResult) -> None:
        with self._lock:
            future = self._waiters.pop(call_id, None)
            if future is None:
                self._settled[call_id] = result
        if future is not None:
            future.set_result(result)


_TOOL_ERROR_PREFIX = "[tool error] "
_TOOL_ERROR_MAX_BYTES = 512


def tool_failure_result(call: ToolCall, error: Exception, author: Author) -> ToolResult:
    """Build an executor-authored reply from an explicitly safe explanation."""
    explanation = (
        " ".join(error.explanation.split()) if isinstance(error, ToolExecutionError) else ""
    )
    if not explanation:
        explanation = "An internal error prevented the tool from completing."
    content = f"{_TOOL_ERROR_PREFIX}{explanation}"
    encoded = content.encode("utf-8", errors="replace")
    if len(encoded) > _TOOL_ERROR_MAX_BYTES:
        content = encoded[: _TOOL_ERROR_MAX_BYTES - 3].decode("utf-8", errors="ignore") + "..."
    else:
        content = encoded.decode("utf-8")
    return ToolResult(
        tool_call_id=call.id,
        content=content,
        author=author,
    )
