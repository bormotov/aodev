"""Deterministic agent tools shared by the CLI and HTTP compositions."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aodev_core.domain import ToolCall, ToolResult, ToolSpec


class ToolArgumentError(ValueError):
    """Raised when a tool call carries arguments outside the advertised schema."""


def checked_arguments(call: ToolCall, *allowed: str) -> Mapping[str, Any]:
    """Return the call's arguments after rejecting non-objects and unknown keys."""

    arguments = call.arguments
    if not isinstance(arguments, Mapping):
        raise ToolArgumentError("arguments must be an object")
    unknown = sorted(set(arguments).difference(allowed))
    if unknown:
        raise ToolArgumentError(f"unexpected argument {unknown[0]!r}")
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
