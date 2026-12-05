"""Tests for the shared tool registry factory (``build_tools``)."""

from __future__ import annotations

from aodev_core.domain import Capabilities, ToolMode
from aodev_inference import StubInferenceBackend
from aodev_server.composition import build_tools, inventory_tool_registry
from aodev_server.config import LoadedBackends
from aodev_server.tools import EchoTool
from aodev_server.workspace import CatTool, CdTool, ExecTool, PwdTool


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

    assert tool_names(registry) == ["echo", "pwd", "cd", "ls", "read", "cat", "grep"]


def test_build_tools_native_with_root_adds_workspace_tools(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.native), tmp_path)

    assert tool_names(registry) == ["echo", "pwd", "cd", "ls", "read", "cat", "grep"]


def test_build_tools_returns_fresh_workspaces_per_call(tmp_path) -> None:
    first = build_tools(_FakeBackend(ToolMode.client), tmp_path)
    second = build_tools(_FakeBackend(ToolMode.client), tmp_path)

    first_cd = next(t for t in first._tools.values() if isinstance(t, CdTool))
    second_cd = next(t for t in second._tools.values() if isinstance(t, CdTool))

    assert first_cd is not second_cd
    assert first_cd._workspace.cwd == "."
    assert second_cd._workspace.cwd == "."


def test_build_tools_registers_cat_with_a_strict_path_schema(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path)

    cat = next(t for t in registry._tools.values() if isinstance(t, CatTool))

    assert cat.spec.name == "cat"
    assert cat.spec.parameters["required"] == ["path"]
    assert cat.spec.parameters["additionalProperties"] is False


def test_build_tools_native_mode_registers_cat(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.native), tmp_path)

    assert "cat" in tool_names(registry)


def test_build_tools_registers_pwd_for_tool_capable_backends(tmp_path) -> None:
    for backend in (StubInferenceBackend("stub"), _FakeBackend(ToolMode.native)):
        registry = build_tools(backend, tmp_path)
        assert "pwd" in tool_names(registry)
        assert isinstance(
            next(t for t in registry._tools.values() if t.spec.name == "pwd"), PwdTool
        )


def test_build_tools_without_a_workspace_omits_cat(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), None)

    assert "cat" not in tool_names(registry)
    assert "pwd" not in tool_names(registry)


def test_build_tools_mode_none_omits_cat(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.none), tmp_path)

    assert "cat" not in tool_names(registry)
    assert "pwd" not in tool_names(registry)


def test_build_tools_cat_shares_the_turn_local_workspace(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path)

    cat = next(t for t in registry._tools.values() if isinstance(t, CatTool))
    cd = next(t for t in registry._tools.values() if isinstance(t, CdTool))

    assert cat._workspace is cd._workspace


def test_build_tools_echo_spec_has_required_text() -> None:
    registry = build_tools(StubInferenceBackend("stub"), None)
    echo = next(t for t in registry._tools.values() if isinstance(t, EchoTool))

    assert echo.spec.name == "echo"
    assert echo.spec.parameters["required"] == ["text"]


def test_build_tools_edit_enabled_with_root_adds_edit_tool(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path, edit_enabled=True)

    assert tool_names(registry) == ["echo", "pwd", "cd", "ls", "read", "cat", "grep", "edit"]


def test_build_tools_edit_enabled_in_native_mode_adds_edit_tool(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.native), tmp_path, edit_enabled=True)

    assert tool_names(registry) == ["echo", "pwd", "cd", "ls", "read", "cat", "grep", "edit"]


def test_build_tools_edit_enabled_alone_leaves_exec_unavailable(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path, edit_enabled=True)

    assert "edit" in tool_names(registry)
    assert "exec" not in tool_names(registry)


def test_build_tools_exec_enabled_alone_leaves_edit_unavailable(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path, exec_enabled=True)

    assert "exec" in tool_names(registry)
    assert "edit" not in tool_names(registry)


def test_build_tools_edit_enabled_without_root_is_echo_only(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), None, edit_enabled=True)

    assert tool_names(registry) == ["echo"]


def test_build_tools_mode_none_omits_edit(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.none), tmp_path, edit_enabled=True)

    assert tool_names(registry) == []


def test_build_tools_write_enabled_adds_create_and_write_independently(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path, write_enabled=True)
    assert tool_names(registry) == [
        "echo",
        "pwd",
        "cd",
        "ls",
        "read",
        "cat",
        "grep",
        "create",
        "write",
    ]


def test_build_tools_write_enabled_native_and_mode_none(tmp_path) -> None:
    native = build_tools(_FakeBackend(ToolMode.native), tmp_path, write_enabled=True)
    none = build_tools(_FakeBackend(ToolMode.none), tmp_path, write_enabled=True)
    assert "create" in tool_names(native) and "write" in tool_names(native)
    assert tool_names(none) == []


def test_build_tools_exec_enabled_with_root_adds_both_execution_tools(tmp_path) -> None:
    for mode in (ToolMode.client, ToolMode.native):
        registry = build_tools(_FakeBackend(mode), tmp_path, exec_enabled=True)
        assert tool_names(registry) == [
            "echo",
            "pwd",
            "cd",
            "ls",
            "read",
            "cat",
            "grep",
            "exec",
            "shell",
        ]


def test_build_tools_exec_enabled_without_root_is_echo_only(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), None, exec_enabled=True)

    assert tool_names(registry) == ["echo"]


def test_build_tools_exec_disabled_with_root_is_echo_only(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path, exec_enabled=False)

    assert tool_names(registry) == ["echo", "pwd", "cd", "ls", "read", "cat", "grep"]


def test_build_tools_mode_none_exec_disabled_is_empty(tmp_path) -> None:
    registry = build_tools(_FakeBackend(ToolMode.none), tmp_path, exec_enabled=True)

    assert tool_names(registry) == []


def test_build_tools_exec_tool_is_an_exec_tool(tmp_path) -> None:
    registry = build_tools(StubInferenceBackend("stub"), tmp_path, exec_enabled=True)

    exec_tool = next(t for t in registry._tools.values() if isinstance(t, ExecTool))

    assert exec_tool.spec.name == "exec"
    assert exec_tool.spec.parameters["required"] == ["command"]


def test_inventory_tool_registry_uses_the_default_backend() -> None:
    loaded = LoadedBackends(
        configs=(),
        backends={"stub": StubInferenceBackend("stub"), "alt": StubInferenceBackend("alt")},
    )
    registry = inventory_tool_registry(loaded, None)
    assert tool_names(registry) == ["echo"]


def test_inventory_tool_registry_lists_cat_with_a_workspace(tmp_path) -> None:
    loaded = LoadedBackends(configs=(), backends={"stub": StubInferenceBackend("stub")})

    registry = inventory_tool_registry(loaded, tmp_path)

    assert "cat" in tool_names(registry)


def test_inventory_tool_registry_survives_an_inert_default_id() -> None:
    """Regular serve's inventory path works when the default ID is unusable."""
    loaded = LoadedBackends(configs=(), backends={"alt": StubInferenceBackend("alt")})
    registry = inventory_tool_registry(loaded, None)
    assert tool_names(registry) == ["echo"]
    empty = inventory_tool_registry(LoadedBackends(configs=(), backends={}), None)
    assert tool_names(empty) == []
