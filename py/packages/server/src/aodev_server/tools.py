"""Deterministic agent tools shared by the CLI and HTTP compositions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from aodev_core.domain import Author, ToolCall, ToolResult, ToolSpec
from aodev_core.errors import ToolArgumentError as ToolArgumentError
from aodev_core.errors import ToolNotFound
from aodev_core.protocols import Tool, ToolRegistry
from aodev_core.tools import ToolRegistry as CoreToolRegistry


def checked_arguments(call: ToolCall, *allowed: str) -> Mapping[str, Any]:
    """Return the call's arguments after rejecting non-objects and unknown keys."""

    arguments = call.arguments
    if not isinstance(arguments, Mapping):
        raise ToolArgumentError("arguments must be an object")
    unknown = arguments.keys() - set(allowed)
    if unknown:
        allowed_names = ", ".join(allowed)
        reason = (
            f"Allowed arguments are {allowed_names}."
            if allowed_names
            else "This tool takes no arguments."
        )
        raise ToolArgumentError(reason, detail=f"unexpected argument {min(unknown)!r}")
    return arguments


class EchoTool:
    """Returns its text verbatim, including the stub backend's ``raw`` form."""

    spec = ToolSpec(
        name="echo",
        description="Return the provided text verbatim; useful for deterministic tests.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Text to return."}},
            "required": ["text"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        """Echo ``text`` (or the stub's ``raw`` payload) with the original call id."""

        arguments = checked_arguments(call, "text", "raw")
        has_text = "text" in arguments
        if has_text and "raw" in arguments:
            raise ToolArgumentError("echo accepts 'text' or 'raw', not both")
        if has_text:
            payload = arguments["text"]
        elif "raw" in arguments:
            payload = arguments["raw"]
        else:
            raise ToolArgumentError("echo requires a 'text' argument")
        if not isinstance(payload, str):
            raise ToolArgumentError("echo payload must be a string")
        return ToolResult(tool_call_id=call.id, content=payload)


class CombinedToolRegistry:
    """Add turn-local tools while preserving the underlying registry."""

    def __init__(self, base: ToolRegistry, extra: Sequence[Tool]) -> None:
        self._base = base
        self._extra = CoreToolRegistry(extra)

    def get(self, name: str) -> Tool:
        try:
            return self._extra.get(name)
        except ToolNotFound:
            return self._base.get(name)

    def author_for(self, name: str) -> Author:
        try:
            return self._extra.author_for(name)
        except ToolNotFound:
            return self._base.author_for(name)

    def specs(self) -> Sequence[ToolSpec]:
        return (*self._base.specs(), *self._extra.specs())
