"""Tests for the workspace ``exec`` tool."""

from __future__ import annotations

import asyncio
import errno
import os
import shlex
import signal
from pathlib import Path

import pytest
from aodev_core.authors import client_executor_author
from aodev_core.domain import ToolCall
from aodev_core.tools import tool_failure_result
from aodev_server import workspace as workspace_module
from aodev_server.filesystem_names import FilesystemNameError
from aodev_server.tools import ToolArgumentError
from aodev_server.workspace import (
    CdTool,
    ExecError,
    ExecTool,
    ShellTool,
    Workspace,
    WorkspaceError,
)


def build(tmp_path: Path) -> tuple[Workspace, ExecTool]:
    workspace = Workspace(tmp_path)
    return workspace, ExecTool(workspace)


async def invoke(tool, call_id: str = "call-1", **arguments) -> object:
    return await tool.invoke(ToolCall(id=call_id, name=tool.spec.name, arguments=arguments))


# -- 1.1: schema, argument validation, cwd resolution -----------------------


def test_exec_and_shell_schemas_explain_tool_selection(tmp_path: Path) -> None:
    workspace = Workspace(tmp_path)
    for tool in (ExecTool(workspace), ShellTool(workspace)):
        parameters = tool.spec.parameters
        assert parameters["required"] == ["command"]
        assert parameters["properties"]["command"]["type"] == "string"
        assert "absolute path inside it" in parameters["properties"]["cwd"]["description"]
        assert parameters["additionalProperties"] is False

    direct = ExecTool(workspace).spec
    shell = ShellTool(workspace).spec
    assert '{"command":"make test","cwd":"subdir"}' in direct.description
    assert "Use 'shell'" in direct.description
    assert "'shell'" in direct.parameters["properties"]["command"]["description"]
    assert "/bin/sh" in shell.description
    assert "Use 'exec'" in shell.description
    assert "'exec'" in shell.parameters["properties"]["command"]["description"]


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

    result = await invoke(tool, command='printf %s "a b && $(pwd) | c"')

    assert "a b && $(pwd) | c" in result.content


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

    with pytest.raises(WorkspaceError, match="no such file or directory") as error:
        await invoke(tool, command="echo x", cwd=str(tmp_path / "missing"))

    assert error.value.explanation == "The working directory was not found."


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

    monkeypatch.setattr(asyncio.get_running_loop(), "subprocess_exec", unexpected_launch)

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


@pytest.mark.parametrize("tool_type", [ExecTool, ShellTool])
async def test_explicit_cwd_name_and_full_path_fail_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool_type
) -> None:
    async def unexpected_launch(*args, **kwargs):
        raise AssertionError("invalid cwd reached subprocess launch")

    monkeypatch.setattr(asyncio.get_running_loop(), "subprocess_exec", unexpected_launch)
    workspace = Workspace(tmp_path)
    tool = tool_type(workspace)
    with pytest.raises(FilesystemNameError, match="Invalid directory name in cwd: NUL"):
        await invoke(tool, command="echo x", cwd="invalid\0dir")

    (tmp_path / "sub").mkdir()
    launch_path = workspace.root / "sub"
    limit = len(os.fsencode(launch_path))

    def pathconf(path: str, setting: str) -> int:
        assert path == os.sep
        assert setting == "PC_PATH_MAX"
        return limit

    monkeypatch.setattr(os, "pathconf", pathconf)
    with pytest.raises(FilesystemNameError, match=f"Invalid path in cwd.*{limit} bytes"):
        await invoke(tool, command="echo x", cwd="sub")


@pytest.mark.parametrize("tool_type", [ExecTool, ShellTool])
async def test_native_cwd_length_failure_retains_cwd_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool_type
) -> None:
    (tmp_path / "sub").mkdir()
    tool = tool_type(Workspace(tmp_path))

    async def failed_launch(*args, **kwargs):
        raise OSError(errno.ENAMETOOLONG, "native detail", kwargs["cwd"])

    monkeypatch.setattr(asyncio.get_running_loop(), "subprocess_exec", failed_launch)
    with pytest.raises(FilesystemNameError, match="Invalid path in cwd") as captured:
        await invoke(tool, command="echo x", cwd="sub")

    assert str(tmp_path) not in str(captured.value)


async def test_native_executable_length_failure_is_not_attributed_to_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, tool = build(tmp_path)

    async def failed_launch(_protocol, *args, **kwargs):
        raise OSError(errno.ENAMETOOLONG, "native detail", args[0])

    monkeypatch.setattr(asyncio.get_running_loop(), "subprocess_exec", failed_launch)
    with pytest.raises(ExecError):
        await invoke(tool, command="some-program", cwd=".")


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


@pytest.mark.parametrize("tool_type", [ExecTool, ShellTool])
async def test_execution_output_is_truncated(tmp_path: Path, tool_type) -> None:
    tool = tool_type(Workspace(tmp_path))

    result = await invoke(
        tool,
        command=(
            'python3 -c \'import sys; print("x" * 40000); print("y" * 40000, file=sys.stderr)\''
        ),
    )

    assert result.content.count("[truncated]") == 2
    assert len(result.content.encode("utf-8")) <= 32 * 1024


async def test_exec_times_out_and_stops_process_group(tmp_path: Path, monkeypatch) -> None:
    _, tool = build(tmp_path)
    monkeypatch.setattr("aodev_server.workspace.EXEC_DEADLINE_SECONDS", 0.1)

    result = await asyncio.wait_for(invoke(tool, command="sleep 60"), timeout=5)

    assert "timeout=0.1s" in result.content
    assert "process group stopped" in result.content


@pytest.mark.parametrize(
    ("tool_type", "command"),
    [(ExecTool, "sh -c 'sleep 60 &'"), (ShellTool, "sleep 60 &")],
)
async def test_execution_stops_descendant_after_parent_exits(
    tmp_path: Path, monkeypatch, tool_type, command: str
) -> None:
    tool = tool_type(Workspace(tmp_path))
    monkeypatch.setattr("aodev_server.workspace.EXEC_DEADLINE_SECONDS", 0.1)
    killpg = os.killpg
    stopped = []

    def stop_group(pid: int, sig: int) -> None:
        killpg(pid, sig)
        stopped.append(sig)

    monkeypatch.setattr(os, "killpg", stop_group)
    result = await asyncio.wait_for(invoke(tool, command=command), timeout=5)

    # The shell exits immediately but its sleep child holds the pipe, so the
    # deadline applies and the whole process group is stopped.
    assert "timeout=0.1s" in result.content
    assert stopped == [signal.SIGKILL]


@pytest.mark.parametrize(
    ("tool_type", "command"),
    [
        (ExecTool, "sh -c 'sleep 60 & echo ready; wait'"),
        (ShellTool, "sleep 60 & echo ready; wait"),
    ],
)
async def test_execution_cancellation_stops_process_group(
    tmp_path: Path, monkeypatch, tool_type, command: str
) -> None:
    tool = tool_type(Workspace(tmp_path))
    killpg = os.killpg
    stopped = []

    def stop_group(pid: int, sig: int) -> None:
        killpg(pid, sig)
        stopped.append(pid)

    monkeypatch.setattr(os, "killpg", stop_group)
    child_started = asyncio.Event()
    capture = workspace_module._ExecOutput.pipe_data_received

    def capture_output(output, fd: int, data: bytes) -> None:
        capture(output, fd, data)
        if output.streams[1].endswith(b"ready\n"):
            child_started.set()

    monkeypatch.setattr(workspace_module._ExecOutput, "pipe_data_received", capture_output)
    async with asyncio.TaskGroup() as tasks:
        turn = tasks.create_task(invoke(tool, command=command))
        try:
            await asyncio.wait_for(child_started.wait(), timeout=5)
        finally:
            turn.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(turn, timeout=5)

    assert len(stopped) == 1
    with pytest.raises(ProcessLookupError):
        os.kill(stopped[0], 0)


async def test_exec_omits_service_credentials(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_TOKEN", "super-secret-value")
    _, tool = build(tmp_path)

    result = await invoke(tool, command="sh -c 'echo $AODEV_TOKEN'")

    assert "super-secret-value" not in result.content


@pytest.mark.parametrize(
    ("command", "executable"),
    [("for f in x; do echo x; done", "for"), ("whatever --flag", "whatever")],
)
async def test_exec_rejects_launch_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, executable: str
) -> None:
    _, tool = build(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(ExecError) as error:
        await invoke(tool, command=command)

    expected = f"Could not launch executable {executable!r} (file not found)."
    assert error.value.explanation == expected


async def test_exec_reports_missing_interpreter(tmp_path: Path) -> None:
    _, tool = build(tmp_path)
    script = tmp_path / "script"
    script.write_text("#!/nonexistent-aodev-test-interpreter\n")
    script.chmod(0o700)

    with pytest.raises(ExecError) as error:
        await invoke(tool, command="./script")

    assert error.value.explanation == "Could not launch executable 'script' (file not found)."


@pytest.mark.parametrize(
    ("name", "target"),
    [
        ("missing-program", "executable 'missing-program'"),
        ("sk-testcredential12345", "the executable"),
        ("unsafe\nname", "the executable"),
        ("x" * 81, "the executable"),
    ],
)
async def test_exec_launch_failure_reply_uses_safe_display_name(
    tmp_path: Path, name: str, target: str
) -> None:
    _, tool = build(tmp_path)
    executable = shlex.quote(str(tmp_path / "private-dir" / name))
    call = ToolCall(
        id="call-1",
        name="exec",
        arguments={"command": f"{executable} --token private-value"},
    )

    with pytest.raises(ExecError) as error:
        await tool.invoke(call)

    reply = tool_failure_result(call, error.value, client_executor_author())

    assert reply.content == f"[tool error] Could not launch {target} (file not found)."


async def test_exec_reports_directory_removed_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, tool = build(tmp_path)
    directory = tmp_path / "subdir"
    directory.mkdir()
    resolve_directory = workspace_module._execution_directory

    def remove_validated_directory(workspace: Workspace, cwd: str | None) -> str:
        resolved = resolve_directory(workspace, cwd)
        directory.rmdir()
        return resolved

    monkeypatch.setattr(workspace_module, "_execution_directory", remove_validated_directory)
    with pytest.raises(ExecError) as error:
        await invoke(tool, command="/bin/echo x", cwd="subdir")

    assert error.value.explanation == "The working directory was not found."


@pytest.mark.parametrize("filename", [None, "unrelated-path"])
async def test_exec_reports_ambiguous_launch_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str | None
) -> None:
    _, tool = build(tmp_path)

    async def failed_launch(*args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, "No such file or directory", filename)

    monkeypatch.setattr(asyncio.get_running_loop(), "subprocess_exec", failed_launch)
    with pytest.raises(ExecError) as error:
        await invoke(tool, command="whatever")

    assert error.value.explanation == "Process launch failed (file not found)."


async def test_exec_can_launch_an_executable_named_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, tool = build(tmp_path)
    program = tmp_path / "for"
    program.write_text("#!/bin/sh\nprintf '%s' ok\n")
    program.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))

    result = await invoke(tool, command="for")

    assert "ok" in result.content


async def test_exec_respects_turn_local_cwd_independence(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("root content\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.txt").write_text("sub content\n", encoding="utf-8")
    workspace, tool = build(tmp_path)
    await invoke(CdTool(workspace), path="sub")
    await invoke(tool, command="cat notes.txt", cwd=".")
    result = await invoke(tool, command="cat notes.txt")

    assert "sub content" in result.content


async def test_shell_interprets_syntax_without_changing_turn_directory(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    workspace = Workspace(tmp_path)
    tool = ShellTool(workspace)

    result = await invoke(
        tool,
        call_id="shell-call",
        command='cd sub && name=hello && printf "%s" "$name" | tr a-z A-Z > output && cat output',
    )

    assert result.tool_call_id == "shell-call"
    assert "stdout:\nHELLO" in result.content
    assert (tmp_path / "sub" / "output").read_text() == "HELLO"
    result = await invoke(tool, command="pwd -P")
    assert f"stdout:\n{workspace.root}\n" in result.content


async def test_shell_uses_explicit_and_turn_local_cwd(tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "notes").write_text("subdir contents")
    workspace = Workspace(tmp_path)
    tool = ShellTool(workspace)

    for cwd in ("sub", str(sub)):
        result = await invoke(tool, command="cat notes", cwd=cwd)
        assert "subdir contents" in result.content

    await invoke(CdTool(workspace), path="sub")
    for kwargs in ({}, {"cwd": ""}):
        result = await invoke(tool, command="cat notes", **kwargs)
        assert "subdir contents" in result.content


@pytest.mark.parametrize("cwd", ["..", "missing", "file", "link"])
async def test_shell_rejects_invalid_startup_directory(tmp_path: Path, cwd: str) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "sub")
    (tmp_path / "file").touch()
    tool = ShellTool(Workspace(tmp_path))

    with pytest.raises(WorkspaceError):
        await invoke(tool, command="echo should-not-run", cwd=cwd)
    with pytest.raises(ToolArgumentError, match="inside the workspace root"):
        await invoke(tool, command="echo should-not-run", cwd=str(tmp_path.parent))


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"command": 123},
        {"command": "  "},
        {"command": "echo ok", "cwd": None},
        {"command": "echo ok", "env": "no"},
    ],
)
async def test_shell_rejects_invalid_arguments(tmp_path: Path, arguments: dict) -> None:
    with pytest.raises(ToolArgumentError):
        await invoke(ShellTool(Workspace(tmp_path)), **arguments)


async def test_shell_nonzero_outcome_is_a_tool_result(tmp_path: Path) -> None:
    tool = ShellTool(Workspace(tmp_path))

    result = await invoke(tool, command="echo out; echo error >&2; exit 7")
    assert "exit_code=7\nstdout:\nout\n" in result.content
    assert "stderr:\nerror\n" in result.content

    result = await invoke(tool, command="echo 'unclosed")
    assert "exit_code=2" in result.content
