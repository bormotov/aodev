"""Pure mapping between domain objects and llama.cpp chat format."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from aodev_core.domain import (
    AssistantMessage,
    CompletionChunk,
    Done,
    Message,
    TextDelta,
    ToolCall,
    ToolCallChunk,
    ToolSpec,
    Usage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import IdGenerator

# Gemma 4 tool-call frame markers, per the model's canonical chat template
# (the model renders calls as `<|tool_call>call:<name>{<args>}<tool_call|>`
# inside response content when tools are advertised).
FRAME_START = "<|tool_call>call:"
FRAME_END = "<tool_call|>"
JSON_FRAME_START = "<tool_call>"
JSON_FRAME_END = "</tool_call>"

# The template's string delimiter inside call arguments (`<|"|>` replaces `"`).
FRAME_QUOTE = '<|"|>'

# Upper bound on frame data buffered across chunks before the response is
# rejected as malformed.
MAX_PENDING_FRAME_BYTES = 64 * 1024


def messages_to_llamacpp(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert domain messages to llama.cpp chat messages."""

    tool_names = _tool_call_names(messages)
    converted: list[dict[str, Any]] = []
    for message in messages:
        entry: dict[str, Any] = {"role": message.role, "content": message.text}
        if isinstance(message, AssistantMessage) and message.tool_calls:
            entry["tool_calls"] = [
                {
                    "id": call.id,
                    "function": {
                        "name": call.name,
                        # The Gemma 4 template requires arguments as an object.
                        "arguments": dict(call.arguments),
                    },
                }
                for call in message.tool_calls
            ]
        if message.role == "tool":
            entry["tool_call_id"] = message.tool_call_id
            if message.tool_call_id is not None and message.tool_call_id in tool_names:
                entry["name"] = tool_names[message.tool_call_id]
        converted.append(entry)
    return converted


def tools_to_llamacpp(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    """Convert domain tool specs to llama.cpp function schema."""

    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": dict(tool.parameters),
            },
        }
        for tool in tools
    ]


def chunks_from_message(
    message: Mapping[str, Any],
    ids: IdGenerator,
) -> list[CompletionChunk]:
    """Convert one completed llama.cpp response message to chunks.

    The input is a finished response rather than a live stream, so the text
    delta it produces leaves ``incremental`` unset and repetition detection
    skips it.
    """

    chunks: list[CompletionChunk] = []
    content = message.get("content")
    if isinstance(content, str) and content:
        chunks.append(TextDelta(content))
    raw_calls = message.get("tool_calls")
    if raw_calls is not None:
        if not isinstance(raw_calls, list):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "response message.tool_calls must be a list",
            )
        for raw_call in raw_calls:
            chunks.append(ToolCallChunk(_tool_call_from_llamacpp(raw_call, ids)))
    return chunks


def done_from_response(data: Mapping[str, Any]) -> Done:
    """Build the final chunk from a llama.cpp done response."""

    reason = data.get("done_reason")
    finish_reason = reason if isinstance(reason, str) and reason else "stop"
    return Done(finish_reason=finish_reason, usage=_usage_from_response(data))


def _tool_call_names(messages: Sequence[Message]) -> dict[str, str]:
    names: dict[str, str] = {}
    for message in messages:
        if isinstance(message, AssistantMessage):
            for call in message.tool_calls:
                names[call.id] = call.name
    return names


def parse_arguments(value: Any, label: str) -> dict[str, Any]:
    """Decode tool-call arguments as an object or a JSON object string.

    Malformed input fails with ``bad_response``; the error detail never
    contains the raw arguments.
    """

    if value is None:
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                f"{label} arguments are incomplete or invalid JSON",
            ) from None
        if not isinstance(decoded, Mapping):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                f"{label} arguments must decode to an object",
            )
        return dict(decoded)
    raise BackendError(
        BackendErrorKind.BAD_RESPONSE,
        f"{label} arguments must be an object or JSON text",
    )


def _tool_call_from_llamacpp(raw_call: Any, ids: IdGenerator) -> ToolCall:
    if not isinstance(raw_call, Mapping):
        raise BackendError(BackendErrorKind.BAD_RESPONSE, "tool call must be an object")
    function = raw_call.get("function")
    if not isinstance(function, Mapping):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool call is missing its function",
        )
    name = function.get("name")
    if not isinstance(name, str) or not name:
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool call is missing its function name",
        )
    arguments = parse_arguments(function.get("arguments"), "tool call")
    call_id = raw_call.get("id")
    if not isinstance(call_id, str) or not call_id:
        call_id = ids.new_id()
    return ToolCall(id=call_id, name=name, arguments=arguments)


class _CallFragments:
    """Accumulated fragments of one streamed structured tool call."""

    __slots__ = ("id", "name", "args_text", "args_object")

    def __init__(self) -> None:
        self.id: str | None = None
        self.name = ""
        self.args_text = ""
        self.args_object: Mapping[str, Any] | None = None


class ToolCallAssembler:
    """Assembles streamed ``delta.tool_calls`` fragments into complete calls.

    Fragments carrying a provider ``index`` are merged per index; a fragment
    without an index is one complete call. Name and JSON argument fragments are
    concatenated per call. The complete set is validated at the terminal
    boundary, before any call is emitted, so a malformed completion dispatches
    nothing.
    """

    def __init__(self, ids: IdGenerator) -> None:
        self._ids = ids
        self._indexed: dict[int, _CallFragments] = {}
        self._unindexed: list[_CallFragments] = []

    def add(self, raw_call: Any) -> None:
        """Accumulate one structured ``delta.tool_calls`` fragment."""

        if not isinstance(raw_call, Mapping):
            raise BackendError(BackendErrorKind.BAD_RESPONSE, "tool call must be an object")
        function = raw_call.get("function")
        if not isinstance(function, Mapping):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool call is missing its function",
            )
        fragments = self._bucket(raw_call)
        call_id = raw_call.get("id")
        if isinstance(call_id, str) and call_id:
            if fragments.id is None:
                fragments.id = call_id
            elif fragments.id != call_id:
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE,
                    "tool call fragments disagree on their id",
                )
        name = function.get("name")
        if name is not None:
            if not isinstance(name, str):
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE,
                    "tool call function name must be a string",
                )
            fragments.name += name
        self._add_arguments(fragments, function.get("arguments"))

    def complete(self) -> list[ToolCall]:
        """Validate the accumulated set and return complete calls in order.

        Indexed calls are emitted in index order, followed by calls that
        arrived without an index. Every call receives exactly one id: its
        provider id when present, a generated id otherwise.
        """

        ordered = [self._indexed[index] for index in sorted(self._indexed)]
        ordered.extend(self._unindexed)
        return [self._complete_call(fragments) for fragments in ordered]

    def _bucket(self, raw_call: Mapping[str, Any]) -> _CallFragments:
        index = raw_call.get("index")
        if isinstance(index, int) and not isinstance(index, bool):
            fragments = self._indexed.setdefault(index, _CallFragments())
            return fragments
        fragments = _CallFragments()
        self._unindexed.append(fragments)
        return fragments

    def _add_arguments(self, fragments: _CallFragments, arguments: Any) -> None:
        if arguments is None:
            return
        if isinstance(arguments, Mapping):
            if fragments.args_object is not None or fragments.args_text:
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE,
                    "tool call arguments mix object and JSON text forms",
                )
            fragments.args_object = dict(arguments)
            return
        if isinstance(arguments, str):
            if fragments.args_object is not None:
                raise BackendError(
                    BackendErrorKind.BAD_RESPONSE,
                    "tool call arguments mix object and JSON text forms",
                )
            fragments.args_text += arguments
            return
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool call arguments must be an object or JSON text",
        )

    def _complete_call(self, fragments: _CallFragments) -> ToolCall:
        if not fragments.name:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool call is missing its function name",
            )
        if fragments.args_object is not None:
            arguments = dict(fragments.args_object)
        else:
            arguments = parse_arguments(fragments.args_text or None, "tool call")
        call_id = fragments.id or self._ids.new_id()
        return ToolCall(id=call_id, name=fragments.name, arguments=arguments)


class GemmaFrameDecoder:
    """Recognizes supported tool-call frames in streamed response content.

    Per the model's canonical chat template a frame is
    ``<|tool_call>call:<name>{<arguments>}<tool_call|>``, where argument
    values follow the template's ``format_argument`` grammar (strings are
    delimited by ``<|"|>``). Complete frames become typed calls and never
    appear in the visible text. Possible frame prefixes and in-frame data are
    buffered across chunks; a response that ends inside a committed frame is
    malformed. Generic JSON frames use ``<tool_call>{...}</tool_call>``.
    """

    def __init__(self, ids: IdGenerator, *, allow_gemma: bool = True) -> None:
        self._ids = ids
        self._pending = ""
        self._calls: list[ToolCall] = []
        self._markers = (JSON_FRAME_START, FRAME_START) if allow_gemma else (JSON_FRAME_START,)

    def feed(self, text: str) -> str:
        """Consume content text and return the part safe to display now."""

        self._pending += text
        visible: list[str] = []
        while True:
            matches = []
            for marker in self._markers:
                end_marker = FRAME_END if marker == FRAME_START else JSON_FRAME_END
                start = self._pending.find(marker)
                if start >= 0:
                    matches.append((start, marker, end_marker))
            if not matches:
                hold = _hold_length(self._pending, self._markers)
                visible.append(self._pending[: len(self._pending) - hold])
                self._pending = self._pending[len(self._pending) - hold :] if hold else ""
                return "".join(visible)
            start, marker, end_marker = min(matches, key=lambda match: match[0])
            visible.append(self._pending[:start])
            end = self._pending.find(end_marker, start + len(marker))
            if end < 0:
                self._pending = self._pending[start:]
                if len(self._pending) > MAX_PENDING_FRAME_BYTES:
                    raise BackendError(
                        BackendErrorKind.BAD_RESPONSE,
                        "tool-call frame exceeded the pending size limit",
                    )
                return "".join(visible)
            body = self._pending[start + len(marker) : end]
            if marker == JSON_FRAME_START:
                self._calls.append(self._decode_json_frame(body))
            else:
                self._calls.append(self._decode_frame(body))
            self._pending = self._pending[end + len(end_marker) :]

    def complete(self) -> tuple[str, list[ToolCall]]:
        """Flush remaining text and return the decoded calls.

        A pending frame at the end of generation makes the whole completion
        malformed, so no call from it is dispatched.
        """

        if any(marker in self._pending for marker in self._markers):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "response ended with an incomplete tool-call frame",
            )
        tail = self._pending
        self._pending = ""
        return tail, list(self._calls)

    def _decode_frame(self, body: str) -> ToolCall:
        name, arguments = _parse_frame_body(body)
        return ToolCall(id=self._ids.new_id(), name=name, arguments=arguments)

    def _decode_json_frame(self, body: str) -> ToolCall:
        try:
            decoded = json.loads(body)
        except json.JSONDecodeError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "JSON tool-call frame is invalid",
            ) from None
        if not isinstance(decoded, Mapping):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "JSON tool-call frame must be an object",
            )
        name = decoded.get("name")
        if not isinstance(name, str) or not name:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "JSON tool-call frame is missing its name",
            )
        arguments = parse_arguments(decoded.get("arguments"), "JSON tool-call frame")
        return ToolCall(id=self._ids.new_id(), name=name, arguments=arguments)


def _parse_frame_body(body: str) -> tuple[str, dict[str, Any]]:
    """Parse ``<name>{<arguments>}`` as the model's template renders it.

    Argument values follow the template's ``format_argument`` grammar: strings
    are delimited by ``<|"|>`` (plain double quotes are also accepted), keys
    are bare, and objects, arrays and bare number/boolean/null tokens nest.
    """

    body = body.strip()
    open_index = body.find("{")
    if open_index < 0:
        name = body.strip()
        if not name:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool-call frame is missing its name",
            )
        return name, {}
    name = body[:open_index].strip()
    if not name:
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool-call frame is missing its name",
        )
    arguments, end = _parse_value(body, open_index)
    if body[end:].strip():
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool-call frame arguments end with trailing data",
        )
    return name, arguments


def _skip_space(text: str, index: int) -> int:
    while index < len(text) and text[index] in " \t\r\n":
        index += 1
    return index


def _parse_value(text: str, index: int) -> tuple[Any, int]:
    index = _skip_space(text, index)
    if index >= len(text):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool-call frame arguments are incomplete",
        )
    if text.startswith(FRAME_QUOTE, index):
        start = index + len(FRAME_QUOTE)
        close = text.find(FRAME_QUOTE, start)
        if close < 0:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool-call frame arguments are incomplete",
            )
        return text[start:close], close + len(FRAME_QUOTE)
    if text[index] == "{":
        return _parse_object(text, index)
    if text[index] == "[":
        return _parse_array(text, index)
    if text[index] == '"':
        try:
            decoded, end = json.JSONDecoder().raw_decode(text, index)
        except json.JSONDecodeError:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool-call frame arguments are incomplete or invalid",
            ) from None
        return decoded, end
    end = index
    while end < len(text) and text[end] not in ",}]":
        end += 1
    token = text[index:end].strip()
    if token == "true":
        return True, end
    if token == "false":
        return False, end
    if token == "null":
        return None, end
    try:
        return int(token), end
    except ValueError:
        pass
    try:
        return float(token), end
    except ValueError:
        pass
    if token:
        return token, end
    raise BackendError(
        BackendErrorKind.BAD_RESPONSE,
        "tool-call frame arguments are incomplete",
    )


def _parse_object(text: str, index: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    index = _skip_space(text, index + 1)
    if index < len(text) and text[index] == "}":
        return result, index + 1
    while True:
        index = _skip_space(text, index)
        if index >= len(text):
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool-call frame arguments are incomplete",
            )
        if text.startswith(FRAME_QUOTE, index):
            key, index = _parse_value(text, index)
        else:
            end = index
            while end < len(text) and text[end] not in ":,}":
                end += 1
            key = text[index:end].strip()
            index = end
        if not key:
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool-call frame arguments are incomplete",
            )
        index = _skip_space(text, index)
        if index >= len(text) or text[index] != ":":
            raise BackendError(
                BackendErrorKind.BAD_RESPONSE,
                "tool-call frame arguments are incomplete",
            )
        value, index = _parse_value(text, index + 1)
        result[key] = value
        index = _skip_space(text, index)
        if index < len(text) and text[index] == ",":
            index += 1
            continue
        if index < len(text) and text[index] == "}":
            return result, index + 1
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool-call frame arguments are incomplete",
        )


def _parse_array(text: str, index: int) -> tuple[list[Any], int]:
    result: list[Any] = []
    index = _skip_space(text, index + 1)
    if index < len(text) and text[index] == "]":
        return result, index + 1
    while True:
        value, index = _parse_value(text, index)
        result.append(value)
        index = _skip_space(text, index)
        if index < len(text) and text[index] == ",":
            index += 1
            continue
        if index < len(text) and text[index] == "]":
            return result, index + 1
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "tool-call frame arguments are incomplete",
        )


def _hold_length(text: str, markers: Sequence[str]) -> int:
    """Length of the trailing suffix that could still grow into a frame marker."""

    longest = min(len(text), max(map(len, markers)) - 1)
    for keep in range(longest, 0, -1):
        if any(marker.startswith(text[-keep:]) for marker in markers):
            return keep
    return 0


def reconcile_calls(
    structured: Sequence[ToolCall],
    framed: Sequence[ToolCall],
) -> list[ToolCall]:
    """Give structured output precedence when both representations agree.

    Structured calls carry the provider's identity, so they win whenever the
    two representations describe the same ordered calls. Identical repeated
    calls within one representation are preserved; conflicting dual
    representations are ambiguous and malformed.
    """

    if not framed:
        return list(structured)
    if not structured:
        return list(framed)
    if len(structured) != len(framed) or any(
        _normalized(left) != _normalized(right)
        for left, right in zip(structured, framed, strict=True)
    ):
        raise BackendError(
            BackendErrorKind.BAD_RESPONSE,
            "response contains conflicting tool-call representations",
        )
    return list(structured)


def _normalized(call: ToolCall) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Comparable identity for a call: its name and JSON-normalized arguments."""

    return (
        call.name,
        tuple(
            sorted(
                (key, json.dumps(value, sort_keys=True, ensure_ascii=False))
                for key, value in call.arguments.items()
            )
        ),
    )


def _usage_from_response(data: Mapping[str, Any]) -> Usage | None:
    prompt_tokens = data.get("prompt_eval_count")
    completion_tokens = data.get("eval_count")
    if prompt_tokens is None and completion_tokens is None:
        return None
    return Usage(
        prompt_tokens=int(prompt_tokens or 0),
        completion_tokens=int(completion_tokens or 0),
    )
