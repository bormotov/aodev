import errno
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from aodev_core.authors import client_executor_author
from aodev_core.domain import ToolCall
from aodev_core.tools import tool_failure_result
from aodev_server.filesystem_names import (
    FilesystemNameError,
    classify_name_error,
    validate_full_path,
    validate_name,
)


@pytest.fixture
def directory_fd(tmp_path: Path) -> Iterator[int]:
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


@pytest.mark.parametrize(
    ("name", "violation"),
    [
        ("", "empty"),
        ("wrong\0name", "nul"),
        ("parent/child", "separator"),
        ("wrong\ud800name", "encoding"),
    ],
)
def test_rejects_invalid_component(directory_fd: int, name: str, violation: str) -> None:
    with pytest.raises(FilesystemNameError) as captured:
        validate_name(name, directory_fd, field="path", target="filename")

    assert captured.value.violation == violation


def test_accepts_name_with_newline(directory_fd: int, tmp_path: Path) -> None:
    name = "notes\n2026.md"
    validate_name(name, directory_fd, field="path", target="filename")
    (tmp_path / name).touch()

    assert os.listdir(directory_fd) == [name]


def test_name_length_uses_encoded_bytes_and_parent_limit(
    directory_fd: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "éé"
    encoded_length = len(os.fsencode(name))
    child = tmp_path / "child"
    child.mkdir()
    child_fd = os.open(child, os.O_RDONLY | os.O_DIRECTORY)
    try:
        limits = {directory_fd: encoded_length, child_fd: encoded_length - 1}

        def fpathconf(fd: int, setting: str) -> int:
            assert setting == "PC_NAME_MAX"
            return limits[fd]

        monkeypatch.setattr(os, "fpathconf", fpathconf)
        validate_name(name, directory_fd, field="path", target="filename")
        with pytest.raises(FilesystemNameError) as captured:
            validate_name(name, child_fd, field="path", target="filename")

        assert captured.value.violation == "too_long"
        assert captured.value.limit == encoded_length - 1
    finally:
        os.close(child_fd)


@pytest.mark.parametrize("unavailable", [None, ValueError(), OSError(errno.EINVAL, "unsupported")])
def test_unavailable_limit_keeps_other_checks(
    directory_fd: int, monkeypatch: pytest.MonkeyPatch, unavailable: Exception | None
) -> None:
    def fpathconf(_fd: int, _setting: str) -> int:
        if unavailable is not None:
            raise unavailable
        return -1

    monkeypatch.setattr(os, "fpathconf", fpathconf)
    validate_name("a" * 4096, directory_fd, field="path", target="filename")
    validate_full_path("/" + "a" * 4096, directory_fd, field="cwd")
    with pytest.raises(FilesystemNameError, match="NUL"):
        validate_name("x\0", directory_fd, field="path", target="filename")


def test_full_path_length_includes_terminator(
    directory_fd: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fpathconf(fd: int, setting: str) -> int:
        assert fd == directory_fd
        assert setting == "PC_PATH_MAX"
        return 8

    monkeypatch.setattr(os, "fpathconf", fpathconf)
    validate_full_path("/a/1234", directory_fd, field="cwd")
    with pytest.raises(FilesystemNameError) as captured:
        validate_full_path("/a/12345", directory_fd, field="cwd")

    assert captured.value.target == "path"
    assert captured.value.limit == 8


def test_limit_query_preserves_unexpected_os_errors(
    directory_fd: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = OSError(errno.EBADF, "invalid directory descriptor")

    def fpathconf(_fd: int, _setting: str) -> int:
        raise error

    monkeypatch.setattr(os, "fpathconf", fpathconf)
    with pytest.raises(OSError) as captured:
        validate_name("notes.md", directory_fd, field="path", target="filename")

    assert captured.value is error


def test_preflight_diagnostic_is_safe_in_tool_result(
    directory_fd: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "fpathconf", lambda _fd, _setting: 8)
    name = "private source data\n" * 100
    call = ToolCall(id="call-1", name="write", arguments={"path": name})

    with pytest.raises(FilesystemNameError) as captured:
        validate_name(name, directory_fd, field="path", target="filename")

    reply = tool_failure_result(call, captured.value, client_executor_author())
    assert reply.tool_call_id == call.id
    assert reply.content == (
        "[tool error] Invalid filename in path: the value exceeds the "
        "filesystem length limit of 8 bytes."
    )


def test_native_overlong_name_has_same_diagnostic_as_preflight(directory_fd: int) -> None:
    limit = os.fpathconf(directory_fd, "PC_NAME_MAX")
    if limit < 0:
        pytest.skip("the test filesystem does not publish a name limit")
    name = "x" * (limit + 1)
    with pytest.raises(FilesystemNameError) as preflight:
        validate_name(name, directory_fd, field="path", target="filename")
    with pytest.raises(OSError) as native:
        os.open(name, os.O_RDONLY, dir_fd=directory_fd)

    error = classify_name_error(native.value, field="path", target="filename", limit=limit)
    assert error is not None
    assert error.explanation == preflight.value.explanation


def test_native_path_length_error_omits_raw_path_and_unknown_limit() -> None:
    native = OSError(errno.ENAMETOOLONG, "private detail", "/private/source\ncontent")
    error = classify_name_error(native, field="cwd", target="path")

    assert error is not None
    assert error.limit is None
    assert str(error) == "Invalid path in cwd: the value exceeds the filesystem length limit."


def test_native_encoding_error_identifies_directory_field() -> None:
    native = OSError(errno.EILSEQ, "private detail", "private directory")
    error = classify_name_error(native, field="directory", target="directory name")

    assert error is not None
    assert error.violation == "encoding"
    assert str(error) == (
        "Invalid directory name in directory: the value cannot be represented "
        "in the filesystem encoding."
    )


@pytest.mark.parametrize(
    "code", [errno.ENOENT, errno.EACCES, errno.ELOOP, errno.ENOTDIR, errno.EINVAL]
)
def test_native_classifier_does_not_consume_unrelated_errors(code: int) -> None:
    assert classify_name_error(OSError(code, "error"), field="path", target="filename") is None
