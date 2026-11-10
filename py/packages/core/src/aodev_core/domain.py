"""Core domain objects.

Every object is immutable and uses opaque string identifiers. No node, host or
placement concept appears here. Mapping fields (tool arguments and parameter
schemas) are treated as read-only by convention: ``frozen=True`` is shallow and
does not deep-freeze their contents.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]

ROLES: tuple[Role, ...] = ("system", "user", "assistant", "tool")


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A request from the model to invoke a tool."""

    id: str
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Message:
    """A single message in a session history or a backend prompt."""

    id: str
    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """The description of a tool advertised to an inference backend."""

    name: str
    description: str = ""
    parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ToolResult:
    """The outcome of a tool invocation, linked to the originating call."""

    tool_call_id: str
    content: str


@dataclass(frozen=True, slots=True)
class Usage:
    """Token counts reported by an inference backend."""

    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Completion:
    """A backend response: either text, tool calls, or both."""

    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    finish_reason: str = "stop"
    usage: Usage | None = None


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    """A prompt sent to an inference backend."""

    messages: tuple[Message, ...] = ()
    tools: tuple[ToolSpec, ...] = ()
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class TextDelta:
    """A fragment of assistant text produced by a backend."""

    text: str


@dataclass(frozen=True, slots=True)
class ToolCallChunk:
    """A complete tool call produced by a backend."""

    call: ToolCall


@dataclass(frozen=True, slots=True)
class Done:
    """The final chunk of a completion stream."""

    finish_reason: str = "stop"
    usage: Usage | None = None


CompletionChunk = TextDelta | ToolCallChunk | Done


@dataclass(frozen=True, slots=True)
class BackendStatus:
    """The result of a backend readiness check."""

    ok: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class BackendConfig:
    """A named inference backend resource."""

    id: str
    kind: str
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AgentConfig:
    """The configuration that shapes how an agent drives a session."""

    id: str
    name: str
    system_prompt: str = ""
    max_steps: int = 8
    backend_id: str = "stub"


@dataclass(frozen=True, slots=True)
class Session:
    """A conversation context and its ordered history."""

    id: str
    messages: tuple[Message, ...] = ()


@dataclass(frozen=True, slots=True)
class MemoryRecord:
    """A single piece of persistent knowledge."""

    id: str
    text: str
