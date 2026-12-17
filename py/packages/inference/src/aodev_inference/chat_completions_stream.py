"""Provider-neutral decoding of Chat Completions SSE streams."""

from __future__ import annotations

import json
from collections.abc import AsyncIterable, AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

from aodev_core.domain import ReasoningDelta, TextDelta, ToolCall, Usage
from aodev_core.errors import BackendError, BackendErrorKind

_FINISH_REASONS = {"stop", "length", "tool_calls", "content_filter"}


async def sse_data(lines: AsyncIterable[str]) -> AsyncIterator[str]:
    data: list[str] = []
    async for line in lines:
        if not line:
            if data:
                yield "\n".join(data)
                data.clear()
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))


@dataclass(frozen=True)
class StreamDialect:
    """Provider-specific reasoning and error hooks for a stream."""

    provider: str
    error: Callable[[Any, bool], BackendError]
    terminal_error: Callable[[], BackendError]
    reasoning: Callable[[dict[str, Any]], str]

    def bad_response(self, detail: str) -> BackendError:
        return BackendError(BackendErrorKind.BAD_RESPONSE, f"{self.provider} {detail}")


def _usage(raw: Any, dialect: StreamDialect) -> Usage:
    if not isinstance(raw, dict):
        raise dialect.bad_response("usage must be an object")
    prompt, completion = raw.get("prompt_tokens"), raw.get("completion_tokens")
    if any(
        value is not None and (type(value) is not int or value < 0)
        for value in (prompt, completion)
    ):
        raise dialect.bad_response("usage contains an invalid token count")
    return Usage(prompt_tokens=prompt, completion_tokens=completion)


@dataclass
class _ToolFragments:
    dialect: StreamDialect
    id: str = ""
    name: str = ""
    arguments: str = ""

    def append(self, fragment: dict[str, Any]) -> None:
        identifier = fragment.get("id")
        if identifier is not None:
            if not isinstance(identifier, str) or (self.id and self.id != identifier):
                raise self.dialect.bad_response("tool call id is invalid or changed")
            self.id = identifier
        if fragment.get("type") not in (None, "function"):
            raise self.dialect.bad_response("tool call must be a function")
        function = fragment.get("function")
        if function is None:
            return
        if not isinstance(function, dict):
            raise self.dialect.bad_response("tool call function must be an object")
        name = function.get("name", "")
        arguments = function.get("arguments", "")
        if not isinstance(name, str) or not isinstance(arguments, str):
            raise self.dialect.bad_response("tool call fragments must be strings")
        self.name += name
        self.arguments += arguments

    def build(self) -> ToolCall:
        if not self.id.strip() or not self.name.strip():
            raise self.dialect.bad_response("tool call is missing an id or name")
        try:
            arguments = json.loads(self.arguments)
            json.dumps(arguments, allow_nan=False, ensure_ascii=False)
        except (ValueError, RecursionError):
            raise self.dialect.bad_response("tool call arguments are invalid JSON") from None
        if not isinstance(arguments, dict):
            raise self.dialect.bad_response("tool call arguments must be a JSON object")
        return ToolCall(id=self.id, name=self.name, arguments=arguments)


class StreamState:
    def __init__(self, dialect: StreamDialect) -> None:
        self._dialect = dialect
        self.model: str | None = None
        self.usage: Usage | None = None
        self._finish_reason: str | None = None
        self._tools: dict[int, _ToolFragments] = {}

    def accept(self, payload: str) -> list[TextDelta | ReasoningDelta]:
        try:
            data = json.loads(payload)
        except (ValueError, RecursionError):
            raise self._dialect.bad_response("stream event is invalid JSON") from None
        if not isinstance(data, dict):
            raise self._dialect.bad_response("stream event must be an object")
        if data.get("error") is not None:
            raise self._dialect.error(data["error"], True)
        if isinstance(model := data.get("model"), str) and model:
            self.model = model
        raw_usage = data.get("usage")
        if raw_usage is not None:
            self.usage = _usage(raw_usage, self._dialect)

        choices = data.get("choices")
        if choices is None or choices == []:
            return []
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise self._dialect.bad_response("stream event must contain at most one choice")
        choice = choices[0]
        reason = choice.get("finish_reason")
        if reason == "error":
            raise self._dialect.terminal_error()
        if reason is not None and (not isinstance(reason, str) or reason not in _FINISH_REASONS):
            raise self._dialect.bad_response("finish reason is invalid")
        delta = choice.get("delta")
        if delta is None:
            delta = {}
        if not isinstance(delta, dict):
            raise self._dialect.bad_response("delta must be an object")
        reasoning, content = self._dialect.reasoning(delta), delta.get("content")
        calls = delta.get("tool_calls")
        if self._finish_reason is not None:
            if content or reasoning or calls or reason not in (None, self._finish_reason):
                raise self._dialect.bad_response("stream emitted output after its finish reason")
        if calls is not None:
            self._accept_tools(calls)
        if reason is not None:
            self._finish_reason = reason
        chunks: list[TextDelta | ReasoningDelta] = []
        if reasoning:
            chunks.append(ReasoningDelta(reasoning, incremental=True))
        if isinstance(content, str) and content:
            chunks.append(TextDelta(content, incremental=True))
        return chunks

    def _accept_tools(self, calls: Any) -> None:
        if not isinstance(calls, list):
            raise self._dialect.bad_response("tool_calls must be a list")
        for fragment in calls:
            index = fragment.get("index") if isinstance(fragment, dict) else None
            if type(index) is not int or index < 0:
                raise self._dialect.bad_response("tool call needs a non-negative index")
            self._tools.setdefault(index, _ToolFragments(self._dialect)).append(fragment)

    def finish(self) -> tuple[str, list[ToolCall]]:
        if self._finish_reason is None:
            raise self._dialect.bad_response("stream ended without a finish reason")
        if bool(self._tools) != (self._finish_reason == "tool_calls"):
            raise self._dialect.bad_response("tool calls and finish reason do not match")
        calls = [self._tools[index].build() for index in sorted(self._tools)]
        if len({call.id for call in calls}) != len(calls):
            raise self._dialect.bad_response("stream contains duplicate tool call ids")
        return self._finish_reason, calls
