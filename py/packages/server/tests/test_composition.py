"""Tests for the shared tool registry factory (``build_tools``)."""

from __future__ import annotations

from aodev_core.domain import Capabilities, ToolMode
from aodev_inference import StubInferenceBackend
from aodev_server.composition import build_tools
from aodev_server.tools import EchoTool
from aodev_server.workspace import CdTool


class _FakeBackend:
    """A backend stub carrying only the capabilities the factory reads."""

    def __init__(self, tool_mode: ToolMode) -> None:
        self.capabilities = Capabilities(tool_mode=tool_mode, stateful=False, reports_usage=False)

    async def stream(self, request):  # pragma: no cover - not used by factory tests
        if False:  # pragma: no cover - make this an async generator
            yield
        return  # type: ignore[unreachable]

    async def check(self, load: bool = False):
        from aodev_core.domain import BackendStatus

        return BackendStatus(ok=True)

    async def aclose(self) -> None: ...


def tool_names(registry) -> list[str]:
    return [spec.name for spec in registry.specs()]


def test_build_tools_mode_none_is_empty() -> None:
    registry = build_tools(_FakeBackend(ToolMode.none), None)

    assert tool_names(registry) == []


def test_build_tools_client_no_root_is_echo_only(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), None)

    assert tool_names(registry) == ["echo"]


def test_build_tools_client_with_root_adds_workspace_tools(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path)

    assert tool_names(registry) == ["echo", "cd", "ls", "read", "grep"]


def test_build_tools_native_with_root_adds_workspace_tools(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.native), tmp_path)

    assert tool_names(registry) == ["echo", "cd", "ls", "read", "grep"]


def test_build_tools_returns_fresh_workspaces_per_call(tmp_path) -> None:
    first = build_tools(_FakeBackend(ToolMode.client), tmp_path)
    second = build_tools(_FakeBackend(ToolMode.client), tmp_path)

    first_cd = next(t for t in first._tools.values() if isinstance(t, CdTool))
    second_cd = next(t for t in second._tools.values() if isinstance(t, CdTool))

    assert first_cd is not second_cd
    assert first_cd._workspace.cwd == "."
    assert second_cd._workspace.cwd == "."


def test_build_tools_echo_spec_has_required_text() -> None:
    registry = build_tools(StubInferenceBackend("stub"), None)
    echo = next(t for t in registry._tools.values() if isinstance(t, EchoTool))

    assert echo.spec.name == "echo"
    assert echo.spec.parameters["required"] == ["text"]
