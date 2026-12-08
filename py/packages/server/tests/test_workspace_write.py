"""Tests for atomic UTF-8 workspace creation and writing."""

from __future__ import annotations

import asyncio
import os
import stat
import threading
from pathlib import Path

import aodev_server.workspace as workspace_module
import pytest
from aodev_core.domain import ToolCall
from aodev_server.filesystem_names import FilesystemNameError
from aodev_server.tools import ToolArgumentError
from aodev_server.workspace import (
    MAX_EDIT_BYTES,
    CreateTool,
    EditTool,
    Workspace,
    WorkspaceError,
    WriteTool,
)


async def invoke(tool, **arguments):
    return await tool.invoke(ToolCall(id="call-1", name=tool.spec.name, arguments=arguments))


def build(root: Path):
    workspace = Workspace(root)
    return workspace, CreateTool(workspace), WriteTool(workspace)


async def test_write_reports_overlong_name_before_missing_text(tmp_path: Path) -> None:
    _, _, write = build(tmp_path)
    limit = os.pathconf(tmp_path, "PC_NAME_MAX")
    if limit < 0:
        pytest.skip("the test filesystem does not publish a name limit")
    mixed_input = 'logging.py\ntext">\n' + "x" * (limit + 1)
    with pytest.raises(FilesystemNameError, match=f"limit of {limit} bytes"):
        await invoke(write, path=f"missing/{mixed_input}")
    assert os.listdir(tmp_path) == []

    with pytest.raises(ToolArgumentError, match="write text must be a string"):
        await invoke(write, path="missing/logging.py")
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("tool_type", [CreateTool, WriteTool, EditTool])
async def test_file_tools_check_invalid_leaf_before_content(tmp_path: Path, tool_type) -> None:
    with pytest.raises(FilesystemNameError, match="Invalid filename in path: NUL"):
        await invoke(tool_type(Workspace(tmp_path)), path="missing/child/invalid\0name")

    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("tool_type", [CreateTool, WriteTool])
async def test_file_tools_publish_names_at_filesystem_limit(tmp_path: Path, tool_type) -> None:
    limit = os.pathconf(tmp_path, "PC_NAME_MAX")
    if limit < 0:
        pytest.skip("the test filesystem does not publish a name limit")
    name = "x" * limit
    await invoke(tool_type(Workspace(tmp_path)), path=f"missing/{name}", text="content")

    assert (tmp_path / "missing" / name).read_text() == "content"


async def test_write_rechecks_name_after_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, _, write = build(tmp_path)
    original_check = workspace.check_mutation_path

    def check_then_change_limit(path: str) -> None:
        original_check(path)
        monkeypatch.setattr(os, "fpathconf", lambda _fd, _setting: 4)

    monkeypatch.setattr(workspace, "check_mutation_path", check_then_change_limit)
    with pytest.raises(FilesystemNameError, match="limit of 4 bytes"):
        await invoke(write, path="longname", text="content")
    assert os.listdir(tmp_path) == []


def test_tool_schemas_and_defaults(tmp_path: Path) -> None:
    _, create, write = build(tmp_path)
    assert create.spec.parameters["required"] == ["path"]
    assert create.spec.parameters["properties"]["text"]["default"] == ""
    assert write.spec.parameters["required"] == ["path", "text"]
    assert write.spec.parameters["properties"]["mode"]["default"] == "append"
    assert write.spec.parameters["properties"]["mode"]["enum"] == ["append", "overwrite"]
    assert "missing parent directories" in write.spec.description
    assert "create a utf-8 file" in write.spec.description.lower()
    assert create.spec.parameters["additionalProperties"] is False
    assert write.spec.parameters["additionalProperties"] is False


async def test_create_empty_unicode_and_after_cd(tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    workspace, create, _ = build(tmp_path)
    assert (await invoke(create, path="empty.txt")).content == "created empty.txt"
    assert (tmp_path / "empty.txt").read_bytes() == b""
    workspace.set_cwd(workspace.enter_directory("notes"))
    await invoke(create, path="today.txt", text="Привет\r\n世界")
    assert (tmp_path / "notes/today.txt").read_bytes() == "Привет\r\n世界".encode()


async def test_create_refuses_occupied_and_dangling(tmp_path: Path) -> None:
    _, create, _ = build(tmp_path)
    (tmp_path / "existing").write_text("keep")
    (tmp_path / "dangling").symlink_to("absent")
    for path in ("existing", "dangling"):
        with pytest.raises(WorkspaceError):
            await invoke(create, path=path, text="new")
    assert (tmp_path / "existing").read_text() == "keep"


async def test_create_makes_missing_parent_directories(tmp_path: Path) -> None:
    workspace, create, _ = build(tmp_path)
    text = "Привет\r\n世界"
    assert (await invoke(create, path="notes/2026/today.txt", text=text)).content == (
        "created notes/2026/today.txt"
    )
    assert (tmp_path / "notes/2026/today.txt").read_bytes() == text.encode()
    assert (tmp_path / "notes/2026").is_dir()
    assert workspace.read_file("notes/2026/today.txt", 1, 200) == text


async def test_create_reuses_existing_parent_directory(tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    _, create, _ = build(tmp_path)
    await invoke(create, path="notes/2026/today.txt", text="x")
    assert (tmp_path / "notes/2026/today.txt").read_text() == "x"


async def test_create_refuses_conflicting_parent_component(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("keep")
    (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    (tmp_path / "real").mkdir()
    (tmp_path / "dangling").symlink_to("absent")
    _, create, _ = build(tmp_path)
    for path in ("file/child.txt", "link/child.txt", "dangling/child.txt"):
        with pytest.raises(WorkspaceError):
            await invoke(create, path=path, text="new")
    assert (tmp_path / "file").read_text() == "keep"
    assert list((tmp_path / "real").iterdir()) == []
    assert not (tmp_path / "absent").exists()


async def test_create_parent_failure_publishes_no_target(tmp_path: Path, monkeypatch) -> None:
    _, create, _ = build(tmp_path)

    def fail_mkdir(*args, **kwargs):
        raise PermissionError(13, "permission denied")

    monkeypatch.setattr(os, "mkdir", fail_mkdir)
    with pytest.raises(WorkspaceError, match="permission denied"):
        await invoke(create, path="deep/nested/today.txt", text="text")
    assert not (tmp_path / "deep").exists()
    assert not (tmp_path / "deep/nested/today.txt").exists()


async def test_concurrent_create_in_missing_parent(tmp_path: Path) -> None:
    _, create, _ = build(tmp_path)
    results = await asyncio.gather(
        invoke(create, path="shared/one.txt", text="one"),
        invoke(create, path="shared/two.txt", text="two"),
        return_exceptions=True,
    )
    assert all(not isinstance(result, BaseException) for result in results)
    assert (tmp_path / "shared/one.txt").read_text() == "one"
    assert (tmp_path / "shared/two.txt").read_text() == "two"


async def test_two_nested_creates_same_path_only_one_succeeds(tmp_path: Path) -> None:
    _, create, _ = build(tmp_path)
    results = await asyncio.gather(
        invoke(create, path="nested/same", text="one"),
        invoke(create, path="nested/same", text="two"),
        return_exceptions=True,
    )
    assert sum(not isinstance(result, BaseException) for result in results) == 1
    assert (tmp_path / "nested/same").read_text() in {"one", "two"}


async def test_two_creates_same_path_only_one_succeeds(tmp_path: Path) -> None:
    _, create, _ = build(tmp_path)
    results = await asyncio.gather(
        invoke(create, path="same", text="one"),
        invoke(create, path="same", text="two"),
        return_exceptions=True,
    )
    assert sum(not isinstance(result, BaseException) for result in results) == 1
    assert (tmp_path / "same").read_text() in {"one", "two"}


async def test_write_appends_exact_bytes_overwrites_and_clears(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_bytes(b"first\r\n")
    target.chmod(0o640)
    _, _, write = build(tmp_path)
    await invoke(write, path="notes.txt", text="追加")
    assert target.read_bytes() == b"first\r\n" + "追加".encode()
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    await invoke(write, path="notes.txt", text="replacement", mode="overwrite")
    assert target.read_bytes() == b"replacement"
    await invoke(write, path="notes.txt", text="", mode="overwrite")
    assert target.read_bytes() == b""


@pytest.mark.parametrize("mode", ["append", "overwrite"])
async def test_write_creates_missing_file_and_parents_with_exact_bytes(
    tmp_path: Path, mode: str
) -> None:
    _, _, write = build(tmp_path)
    text = "Привет\r\n世界"
    kwargs = {"mode": mode} if mode == "overwrite" else {}
    result = await invoke(write, path="notes/2026/proposal.md", text=text, **kwargs)
    assert result.content == "wrote notes/2026/proposal.md"
    assert (tmp_path / "notes/2026/proposal.md").read_bytes() == text.encode("utf-8")


async def test_write_creates_empty_file(tmp_path: Path) -> None:
    _, _, write = build(tmp_path)
    await invoke(write, path="empty.txt", text="")
    assert (tmp_path / "empty.txt").is_file()
    assert (tmp_path / "empty.txt").read_bytes() == b""


async def test_write_rejects_nonregular_and_invalid_utf8(tmp_path: Path) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "binary").write_bytes(b"\xff")
    _, _, write = build(tmp_path)
    for path in ("dir", "binary"):
        with pytest.raises(WorkspaceError):
            await invoke(write, path=path, text="x")
    assert (tmp_path / "binary").read_bytes() == b"\xff"


async def test_tools_validate_arguments_and_utf8(tmp_path: Path) -> None:
    _, create, write = build(tmp_path)
    for tool, args in (
        (create, {"path": "", "extra": "x"}),
        (create, {"path": "x", "text": "\ud800"}),
        (write, {"path": "x", "text": "x", "mode": "bad"}),
        (write, {"path": "x", "text": "x", "extra": True}),
    ):
        with pytest.raises((ToolArgumentError, WorkspaceError)):
            await invoke(tool, **args)


async def test_tools_reject_paths_and_limits(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    (tmp_path / "leaf-link").symlink_to(tmp_path / "absent")
    (tmp_path / "target").write_text("original")
    _, create, write = build(tmp_path)
    for path in (str(tmp_path / ".." / f"{tmp_path.name}-outside"), "../outside"):
        with pytest.raises((WorkspaceError, ToolArgumentError)):
            await invoke(create, path=path)
    for path in ("link/new", "leaf-link"):
        with pytest.raises(WorkspaceError):
            await invoke(create, path=path)
    for path in ("link/new", "leaf-link", "../outside"):
        with pytest.raises(WorkspaceError):
            await invoke(write, path=path, text="x")
    with pytest.raises(WorkspaceError):
        await invoke(create, path="large", text="x" * (MAX_EDIT_BYTES + 1))
    with pytest.raises(WorkspaceError):
        await invoke(write, path="target", text="x" * (MAX_EDIT_BYTES + 1))
    assert (tmp_path / "target").read_text() == "original"


async def test_concurrent_appends_and_edit_share_serialization(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("start")
    workspace, _, write = build(tmp_path)
    edit = EditTool(workspace)
    await asyncio.gather(
        invoke(write, path="notes.txt", text="A"),
        invoke(write, path="notes.txt", text="B"),
    )
    assert target.read_text() in ("startAB", "startBA")
    await invoke(edit, path="notes.txt", old_text="start", new_text="done")
    assert target.read_text() in ("doneAB", "doneBA")
    staged = (".aodev-create-", ".aodev-edit-")
    assert not any(name.startswith(staged) for name in os.listdir(tmp_path))


async def test_staging_failure_and_cancellation_leave_no_partial_files(
    tmp_path: Path, monkeypatch
) -> None:
    target = tmp_path / "target"
    target.write_text("original")
    workspace, create, write = build(tmp_path)

    def fail_write(fd: int, data: bytes) -> None:
        os.write(fd, data[:2])
        raise OSError("staging failure")

    monkeypatch.setattr(workspace_module, "_write_all", fail_write)
    with pytest.raises(WorkspaceError):
        await invoke(create, path="created", text="partial")

    def fail_fsync(fd: int) -> None:
        raise OSError("staging failure")

    monkeypatch.setattr(os, "fsync", fail_fsync)
    with pytest.raises(WorkspaceError):
        await invoke(write, path="target", text="replacement", mode="overwrite")
    assert not (tmp_path / "created").exists()
    assert target.read_text() == "original"
    staged = (".aodev-create-", ".aodev-edit-")
    assert not any(name.startswith(staged) for name in os.listdir(tmp_path))

    monkeypatch.undo()
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(WorkspaceError, match="cancelled before commit"):
        await asyncio.to_thread(workspace.create_file, "cancelled", "text", cancelled)
    with pytest.raises(WorkspaceError, match="cancelled before it was committed"):
        await asyncio.to_thread(
            workspace.write_file, "target", "replacement", "overwrite", cancelled
        )
    assert not (tmp_path / "cancelled").exists()
    assert target.read_text() == "original"
    assert not any(name.startswith(staged) for name in os.listdir(tmp_path))


async def test_write_staging_failure_and_cancellation_leave_target_absent(
    tmp_path: Path, monkeypatch
) -> None:
    workspace, _, write = build(tmp_path)

    def fail_write(fd: int, data: bytes) -> None:
        os.write(fd, data[:2])
        raise OSError("staging failure")

    monkeypatch.setattr(workspace_module, "_write_all", fail_write)
    with pytest.raises(WorkspaceError):
        await invoke(write, path="nested/new.txt", text="partial")
    assert not (tmp_path / "nested/new.txt").exists()
    assert not any(name.startswith(".aodev-create-") for name in os.listdir(tmp_path / "nested"))

    monkeypatch.undo()
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(WorkspaceError, match="cancelled before commit"):
        await asyncio.to_thread(
            workspace.write_file, "nested/cancelled.txt", "text", "append", cancelled
        )
    assert not (tmp_path / "nested/cancelled.txt").exists()
    assert not any(name.startswith(".aodev-create-") for name in os.listdir(tmp_path / "nested"))


async def test_write_creation_conflict_preserves_external_file(tmp_path: Path, monkeypatch) -> None:
    _, _, write = build(tmp_path)
    real_link = os.link

    def claim_then_link(src, dst, **kwargs):
        leaf = dst
        parent_fd = kwargs["dst_dir_fd"]
        external_fd = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent_fd)
        os.write(external_fd, b"external")
        os.close(external_fd)
        return real_link(src, dst, **kwargs)

    monkeypatch.setattr(os, "link", claim_then_link)
    with pytest.raises(WorkspaceError):
        await invoke(write, path="claimed.txt", text="ours")
    assert (tmp_path / "claimed.txt").read_bytes() == b"external"
    assert not any(name.startswith(".aodev-create-") for name in os.listdir(tmp_path))


async def test_two_appends_create_same_missing_file_serially(tmp_path: Path) -> None:
    _, _, write = build(tmp_path)
    results = await asyncio.gather(
        invoke(write, path="new.txt", text="A"),
        invoke(write, path="new.txt", text="B"),
    )
    assert all(result.tool_call_id == "call-1" for result in results)
    assert (tmp_path / "new.txt").read_text() in {"AB", "BA"}
