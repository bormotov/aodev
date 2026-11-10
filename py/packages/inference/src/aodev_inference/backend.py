"""Deterministic inference backend used for development and tests."""

from __future__ import annotations

from aodev_core.domain import Completion, CompletionRequest, Message, ToolCall

_TOOL_PREFIX = "/tool "


class StubInferenceBackend:
    """A backend that echoes the prompt instead of performing inference."""

    def __init__(self, name: str = "stub") -> None:
        self.name = name

    async def complete(self, request: CompletionRequest) -> Completion:
        last = request.messages[-1] if request.messages else None
        if last is not None and last.role == "user" and last.content.startswith(_TOOL_PREFIX):
            tool_call = _parse_tool_directive(last)
            if tool_call is not None:
                return Completion(tool_calls=(tool_call,))
        return Completion(content=self._reply(request.messages))

    def _reply(self, messages: tuple[Message, ...]) -> str:
        lines = [
            f"[stub-inference backend={self.name}] "
            f"model received {len(messages)} message(s) as the prompt:",
            "--- prompt ---",
            *(f"{message.role}: {message.content}" for message in messages),
            "--- end prompt ---",
            "and would answer here. No real inference was performed.",
        ]
        return "\n".join(lines)


def _parse_tool_directive(message: Message) -> ToolCall | None:
    parts = message.content.split(maxsplit=2)
    if len(parts) < 2:
        return None
    rest = parts[2] if len(parts) == 3 else ""
    return ToolCall(
        id="stub-call-1",
        name=parts[1],
        arguments={"raw": rest},
    )
