import pytest
from aodev_core.domain import ToolCall
from aodev_core.errors import ToolNotFound
from aodev_core.protocols import ToolRegistry as ToolRegistryProtocol
from aodev_core.tools import StubTool, ToolRegistry


async def test_stub_tool_reports_its_name_and_arguments() -> None:
    tool = StubTool("echo")
    result = await tool.invoke(ToolCall(id="call-1", name="echo", arguments={"raw": "hello"}))
    assert result.tool_call_id == "call-1"
    assert "echo" in result.content
    assert "hello" in result.content


def test_registry_resolves_and_lists_tools() -> None:
    echo = StubTool("echo")
    registry = ToolRegistry([echo])
    assert registry.get("echo") is echo
    assert registry.specs() == (echo.spec,)
    assert isinstance(registry, ToolRegistryProtocol)


def test_registry_reports_unknown_tools() -> None:
    with pytest.raises(ToolNotFound):
        ToolRegistry().get("missing")
