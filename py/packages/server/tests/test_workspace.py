"""Tests for workspace path resolution and the turn-local ``cd`` tool."""

from __future__ import annotations

import errno
import os
from pathlib import Path

import aodev_server.workspace as workspace_module
import pytest
from aodev_core.domain import ToolCall, ToolResult
from aodev_server.filesystem_names import FilesystemNameError
from aodev_server.tools import ToolArgumentError
from aodev_server.workspace import (
    MAX_ENTRIES,
    MAX_OUTPUT_BYTES,
    MAX_READ_BYTES,
    CatTool,
    CdTool,
    CreateTool,
    EditTool,
    GrepTool,
    LsTool,
    PwdTool,
    ReadTool,
    Workspace,
    WorkspaceError,
    WriteTool,
)


def build(root: Path) -> tuple[Workspace, CdTool, LsTool, ReadTool, GrepTool]:
    workspace = Workspace(root)
    return workspace, CdTool(workspace), LsTool(workspace), ReadTool(workspace), GrepTool(workspace)


def build_cat(root: Path) -> tuple[Workspace, CdTool, CatTool]:
    workspace = Workspace(root)
    return workspace, CdTool(workspace), CatTool(workspace)


async def invoke(tool, call_id: str = "call-1", **arguments) -> ToolResult:
    return await tool.invoke(ToolCall(id=call_id, name=tool.spec.name, arguments=arguments))


async def test_workspace_starts_at_the_root(tmp_path: Path) -> None:
    workspace, _, _, _, _ = build(tmp_path)

    assert workspace.cwd == "."


@pytest.mark.parametrize("tool_type", [CdTool, LsTool, GrepTool, ReadTool, CatTool])
async def test_inspection_tools_reject_overlong_intermediate_names(
    tmp_path: Path, tool_type
) -> None:
    limit = os.pathconf(tmp_path, "PC_NAME_MAX")
    if limit < 0:
        pytest.skip("the test filesystem does not publish a name limit")
    workspace = Workspace(tmp_path)
    args = {"pattern": "needle"} if tool_type is GrepTool else {}
    with pytest.raises(FilesystemNameError, match="Invalid directory name in path") as captured:
        await invoke(tool_type(workspace), path="x" * (limit + 1) + "/child", **args)

    assert captured.value.limit == limit
    assert workspace.cwd == "."


async def test_cat_keeps_native_name_error_when_limit_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_open = os.open

    def open_file(path, *args, **kwargs):
        if path == "private-source":
            raise OSError(errno.ENAMETOOLONG, "native message", path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "fpathconf", lambda _fd, _setting: -1)
    monkeypatch.setattr(os, "open", open_file)
    _, _, cat = build_cat(tmp_path)
    with pytest.raises(FilesystemNameError, match="Invalid filename in path") as captured:
        await invoke(cat, path="private-source")

    assert "private-source" not in str(captured.value)


async def test_cat_can_read_a_deep_path_using_directory_descriptors(tmp_path: Path) -> None:
    path_limit = os.pathconf(tmp_path, "PC_PATH_MAX")
    name_limit = os.pathconf(tmp_path, "PC_NAME_MAX")
    if path_limit < 0 or name_limit < 1:
        pytest.skip("the test filesystem does not publish finite path and name limits")
    component = "d" * min(name_limit, 100)
    parts = [component] * (path_limit // (len(component) + 1) + 1)
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts:
            os.mkdir(part, dir_fd=fd)
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        leaf = os.open("leaf", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            os.write(leaf, b"deep")
        finally:
            os.close(leaf)
    finally:
        os.close(fd)

    _, _, cat = build_cat(tmp_path)
    assert (await invoke(cat, path="/".join([*parts, "leaf"]))).content == "deep"


async def test_pwd_reports_absolute_directory_and_call_id(tmp_path: Path) -> None:
    (tmp_path / "project").mkdir()
    workspace = Workspace(tmp_path, tmp_path / "project")
    pwd = PwdTool(workspace)

    result = await invoke(pwd, call_id="pwd-1")

    assert result.content == str(tmp_path / "project")
    assert result.tool_call_id == "pwd-1"


async def test_pwd_rejects_arguments_and_preserves_directory(tmp_path: Path) -> None:
    workspace, cd, _, _, _ = build(tmp_path)
    pwd = PwdTool(workspace)
    (tmp_path / "src").mkdir()
    await invoke(cd, path="src")

    with pytest.raises(ToolArgumentError, match="unexpected argument"):
        await invoke(pwd, extra=True)
    assert workspace.cwd == "src"


async def test_workspace_initial_directory_falls_back_when_ineligible(tmp_path: Path) -> None:
    elsewhere = tmp_path.parent / f"{tmp_path.name}-elsewhere"
    elsewhere.mkdir()
    workspace = Workspace(tmp_path, elsewhere)

    assert workspace.cwd == "."


async def test_cd_returns_the_workspace_relative_path(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    workspace, cd, _, _, _ = build(tmp_path)

    result = await invoke(cd, path="src")

    assert result.content == "src"
    assert result.tool_call_id == "call-1"
    assert workspace.cwd == "src"


async def test_cd_root_is_reported_as_dot(tmp_path: Path) -> None:
    workspace, cd, _, _, _ = build(tmp_path)

    result = await invoke(cd, path=".")

    assert result.content == "."
    assert workspace.cwd == "."


async def test_cd_resolves_relative_to_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "nested").mkdir()
    workspace, cd, _, _, _ = build(tmp_path)
    await invoke(cd, path="src")

    result = await invoke(cd, path="nested")

    assert result.content == "src/nested"
    assert workspace.cwd == "src/nested"


async def test_failed_cd_keeps_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    workspace, cd, _, _, _ = build(tmp_path)
    await invoke(cd, path="src")

    with pytest.raises(WorkspaceError, match="no such file or directory"):
        await invoke(cd, path="missing")

    assert workspace.cwd == "src"


async def test_cd_rejects_a_file_target(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hi", encoding="utf-8")
    workspace, cd, _, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not a directory"):
        await invoke(cd, path="notes.txt")

    assert workspace.cwd == "."


async def test_cd_rejects_absolute_paths(tmp_path: Path) -> None:
    workspace, cd, _, _, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="absolute paths are not allowed"):
        await invoke(cd, path="/etc")

    assert workspace.cwd == "."


async def test_cd_rejects_parent_escapes(tmp_path: Path) -> None:
    workspace, cd, _, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(cd, path="..")

    assert workspace.cwd == "."


async def test_cd_rejects_escaping_after_navigation(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    workspace, cd, _, _, _ = build(tmp_path)
    await invoke(cd, path="src")

    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(cd, path="../..")

    assert workspace.cwd == "src"


async def test_cd_rejects_symlink_components(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    workspace, cd, _, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(cd, path="link")

    assert workspace.cwd == "."


async def test_cd_rejects_a_symlink_followed_by_parent(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    workspace, cd, _, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(cd, path="link/..")

    assert workspace.cwd == "."


async def test_cd_allows_parent_over_real_directories(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "nested").mkdir()
    workspace, cd, _, _, _ = build(tmp_path)
    await invoke(cd, path="src/nested")

    result = await invoke(cd, path="../../src")

    assert result.content == "src"
    assert workspace.cwd == "src"


async def test_absolute_paths_resolve_from_the_root_without_doubling_cwd(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "notes.txt").write_text("project notes\n", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / "notes.txt").write_text("other notes\n", encoding="utf-8")
    workspace, cd, ls, read, grep = build(tmp_path)
    await invoke(cd, path="project")

    assert (await invoke(read, path=str(project / "notes.txt"))).content == "project notes\n"
    assert "notes.txt" in (await invoke(ls, path=str(project))).content
    assert (await invoke(grep, pattern="other", path=str(other))).content == (
        "other/notes.txt:1:other notes"
    )

    cat_workspace, cat_cd, cat = build_cat(tmp_path)
    await invoke(cat_cd, path="project")
    assert (await invoke(cat, path=str(project / "notes.txt"))).content == "project notes\n"
    assert cat_workspace.cwd == "project"

    assert (await invoke(cd, path=str(other))).content == "other"
    assert workspace.cwd == "other"
    assert (await invoke(cd, path=str(project / ".." / "other"))).content == "other"

    assert (await invoke(ls, path=str(tmp_path))).content == "dir other\ndir project"
    assert (await invoke(cd, path=str(tmp_path))).content == "."
    assert workspace.cwd == "."


@pytest.mark.parametrize("tool_name", ["cd", "ls", "read", "cat", "grep"])
async def test_inspection_tools_reject_absolute_paths_outside_the_root(
    tmp_path: Path, tool_name: str
) -> None:
    workspace = Workspace(tmp_path)
    tools = {
        "cd": CdTool(workspace),
        "ls": LsTool(workspace),
        "read": ReadTool(workspace),
        "cat": CatTool(workspace),
        "grep": GrepTool(workspace),
    }
    arguments = {"pattern": "needle"} if tool_name == "grep" else {}

    with pytest.raises(ToolArgumentError, match="outside the workspace root"):
        await invoke(tools[tool_name], path=str(tmp_path / ".." / "outside"), **arguments)


async def test_absolute_symlink_targets_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    _, _, ls, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(ls, path=str(tmp_path / "link"))


async def test_absolute_path_errors_do_not_echo_the_server_path(tmp_path: Path) -> None:
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(WorkspaceError) as error:
        await invoke(read, path=str(tmp_path / "missing.txt"))

    assert str(tmp_path) not in str(error.value)
    assert str(error.value).startswith("missing.txt:")


async def test_path_arguments_describe_absolute_workspace_paths(tmp_path: Path) -> None:
    workspace = Workspace(tmp_path)
    for tool_type in (CdTool, LsTool, ReadTool, CatTool, GrepTool, EditTool, CreateTool, WriteTool):
        description = tool_type(workspace).spec.parameters["properties"]["path"]["description"]
        assert "absolute path" in description
        assert "workspace root" in description


async def test_workspaces_keep_independent_state(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    first, first_cd, _, _, _ = build(tmp_path)
    second, second_cd, _, _, _ = build(tmp_path)

    await invoke(first_cd, path="src")

    assert first.cwd == "src"
    assert second.cwd == "."


async def test_cd_requires_a_path_argument(tmp_path: Path) -> None:
    _, cd, _, _, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="requires a 'path' argument"):
        await invoke(cd)


async def test_cd_rejects_invalid_path_values(tmp_path: Path) -> None:
    _, cd, _, _, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="must be a string"):
        await invoke(cd, path=5)
    with pytest.raises(ToolArgumentError, match="must not be empty"):
        await invoke(cd, path="")


async def test_cd_rejects_unknown_arguments(tmp_path: Path) -> None:
    _, cd, _, _, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="unexpected argument 'force'"):
        await invoke(cd, path=".", force=True)


# -- ls --------------------------------------------------------------------


async def test_ls_lists_sorted_entries_with_types(tmp_path: Path) -> None:
    (tmp_path / ".hidden").write_text("", encoding="utf-8")
    (tmp_path / "a.txt").write_text("", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    os.symlink(tmp_path / "a.txt", tmp_path / "zlink")
    _, _, ls, _, _ = build(tmp_path)

    result = await invoke(ls)

    assert result.content == "file .hidden\nfile a.txt\ndir sub\nlink zlink"
    assert result.tool_call_id == "call-1"


async def test_ls_defaults_to_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "f.txt").write_text("", encoding="utf-8")
    workspace, cd, ls, _, _ = build(tmp_path)
    await invoke(cd, path="src")

    result = await invoke(ls)

    assert result.content == "file f.txt"
    assert workspace.cwd == "src"


async def test_ls_resolves_paths_from_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "f.txt").write_text("", encoding="utf-8")
    _, cd, ls, _, _ = build(tmp_path)
    await invoke(cd, path="src")

    result = await invoke(ls, path="..")

    assert "dir src" in result.content


async def test_ls_missing_directory_is_an_error(tmp_path: Path) -> None:
    _, _, ls, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="no such file or directory"):
        await invoke(ls, path="missing")


async def test_ls_file_target_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hi", encoding="utf-8")
    _, _, ls, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not a directory"):
        await invoke(ls, path="notes.txt")


async def test_ls_symlink_target_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    _, _, ls, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(ls, path="link")


async def test_ls_rejects_unknown_arguments(tmp_path: Path) -> None:
    _, _, ls, _, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="unexpected argument 'long'"):
        await invoke(ls, path=".", long=True)


async def test_ls_entry_limit_is_an_error(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(workspace_module, "MAX_ENTRIES", 2)
    for name in ("a", "b", "c"):
        (tmp_path / name).write_text("", encoding="utf-8")
    _, _, ls, _, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="entry limit of 2 exceeded"):
        await invoke(ls)


# -- read ------------------------------------------------------------------


async def test_read_returns_the_requested_line_with_its_ending(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    _, _, _, read, _ = build(tmp_path)

    result = await invoke(read, path="notes.txt", start_line=2, line_count=1)

    assert result.content == "two\n"
    assert result.tool_call_id == "call-1"


async def test_read_preserves_a_missing_final_newline(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("one\ntwo", encoding="utf-8")
    _, _, _, read, _ = build(tmp_path)

    result = await invoke(read, path="notes.txt", start_line=2)

    assert result.content == "two"


async def test_read_defaults_to_the_first_lines(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("one\ntwo\n", encoding="utf-8")
    _, _, _, read, _ = build(tmp_path)

    result = await invoke(read, path="notes.txt")

    assert result.content == "one\ntwo\n"


async def test_read_start_line_past_eof_is_empty(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("one\n", encoding="utf-8")
    _, _, _, read, _ = build(tmp_path)

    result = await invoke(read, path="notes.txt", start_line=99)

    assert result.content == ""


async def test_read_resolves_from_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
    _, cd, _, read, _ = build(tmp_path)
    await invoke(cd, path="src")

    result = await invoke(read, path="main.py")

    assert result.content == "x = 1\n"


async def test_read_reports_malformed_utf8(tmp_path: Path) -> None:
    (tmp_path / "bad.txt").write_bytes(b"ok\n\xff\xfe\n")
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not valid UTF-8"):
        await invoke(read, path="bad.txt")


async def test_read_rejects_a_directory(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not a regular file"):
        await invoke(read, path="sub")


async def test_read_rejects_a_special_file(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not a regular file"):
        await invoke(read, path="pipe")


async def test_read_rejects_a_symlink(tmp_path: Path) -> None:
    (tmp_path / "real.txt").write_text("hi", encoding="utf-8")
    os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(read, path="link.txt")


async def test_read_missing_file_is_an_error(tmp_path: Path) -> None:
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(WorkspaceError, match="no such file or directory"):
        await invoke(read, path="missing.txt")


async def test_read_rejects_absolute_paths_and_escapes(tmp_path: Path) -> None:
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="absolute paths are not allowed"):
        await invoke(read, path="/etc/passwd")
    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(read, path="../outside.txt")


async def test_read_rejects_invalid_arguments(tmp_path: Path) -> None:
    _, _, _, read, _ = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="requires a 'path' argument"):
        await invoke(read)
    with pytest.raises(ToolArgumentError, match="start_line must be a positive integer"):
        await invoke(read, path="notes.txt", start_line=0)
    with pytest.raises(ToolArgumentError, match="start_line must be a positive integer"):
        await invoke(read, path="notes.txt", start_line=True)
    with pytest.raises(ToolArgumentError, match="line_count must be a positive integer"):
        await invoke(read, path="notes.txt", line_count="all")
    with pytest.raises(ToolArgumentError, match="unexpected argument 'encoding'"):
        await invoke(read, path="notes.txt", encoding="utf-8")


async def test_read_truncates_within_the_output_limit(tmp_path: Path) -> None:
    (tmp_path / "big.txt").write_text("x" * (MAX_OUTPUT_BYTES + 5000), encoding="utf-8")
    _, _, _, read, _ = build(tmp_path)

    result = await invoke(read, path="big.txt")

    encoded = result.content.encode("utf-8")
    assert len(encoded) <= MAX_OUTPUT_BYTES
    assert "[truncated]" in result.content
    assert result.content.startswith("xxx")


# -- cat -------------------------------------------------------------------


async def test_cat_returns_the_whole_file_past_the_default_read_line_count(tmp_path: Path) -> None:
    text = "".join(f"line {number}\n" for number in range(1, 251))
    (tmp_path / "notes.txt").write_text(text, encoding="utf-8")
    _, _, cat = build_cat(tmp_path)

    result = await invoke(cat, path="notes.txt")

    assert result.content == text
    assert result.tool_call_id == "call-1"


async def test_cat_preserves_line_endings_and_a_missing_final_newline(tmp_path: Path) -> None:
    (tmp_path / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
    (tmp_path / "no-final.txt").write_text("one\ntwo", encoding="utf-8")
    _, _, cat = build_cat(tmp_path)

    crlf = await invoke(cat, path="crlf.txt")
    no_final = await invoke(cat, path="no-final.txt")

    assert crlf.content == "one\r\ntwo\r\n"
    assert no_final.content == "one\ntwo"


async def test_cat_reads_an_empty_file_as_empty_text(tmp_path: Path) -> None:
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    _, _, cat = build_cat(tmp_path)

    result = await invoke(cat, path="empty.txt")

    assert result.content == ""


async def test_cat_resolves_from_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "notes.txt").write_text("hello\n", encoding="utf-8")
    _, cd, cat = build_cat(tmp_path)
    await invoke(cd, path="src")

    result = await invoke(cat, path="notes.txt")

    assert result.content == "hello\n"


async def test_cat_reports_malformed_utf8(tmp_path: Path) -> None:
    (tmp_path / "bad.txt").write_bytes(b"ok\n\xff\xfe\n")
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(WorkspaceError, match="not valid UTF-8"):
        await invoke(cat, path="bad.txt")


async def test_cat_rejects_a_directory(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(WorkspaceError, match="not a regular file"):
        await invoke(cat, path="sub")


async def test_cat_rejects_a_special_file(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(WorkspaceError, match="not a regular file"):
        await invoke(cat, path="pipe")


async def test_cat_rejects_a_symlink(tmp_path: Path) -> None:
    (tmp_path / "real.txt").write_text("hi", encoding="utf-8")
    os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(cat, path="link.txt")


async def test_cat_missing_file_is_an_error(tmp_path: Path) -> None:
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(WorkspaceError, match="no such file or directory"):
        await invoke(cat, path="missing.txt")


async def test_cat_rejects_absolute_paths_and_escapes(tmp_path: Path) -> None:
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(ToolArgumentError, match="absolute paths are not allowed"):
        await invoke(cat, path="/etc/passwd")
    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(cat, path="../outside.txt")


async def test_cat_rejects_invalid_arguments(tmp_path: Path) -> None:
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(ToolArgumentError, match="requires a 'path' argument"):
        await invoke(cat)
    with pytest.raises(ToolArgumentError, match="must be a string"):
        await invoke(cat, path=5)
    with pytest.raises(ToolArgumentError, match="must not be empty"):
        await invoke(cat, path="")
    with pytest.raises(ToolArgumentError, match="unexpected argument 'start_line'"):
        await invoke(cat, path="notes.txt", start_line=1)


async def test_cat_truncates_within_the_output_limit(tmp_path: Path) -> None:
    (tmp_path / "big.txt").write_text("x" * (MAX_OUTPUT_BYTES + 5000), encoding="utf-8")
    _, _, cat = build_cat(tmp_path)

    result = await invoke(cat, path="big.txt")

    encoded = result.content.encode("utf-8")
    assert len(encoded) <= MAX_OUTPUT_BYTES
    assert "[truncated]" in result.content
    assert result.content.startswith("xxx")


async def test_cat_read_limit_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "huge.txt").write_bytes(b"x" * (MAX_READ_BYTES + 1))
    _, _, cat = build_cat(tmp_path)

    with pytest.raises(WorkspaceError, match="read limit"):
        await invoke(cat, path="huge.txt")


def test_limits_match_the_specification() -> None:
    assert MAX_READ_BYTES == 8 * 1024 * 1024
    assert MAX_ENTRIES == 10_000
    assert MAX_OUTPUT_BYTES == 32 * 1024


# -- grep ------------------------------------------------------------------


async def test_grep_matches_literal_punctuation(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a.b\naxb\n", encoding="utf-8")
    _, _, _, _, grep = build(tmp_path)

    result = await invoke(grep, pattern="a.b")

    assert result.content == "a.txt:1:a.b"
    assert result.tool_call_id == "call-1"


async def test_grep_is_case_sensitive(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("Target\ntarget\n", encoding="utf-8")
    _, _, _, _, grep = build(tmp_path)

    result = await invoke(grep, pattern="target")

    assert result.content == "a.txt:2:target"


async def test_grep_orders_matches_by_path_and_line(tmp_path: Path) -> None:
    (tmp_path / "d").mkdir()
    (tmp_path / "a.txt").write_text("hit\nsecond hit\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("no\nhit\n", encoding="utf-8")
    (tmp_path / "d" / "c.txt").write_text("hit\n", encoding="utf-8")
    _, _, _, _, grep = build(tmp_path)

    result = await invoke(grep, pattern="hit")

    assert result.content == "a.txt:1:hit\na.txt:2:second hit\nb.txt:2:hit\nd/c.txt:1:hit"


async def test_grep_reports_no_matches_as_success(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("nothing here\n", encoding="utf-8")
    _, _, _, _, grep = build(tmp_path)

    result = await invoke(grep, pattern="zzz")

    assert result.content == ""


async def test_grep_skips_symlinks_and_special_files(tmp_path: Path) -> None:
    (tmp_path / "real.txt").write_text("hit\n", encoding="utf-8")
    os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
    os.mkfifo(tmp_path / "pipe")
    _, _, _, _, grep = build(tmp_path)

    result = await invoke(grep, pattern="hit")

    assert result.content == "real.txt:1:hit"


async def test_grep_skips_non_utf8_files_recursively(tmp_path: Path) -> None:
    (tmp_path / "good.txt").write_text("hit\n", encoding="utf-8")
    (tmp_path / "bad.bin").write_bytes(b"\xffhit\n")
    _, _, _, _, grep = build(tmp_path)

    result = await invoke(grep, pattern="hit")

    assert result.content == "good.txt:1:hit"


async def test_grep_direct_non_utf8_file_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "bad.bin").write_bytes(b"\xff\xfe\n")
    _, _, _, _, grep = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not valid UTF-8"):
        await invoke(grep, pattern="x", path="bad.bin")


async def test_grep_rejects_symlink_targets(tmp_path: Path) -> None:
    (tmp_path / "real.txt").write_text("hit\n", encoding="utf-8")
    os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
    _, _, _, _, grep = build(tmp_path)

    with pytest.raises(WorkspaceError, match="symbolic link"):
        await invoke(grep, pattern="hit", path="link.txt")


async def test_grep_rejects_special_file_targets(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    _, _, _, _, grep = build(tmp_path)

    with pytest.raises(WorkspaceError, match="not a regular file or directory"):
        await invoke(grep, pattern="x", path="pipe")


async def test_grep_entry_limit_is_an_error(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(workspace_module, "MAX_ENTRIES", 2)
    for name in ("a", "b", "c"):
        (tmp_path / name).write_text("hit\n", encoding="utf-8")
    _, _, _, _, grep = build(tmp_path)

    with pytest.raises(WorkspaceError, match="entry limit of 2 exceeded"):
        await invoke(grep, pattern="hit")


async def test_grep_read_limit_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "huge.txt").write_bytes(b"hit\n" + b"y" * MAX_READ_BYTES)
    _, _, _, _, grep = build(tmp_path)

    with pytest.raises(WorkspaceError, match="read limit"):
        await invoke(grep, pattern="hit")


async def test_grep_resolves_from_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("import os\n", encoding="utf-8")
    _, cd, _, _, grep = build(tmp_path)
    await invoke(cd, path="src")

    result = await invoke(grep, pattern="import")

    assert result.content == "src/main.py:1:import os"


async def test_grep_rejects_invalid_arguments(tmp_path: Path) -> None:
    _, _, _, _, grep = build(tmp_path)

    with pytest.raises(ToolArgumentError, match="requires a 'pattern' argument"):
        await invoke(grep)
    with pytest.raises(ToolArgumentError, match="must not be empty"):
        await invoke(grep, pattern="")
    with pytest.raises(ToolArgumentError, match="must be a string"):
        await invoke(grep, pattern=5)
    with pytest.raises(ToolArgumentError, match="must not contain line breaks"):
        await invoke(grep, pattern="a\nb")
    with pytest.raises(ToolArgumentError, match="unexpected argument 'ignore_case'"):
        await invoke(grep, pattern="x", ignore_case=True)
    with pytest.raises(ToolArgumentError, match="absolute paths are not allowed"):
        await invoke(grep, pattern="x", path="/etc")
    with pytest.raises(WorkspaceError, match="escapes the workspace root"):
        await invoke(grep, pattern="x", path="..")
