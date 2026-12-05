"""Tests for the deterministic ``echo`` tool."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from aodev_core.domain import ToolCall
from aodev_server.tools import ToolArgumentError
from aodev_server.workspace import (
    CdTool,
    ExecError,
    ExecTool,
    Workspace,
    WorkspaceError,
)


def build(tmp_path: Path) -> tuple[Workspace, ExecTool]:
    workspace = Workspace(tmp_path)
    return workspace, ExecTool(workspace)


async def invoke(tool, call_id: str = "call-1", **arguments) -> object:
    return await tool.invoke(ToolCall(id=call_id, name=tool.spec.name, arguments=arguments))


# -- 1.1: schema, argument validation, cwd resolution -----------------------


def test_echo_schema_advertises_required_command() -> None:
    _, tool = build(Path(tempfile.mkdtemp()))

    assert tool.spec.name == "exec"
    assert tool.spec.parameters["required"] == ["command"]
    assert tool.spec.parameters["properties"]["command"]["type"] == "string"
    assert "cwd" in tool.spec.parameters["properties"]
    assert tool.spec.parameters["additionalProperties"] is False
    assert "not a shell command or chain" in tool.spec.description
    assert "do not prefix it with 'cd'" in tool.spec.description
    assert "Use 'cwd'" in tool.spec.description
    assert "absolute path inside it" in tool.spec.parameters["properties"]["cwd"]["description"]


async def test_exec_runs_in_workspace_root_by_default(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    _, tool = build(tmp_path)

    result = await invoke(tool, command="cat notes.txt")

    assert "hello" in result.content


async def test_exec_explicit_cwd_is_relative_to_the_root(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.txt").write_text("sub content\n", encoding="utf-8")
    _, tool = build(tmp_path)

    result = await invoke(tool, command="cat notes.txt", cwd="sub")

    assert "sub content" in result.content


async def test_exec_defaults_to_current_directory_after_cd(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("root content\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.txt").write_text("sub content\n", encoding="utf-8")
    workspace, tool = build(tmp_path)
    cd = CdTool(workspace)
    await invoke(cd, path="sub")

    result = await invoke(tool, command="cat notes.txt")

    assert "sub content" in result.content


async def test_exec_empty_cwd_uses_current_directory(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.txt").write_text("sub content\n", encoding="utf-8")
    workspace, tool = build(tmp_path)
    await invoke(CdTool(workspace), path="sub")

    result = await invoke(tool, command="cat notes.txt", cwd="")

    assert "sub content" in result.content


async def test_exec_quoted_arguments(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    result = await invoke(tool, command='printf %s "a b c"')

    assert "a b c" in result.content


async def test_exec_rejects_empty_and_missing_command(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="non-empty string"):
        await invoke(tool, command="")
    with pytest.raises(ToolArgumentError, match="requires a 'command' argument"):
        await invoke(tool)


async def test_exec_rejects_invalid_command_quoting(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(ExecError):
        await invoke(tool, command="echo 'unmatched")


async def test_exec_rejects_unknown_arguments(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="unexpected argument 'env'"):
        await invoke(tool, command="echo x", env="x")


async def test_exec_absolute_cwd_inside_workspace(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.txt").write_text("absolute cwd content\n", encoding="utf-8")
    _, tool = build(tmp_path)

    result = await invoke(tool, command="cat notes.txt", cwd=str(tmp_path / "sub"))

    assert "absolute cwd content" in result.content


async def test_exec_rejects_absolute_cwd_outside_workspace(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="inside the workspace root"):
        await invoke(tool, command="echo x", cwd=str(tmp_path.parent))


async def test_exec_rejects_absolute_cwd_traversal(tmp_path: Path) -> None:
    _, tool = build(tmp_path)
    traversal = tmp_path / ".." / tmp_path.name / "sub"

    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(tool, command="echo x", cwd=str(traversal))


async def test_exec_rejects_missing_absolute_cwd(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(WorkspaceError, match="no such file or directory"):
        await invoke(tool, command="echo x", cwd=str(tmp_path / "missing"))


async def test_exec_rejects_symlink_absolute_cwd(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    _, tool = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(tool, command="echo x", cwd=str(tmp_path / "link"))


async def test_exec_rejects_missing_cwd(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(WorkspaceError, match="no such file or directory"):
        await invoke(tool, command="echo x", cwd="no-such-dir")


async def test_exec_rejects_file_as_cwd(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hi\n", encoding="utf-8")
    _, tool = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not a directory"):
        await invoke(tool, command="echo x", cwd="notes.txt")


async def test_exec_rejects_escape_above_root(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(tool, command="echo x", cwd="..")


async def test_exec_rejects_symlink_cwd(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    _, tool = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(tool, command="echo x", cwd="link")


async def test_exec_invalid_cwd_fails_before_launch(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "file").write_text("not a directory", encoding="utf-8")
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    _, tool = build(tmp_path)
    launched = False

    def unexpected_launch(*args, **kwargs):
        nonlocal launched
        launched = True
        raise AssertionError("invalid cwd reached subprocess launch")

    monkeypatch.setattr("aodev_server.workspace.subprocess.Popen", unexpected_launch)

    invalid_cwds = [
        ("/tmp", ToolArgumentError),
        ("..", WorkspaceError),
        ("missing", WorkspaceError),
        ("file", WorkspaceError),
        ("link", WorkspaceError),
    ]
    for cwd, error_type in invalid_cwds:
        with pytest.raises(error_type):
            await invoke(tool, command="echo x", cwd=cwd)

    assert not launched


# -- 1.2: subprocess lifecycle and result serialization ---------------------


async def test_exec_captures_stdout_and_stderr(tmp_path: Path) -> None:
    (tmp_path / "emit.sh").write_text(
        "#!/bin/sh\necho out line\necho err line >&2\n", encoding="utf-8"
    )
    (tmp_path / "emit.sh").chmod(0o755)
    _, tool = build(tmp_path)

    result = await invoke(tool, command="./emit.sh")

    assert "out line" in result.content
    assert "err line" in result.content


async def test_exec_nonzero_exit_remains_a_tool_result(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    result = await invoke(tool, command="sh -c 'exit 3'")

    assert "exit_code=3" in result.content


async def test_exec_signal_termination_is_identifiable(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    result = await invoke(tool, command="sh -c 'kill -TERM $$'")

    assert "signal=15" in result.content


async def test_exec_output_is_truncated(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    result = await invoke(tool, command="python3 -c 'import sys; sys.stdout.write(\"x\" * 40000)'")

    assert "[truncated]" in result.content
    assert len(result.content.encode("utf-8")) <= 32 * 1024


async def test_exec_times_out_and_stops_process_group(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    result = await invoke(tool, command="sleep 60")

    assert "timeout=30s" in result.content
    assert "process group stopped" in result.content


async def test_exec_descendant_is_reaped_on_timeout(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    result = await invoke(tool, command="sh -c 'sleep 60 &'")

    # The shell exits immediately but its sleep child holds the pipe, so the
    # deadline applies and the whole process group is stopped.
    assert "timeout=30s" in result.content


async def test_exec_omits_service_credentials(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_TOKEN", "super-secret-value")
    _, tool = build(tmp_path)

    result = await invoke(tool, command="sh -c 'echo $AODEV_TOKEN'")

    assert "super-secret-value" not in result.content


async def test_exec_rejects_launch_failure(tmp_path: Path) -> None:
    _, tool = build(tmp_path)

    with pytest.raises(ExecError):
        await invoke(tool, command="no-such-command-xyz")


async def test_exec_respects_turn_local_cwd_independence(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("root content\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.txt").write_text("sub content\n", encoding="utf-8")
    workspace, tool = build(tmp_path)
    await invoke(CdTool(workspace), path="sub")
    await invoke(tool, command="cat notes.txt", cwd=".")
    result = await invoke(tool, command="cat notes.txt")

    assert "sub content" in result.content
