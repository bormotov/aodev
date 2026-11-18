"""Tests for the deterministic echo tool."""

from __future__ import annotations

import pytest
from aodev_core.domain import ToolCall
from aodev_server.tools import EchoTool, ToolArgumentError


async def test_echo_returns_text_verbatim_with_original_call_id() -> None:
    tool = EchoTool()

    result = await tool.invoke(ToolCall(id="call-1", name="echo", arguments={"text": "hello"}))

    assert result.content == "hello"
    assert result.tool_call_id == "call-1"


async def test_echo_returns_empty_text_successfully() -> None:
    tool = EchoTool()

    result = await tool.invoke(ToolCall(id="call-2", name="echo", arguments={"text": ""}))

    assert result.content == ""
    assert result.tool_call_id == "call-2"


async def test_echo_accepts_the_stub_raw_argument() -> None:
    tool = EchoTool()

    result = await tool.invoke(ToolCall(id="call-3", name="echo", arguments={"raw": "hello there"}))

    assert result.content == "hello there"
    assert result.tool_call_id == "call-3"


async def test_echo_spec_advertises_a_required_text_argument() -> None:
    tool = EchoTool()

    assert tool.spec.name == "echo"
    assert tool.spec.parameters["required"] == ["text"]
    assert tool.spec.parameters["properties"]["text"]["type"] == "string"


async def test_echo_rejects_text_and_raw_together() -> None:
    tool = EchoTool()

    with pytest.raises(ToolArgumentError, match="not both"):
        await tool.invoke(ToolCall(id="call-4", name="echo", arguments={"text": "a", "raw": "b"}))


async def test_echo_rejects_unknown_fields() -> None:
    tool = EchoTool()

    with pytest.raises(ToolArgumentError, match="unexpected argument 'extra'"):
        await tool.invoke(ToolCall(id="call-5", name="echo", arguments={"text": "a", "extra": "b"}))


async def test_echo_rejects_a_missing_payload() -> None:
    tool = EchoTool()

    with pytest.raises(ToolArgumentError, match="requires a 'text'"):
        await tool.invoke(ToolCall(id="call-6", name="echo", arguments={}))


@pytest.mark.parametrize("payload", [5, None, ["x"], {"a": 1}])
async def test_echo_rejects_non_string_payloads(payload: object) -> None:
    tool = EchoTool()

    with pytest.raises(ToolArgumentError, match="must be a string"):
        await tool.invoke(ToolCall(id="call-7", name="echo", arguments={"text": payload}))


async def test_echo_rejects_non_object_arguments() -> None:
    tool = EchoTool()

    with pytest.raises(ToolArgumentError, match="must be an object"):
        await tool.invoke(ToolCall(id="call-8", name="echo", arguments=["text"]))  # type: ignore[arg-type]
