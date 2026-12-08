"""Tests for the ``edit`` workspace tool: replacement, resolution and commits."""

from __future__ import annotations

import asyncio
import errno
import os
import stat
from pathlib import Path

import aodev_server.workspace as workspace_module
import pytest
from aodev_core.domain import ToolCall, ToolResult
from aodev_server.tools import ToolArgumentError
from aodev_server.workspace import (
    MAX_EDIT_BYTES,
    CreateTool,
    EditTool,
    Workspace,
    WorkspaceError,
    WriteTool,
)


def build(root: Path) -> tuple[Workspace, EditTool]:
    workspace = Workspace(root)
    return workspace, EditTool(workspace)


async def invoke(tool, call_id: str = "call-1", **arguments) -> ToolResult:
    return await tool.invoke(ToolCall(id=call_id, name=tool.spec.name, arguments=arguments))


# -- argument schema ------------------------------------------------------


async def test_edit_requires_path_old_text_and_new_text(tmp_path: Path) -> None:
    _, edit = build(tmp_path)

    for arguments in (
        {},
        {"path": "a.txt"},
        {"path": "a.txt", "old_text": "x"},
        {"old_text": "x", "new_text": "y"},
    ):
        with pytest.raises(ToolArgumentError):
            await invoke(edit, **arguments)


async def test_edit_rejects_unknown_arguments(tmp_path: Path) -> None:
    _, edit = build(tmp_path)

    with pytest.raises(ToolArgumentError) as error:
        await invoke(edit, path="a.txt", old_text="x", new_text="y", private_key=1)

    assert error.value.explanation == "Allowed arguments are path, old_text, new_text."


async def test_edit_rejects_invalid_argument_values(tmp_path: Path) -> None:
    _, edit = build(tmp_path)

    for arguments in (
        {"path": "", "old_text": "x", "new_text": "y"},
        {"path": 1, "old_text": "x", "new_text": "y"},
        {"path": "a.txt", "old_text": "", "new_text": "y"},
        {"path": "a.txt", "old_text": 1, "new_text": "y"},
        {"path": "a.txt", "old_text": "x", "new_text": 1},
    ):
        with pytest.raises(ToolArgumentError):
            await invoke(edit, **arguments)


def test_edit_schema_advertises_three_required_strings(tmp_path: Path) -> None:
    _, edit = build(tmp_path)

    assert edit.spec.name == "edit"
    assert edit.spec.parameters["required"] == ["path", "old_text", "new_text"]
    assert edit.spec.parameters["additionalProperties"] is False
    assert set(edit.spec.parameters["properties"]) == {"path", "old_text", "new_text"}


# -- replacement ----------------------------------------------------------


async def test_edit_replaces_an_exact_fragment(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha beta gamma\n", encoding="utf-8")
    _, edit = build(tmp_path)

    result = await invoke(edit, path="notes.txt", old_text="beta", new_text="delta")

    assert result.content == "edited notes.txt"
    assert result.tool_call_id == "call-1"
    assert target.read_text(encoding="utf-8") == "alpha delta gamma\n"


async def test_edit_preserves_the_bytes_around_a_multiline_match(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_bytes(b"one\r\ntwo\r\nthree\r\n")
    _, edit = build(tmp_path)

    await invoke(edit, path="notes.txt", old_text="one\r\ntwo", new_text="ONE")

    assert target.read_bytes() == b"ONE\r\nthree\r\n"


async def test_edit_matches_unicode_exactly(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("café ☕ bar\n", encoding="utf-8")
    _, edit = build(tmp_path)

    await invoke(edit, path="notes.txt", old_text="café ☕", new_text="tea")

    assert target.read_text(encoding="utf-8") == "tea bar\n"


async def test_edit_removes_a_fragment_with_an_empty_replacement(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha beta gamma\n", encoding="utf-8")
    _, edit = build(tmp_path)

    await invoke(edit, path="notes.txt", old_text="beta", new_text="")

    assert target.read_text(encoding="utf-8") == "alpha  gamma\n"
    assert target.exists()


async def test_edit_reports_a_missing_match(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError, match="was not found") as error:
        await invoke(edit, path="notes.txt", old_text="beta", new_text="gamma")

    assert error.value.explanation == "text to replace was not found"

    assert target.read_text(encoding="utf-8") == "alpha\n"


async def test_edit_reports_an_ambiguous_match(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("aaa\n", encoding="utf-8")
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not unique") as error:
        await invoke(edit, path="notes.txt", old_text="aa", new_text="b")

    assert error.value.explanation == "text to replace is not unique (2 occurrences)"

    assert target.read_text(encoding="utf-8") == "aaa\n"


async def test_edit_counts_overlapping_occurrences(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("aaaa\n", encoding="utf-8")
    _, edit = build(tmp_path)

    # "aa" occurs three times in "aaaa" when overlaps count.
    with pytest.raises(WorkspaceError, match="not unique") as error:
        await invoke(edit, path="notes.txt", old_text="aa", new_text="b")

    assert error.value.explanation == "text to replace is not unique (3 occurrences)"

    assert target.read_text(encoding="utf-8") == "aaaa\n"


async def test_edit_rejects_a_file_that_is_not_utf8(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_bytes(b"\xff\xfe alpha\n")
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not valid UTF-8"):
        await invoke(edit, path="notes.txt", old_text="alpha", new_text="beta")

    assert target.read_bytes() == b"\xff\xfe alpha\n"


async def test_edit_limits_the_source_file_size(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    _, edit = build(tmp_path)
    monkeypatch.setattr(workspace_module, "MAX_EDIT_BYTES", 4)

    with pytest.raises(WorkspaceError, match="exceeds the edit limit"):
        await invoke(edit, path="notes.txt", old_text="alpha", new_text="beta")

    assert target.read_text(encoding="utf-8") == "alpha\n"


async def test_edit_limits_the_result_size(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    _, edit = build(tmp_path)
    monkeypatch.setattr(workspace_module, "MAX_EDIT_BYTES", 8)

    with pytest.raises(WorkspaceError, match="result exceeds the edit limit"):
        await invoke(edit, path="notes.txt", old_text="alpha", new_text="a much longer text")

    assert target.read_text(encoding="utf-8") == "alpha\n"


def test_edit_limits_match_the_specification() -> None:
    assert MAX_EDIT_BYTES == 8 * 1024 * 1024


# -- target resolution ----------------------------------------------------


async def test_edit_resolves_relative_to_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("alpha\n", encoding="utf-8")
    workspace, edit = build(tmp_path)
    from aodev_server.workspace import CdTool

    await CdTool(workspace).invoke(ToolCall(id="cd-1", name="cd", arguments={"path": "src"}))

    result = await invoke(edit, path="main.py", old_text="alpha", new_text="beta")

    assert result.content == "edited src/main.py"
    assert (tmp_path / "src" / "main.py").read_text(encoding="utf-8") == "beta\n"


async def test_edit_allows_parent_over_real_directories(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "notes.txt").write_text("alpha\n", encoding="utf-8")
    workspace, edit = build(tmp_path)
    from aodev_server.workspace import CdTool

    await CdTool(workspace).invoke(ToolCall(id="cd-1", name="cd", arguments={"path": "src"}))

    result = await invoke(edit, path="../notes.txt", old_text="alpha", new_text="beta")

    assert result.content == "edited notes.txt"
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "beta\n"


async def test_edit_accepts_an_absolute_path_inside_the_workspace(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    target = project / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    workspace = Workspace(tmp_path, project)
    edit = EditTool(workspace)

    result = await invoke(edit, path=str(target), old_text="alpha", new_text="beta")

    assert result.content == "edited project/notes.txt"
    assert target.read_text(encoding="utf-8") == "beta\n"


async def test_edit_rejects_an_absolute_path_outside_the_workspace(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("alpha\n", encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    _, edit = build(root)

    with pytest.raises(ToolArgumentError, match="outside the workspace root"):
        await invoke(edit, path=str(outside), old_text="alpha", new_text="beta")

    assert outside.read_text(encoding="utf-8") == "alpha\n"


async def test_create_accepts_an_absolute_path_inside_the_workspace(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    target = project / "nested" / "new.txt"
    create = CreateTool(Workspace(tmp_path, project))

    result = await invoke(create, path=str(target), text="new\n")

    assert result.content == "created project/nested/new.txt"
    assert target.read_text(encoding="utf-8") == "new\n"


async def test_write_accepts_an_absolute_path_inside_the_workspace(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    target = project / "log.txt"
    write = WriteTool(Workspace(tmp_path, project))

    result = await invoke(write, path=str(target), text="one", mode="append")

    assert result.content == "wrote project/log.txt"
    assert target.read_text(encoding="utf-8") == "one"


async def test_create_and_write_reject_absolute_paths_outside_the_workspace(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    create = CreateTool(Workspace(root))
    write = WriteTool(Workspace(root))

    with pytest.raises(ToolArgumentError, match="outside the workspace root"):
        await invoke(create, path=str(outside), text="new")
    with pytest.raises(ToolArgumentError, match="outside the workspace root"):
        await invoke(write, path=str(outside), text="new")

    assert not outside.exists()


async def test_edit_rejects_escaping_paths(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("alpha\n", encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    _, edit = build(root)

    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(edit, path="../outside.txt", old_text="alpha", new_text="beta")

    assert outside.read_text(encoding="utf-8") == "alpha\n"


async def test_edit_rejects_a_symlink_target(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError):
        await invoke(edit, path="link.txt", old_text="alpha", new_text="beta")

    assert target.read_text(encoding="utf-8") == "alpha\n"


async def test_edit_rejects_a_symlink_component(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "notes.txt").write_text("alpha\n", encoding="utf-8")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link") as error:
        await invoke(edit, path="link/notes.txt", old_text="alpha", new_text="beta")

    assert error.value.explanation == "path traverses a symbolic link"

    assert (tmp_path / "real" / "notes.txt").read_text(encoding="utf-8") == "alpha\n"


async def test_edit_rejects_a_missing_target(tmp_path: Path) -> None:
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError, match="no such file or directory") as error:
        await invoke(edit, path="missing.txt", old_text="alpha", new_text="beta")

    assert error.value.explanation == "no such file or directory"


async def test_edit_rejects_a_directory_target(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError):
        await invoke(edit, path="sub", old_text="alpha", new_text="beta")


async def test_edit_rejects_a_special_file_target(tmp_path: Path) -> None:
    special = tmp_path / "pipe"
    os.mkfifo(special)
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError):
        await invoke(edit, path="pipe", old_text="alpha", new_text="beta")


async def test_edit_reports_workspace_relative_paths(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    _, edit = build(tmp_path)

    with pytest.raises(WorkspaceError) as excinfo:
        await invoke(edit, path="sub/missing.txt", old_text="alpha", new_text="beta")

    assert "sub/missing.txt" in str(excinfo.value)
    assert str(tmp_path) not in str(excinfo.value)


# -- atomic commit --------------------------------------------------------


async def test_edit_preserves_permission_bits(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    os.chmod(target, 0o640)
    _, edit = build(tmp_path)

    await invoke(edit, path="notes.txt", old_text="alpha", new_text="beta")

    assert stat.S_IMODE(os.stat(target).st_mode) == 0o640


@pytest.mark.parametrize(
    ("error_number", "reason"),
    [(errno.ENOSPC, "The filesystem is out of space."), (errno.EACCES, "permission denied")],
)
async def test_edit_leaves_the_original_intact_after_a_pre_commit_failure(
    tmp_path: Path, monkeypatch, error_number: int, reason: str
) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    _, edit = build(tmp_path)

    def fail_rename(*args, **kwargs):
        raise OSError(error_number, os.strerror(error_number))

    monkeypatch.setattr(workspace_module.os, "rename", fail_rename)

    with pytest.raises(WorkspaceError) as error:
        await invoke(edit, path="notes.txt", old_text="alpha", new_text="beta")

    assert error.value.explanation == reason
    assert target.read_text(encoding="utf-8") == "alpha\n"
    # The staged replacement is removed rather than left behind.
    assert [name for name in os.listdir(tmp_path) if name.startswith(".aodev-edit")] == []


async def test_edit_removes_the_staged_file_when_the_target_changed(
    tmp_path: Path, monkeypatch
) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    _, edit = build(tmp_path)

    real_fsync = workspace_module.os.fsync

    def fsync_then_change(fd: int) -> None:
        real_fsync(fd)
        # Replace the target while the replacement is being staged.
        os.replace(target, tmp_path / "moved.txt")
        (tmp_path / "notes.txt").write_text("alpha\n", encoding="utf-8")

    monkeypatch.setattr(workspace_module.os, "fsync", fsync_then_change)

    with pytest.raises(WorkspaceError, match="during the edit"):
        await invoke(edit, path="notes.txt", old_text="alpha", new_text="beta")

    assert [name for name in os.listdir(tmp_path) if name.startswith(".aodev-edit")] == []


# -- shared synchronization -----------------------------------------------


async def test_two_competing_edits_cannot_both_replace_the_same_fragment(
    tmp_path: Path,
) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha beta gamma\n", encoding="utf-8")
    _, first = build(tmp_path)
    _, second = build(tmp_path)

    results = await asyncio.gather(
        invoke(first, path="notes.txt", old_text="beta", new_text=""),
        invoke(second, path="notes.txt", old_text="beta", new_text=""),
        return_exceptions=True,
    )

    succeeded = [r for r in results if isinstance(r, ToolResult)]
    failed = [r for r in results if isinstance(r, BaseException)]
    assert len(succeeded) == 1
    assert len(failed) == 1
    assert "was not found" in str(failed[0])
    assert target.read_text(encoding="utf-8") == "alpha  gamma\n"


def test_workspaces_for_the_same_root_share_one_lock(tmp_path: Path) -> None:
    first = Workspace(tmp_path)
    second = Workspace(tmp_path)

    assert workspace_module._edit_lock(first.root) is workspace_module._edit_lock(second.root)
    assert workspace_module._edit_lock(first.root) is not workspace_module._edit_lock(
        tmp_path.parent
    )


async def test_cancellation_before_commit_leaves_the_file_intact(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    workspace, edit = build(tmp_path)

    lock = workspace_module._edit_lock(workspace.root)
    lock.acquire()
    try:
        task = asyncio.create_task(
            invoke(edit, path="notes.txt", old_text="alpha", new_text="beta")
        )
        # Let the worker reach the lock before the turn is cancelled.
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        lock.release()

    # The worker resumes after the cancellation and abandons the edit.
    await asyncio.sleep(0.2)
    assert target.read_text(encoding="utf-8") == "alpha\n"
    assert [name for name in os.listdir(tmp_path) if name.startswith(".aodev-edit")] == []
