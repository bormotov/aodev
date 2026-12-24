"""Workspace tools: turn-local navigation, bounded file inspection and editing.

The workspace root comes from operator configuration (``[workspace].root``).
Every operation re-resolves its path from the root with directory-relative
opens that disable symlink following on each component, so a call can never
escape the root or traverse a link even when the filesystem changes after a
path was checked. Synchronous filesystem work runs in a worker thread; that
worker owns and closes every descriptor on all paths, including after the
turn coroutine is cancelled while it is still running.

Editing is opt-in and separate from inspection: ``edit`` replaces one literal
occurrence in an existing UTF-8 file and commits it through a temporary
sibling, so a reader sees either the old or the new contents. Edits to one
workspace root are serialized across turns, so two calls cannot both replace
the same fragment.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import itertools
import os
import shlex
import signal
import stat
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.error_reporting import report_server_error, safe_diagnostic
from aodev_core.errors import ToolExecutionError

from aodev_server.filesystem_names import (
    NameTarget,
    PathField,
    classify_name_error,
    validate_full_path,
    validate_name,
)
from aodev_server.tools import ToolArgumentError, checked_arguments

MAX_READ_BYTES = 8 * 1024 * 1024
MAX_ENTRIES = 10_000
MAX_OUTPUT_BYTES = 32 * 1024

#: The limit on the edited file and on its proposed replacement.
MAX_EDIT_BYTES = 8 * 1024 * 1024

EXEC_DEADLINE_SECONDS = 30

DEFAULT_START_LINE = 1
DEFAULT_LINE_COUNT = 200

_PATH_DESCRIPTION = (
    "Path to a file or directory within the workspace. A relative path resolves "
    "from the turn's current working directory; an absolute path inside the "
    "workspace root resolves from the root."
)

_TRUNCATION_MARKER = "\n[truncated]"
_READ_CHUNK_BYTES = 65_536
_NEWLINE = 0x0A

# Every open follows no symlinks and never blocks on a special file.
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
# The edited file is opened for writing so a missing write permission is
# reported before anything is prepared.
_LEAF_WRITE_FLAGS = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
# The temporary sibling is created exclusively in the target's own directory.
_TEMP_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC

# One lock per workspace root, shared by every turn's registry.
_EDIT_LOCKS: dict[str, threading.Lock] = {}
_EDIT_LOCKS_GUARD = threading.Lock()
# Temporary siblings are named with a per-process counter.
_TEMP_COUNTER = itertools.count()


def _encode_text(value: str, tool: str) -> bytes:
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError:
        raise ToolArgumentError(f"{tool} text is not valid UTF-8") from None


def _write_all(fd: int, data: bytes) -> None:
    offset = 0
    while offset < len(data):
        offset += os.write(fd, data[offset:])


class WorkspaceError(ToolExecutionError):
    """Keep the path in the exception detail and the reason in the tool reply."""

    def __init__(self, reason: str, *, path: str | None = None, detail: str | None = None) -> None:
        detail = reason if detail is None else detail
        super().__init__(reason, detail=f"{path}: {detail}" if path is not None else detail)


class _MissingWorkspacePath(WorkspaceError):
    """A workspace lookup failed because a path component was missing."""


def _fs_error(rel: str, exc: OSError) -> WorkspaceError:
    """Sanitize a filesystem failure so no absolute path reaches the loop."""

    known_reason = {
        errno.ELOOP: "path traverses a symbolic link",
        errno.ENOENT: "no such file or directory",
        errno.ENOTDIR: "not a directory",
        errno.EACCES: "permission denied",
    }.get(exc.errno)
    detail = known_reason or exc.strerror or f"errno {exc.errno}"
    report_server_error("workspace", "filesystem", error=exc, diagnostic=detail)
    reason = known_reason or {
        errno.EPERM: "permission denied",
        errno.EEXIST: "The destination already exists.",
        errno.ENOSPC: "The filesystem is out of space.",
        errno.EROFS: "The filesystem is read-only.",
    }.get(exc.errno, "The filesystem operation failed.")
    error_type = _MissingWorkspacePath if exc.errno == errno.ENOENT else WorkspaceError
    return error_type(reason, path=rel, detail=detail)


def _close(fd: int) -> None:
    try:
        os.close(fd)
    except OSError:
        pass


def _components(root: Path, path: object) -> tuple[list[str], bool]:
    """Split a model-supplied path into normalized components.

    The boolean result reports whether the components start at the workspace
    root, which is true for an absolute path inside the root. Absolute paths
    are normalized lexically and never resolved, so a missing create target
    still works and a symlink component is rejected by the caller's walk.
    """

    if not isinstance(path, str):
        raise ToolArgumentError("path must be a string")
    if path == "":
        raise ToolArgumentError("path must not be empty")
    if not Path(path).is_absolute():
        return [part for part in path.split("/") if part not in ("", ".")], False
    try:
        relative = Path(os.path.normpath(path)).relative_to(root)
    except ValueError:
        raise ToolArgumentError(
            "Use a path relative to the workspace or an absolute path inside it.",
            detail="absolute paths are not allowed outside the workspace root",
        ) from None
    return [part for part in relative.parts if part not in ("", ".")], True


def _relative(components: Sequence[str]) -> str:
    return "/".join(components) or "."


def _open_error(parent_fd: int, part: str, path: str, exc: OSError) -> WorkspaceError:
    """Report a symlink component as such, even where O_DIRECTORY masks ELOOP."""

    if exc.errno == errno.ENOTDIR:
        try:
            info = os.stat(part, dir_fd=parent_fd, follow_symlinks=False)
        except OSError:
            info = None
        if info is not None and stat.S_ISLNK(info.st_mode):
            return WorkspaceError("path traverses a symbolic link", path=path)
    return _fs_error(path, exc)


def _raise_name_error(
    exc: OSError,
    *,
    field: PathField,
    target: NameTarget,
) -> None:
    error = classify_name_error(exc, field=field, target=target)
    if error is not None:
        report_server_error("workspace", "filesystem", error=error, diagnostic=error.explanation)
        raise error from None


def _fstat_kind(fd: int, rel: str) -> str:
    try:
        info = os.fstat(fd)
    except OSError as exc:
        raise _fs_error(rel, exc) from None
    if stat.S_ISDIR(info.st_mode):
        return "dir"
    if stat.S_ISREG(info.st_mode):
        return "file"
    return "other"


def _walk(
    root: Path,
    cwd: tuple[str, ...],
    path: str,
    *,
    final: Literal["dir", "file", "any"],
    field: PathField = "path",
) -> tuple[int, tuple[str, ...]]:
    """Open ``path`` from the root, returning its descriptor and components.

    Components open in order with symlink following disabled, so a symlink is
    rejected before a later ``..`` could mask it, and a ``..`` above the root
    fails before anything is opened. The caller owns the returned descriptor.
    """

    components, from_root = _components(root, path)
    parts = [*components] if from_root else [*cwd, *components]
    display = _relative(parts)
    logical: list[str] = []
    try:
        fd = os.open(root, _DIR_FLAGS)
    except OSError as exc:
        raise _fs_error("workspace root", exc) from None
    try:
        for index, part in enumerate(parts):
            last = index == len(parts) - 1
            if part == "..":
                if not logical:
                    raise WorkspaceError("path escapes the workspace root")
                try:
                    next_fd = os.open("..", _DIR_FLAGS, dir_fd=fd)
                except OSError as exc:
                    raise _fs_error(display, exc) from None
                logical.pop()
            else:
                flags = _FILE_FLAGS if last and final != "dir" else _DIR_FLAGS
                target = "directory name" if flags == _DIR_FLAGS else "filename"
                validate_name(part, fd, field=field, target=target)
                try:
                    next_fd = os.open(part, flags, dir_fd=fd)
                except OSError as exc:
                    _raise_name_error(exc, field=field, target=target)
                    raise _open_error(fd, part, display, exc) from None
                logical.append(part)
            os.close(fd)
            fd = next_fd
        _require_kind(fd, final, display)
    except OSError as exc:
        _close(fd)
        raise _fs_error(display, exc) from None
    except BaseException:
        _close(fd)
        raise
    return fd, tuple(logical)


def _open_parent(
    root: Path,
    cwd: tuple[str, ...],
    path: str,
    *,
    parents: Literal["existing", "create", "preflight"] = "existing",
) -> tuple[int, str, tuple[str, ...]]:
    """Open the directory that holds the target and return the leaf's name.

    The leaf is not opened here: the caller opens it relative to the returned
    descriptor, so a symlink at the leaf is refused when it is opened rather
    than when the path is inspected. Directory components open in order with
    symlink following disabled, and ``..`` walks the validated ancestry, so a
    link can never redirect the lookup. The caller owns the returned descriptor.

    In create mode, missing directories are created relative to their parent and
    opened with the same no-follow flags. In preflight mode, the returned
    descriptor may be the nearest existing ancestor. Names below that ancestor
    are checked provisionally against its limits, without creating directories.
    """

    path_parts, from_root = _components(root, path)
    if not path_parts:
        raise WorkspaceError("path must name a file")
    leaf = path_parts[-1]
    if leaf == "..":
        raise WorkspaceError("path escapes the workspace root")
    parts = [*path_parts] if from_root else [*cwd, *path_parts]
    display = _relative(parts)
    logical: list[str] = []
    missing_depth = 0
    try:
        fd = os.open(root, _DIR_FLAGS)
    except OSError as exc:
        raise _fs_error("workspace root", exc) from None
    try:
        for part in parts[:-1]:
            if part == "..":
                if not logical:
                    raise WorkspaceError("path escapes the workspace root")
                logical.pop()
                if missing_depth:
                    missing_depth -= 1
                    continue
                try:
                    next_fd = os.open("..", _DIR_FLAGS, dir_fd=fd)
                except OSError as exc:
                    raise _fs_error(display, exc) from None
            else:
                validate_name(part, fd, field="path", target="directory name")
                if missing_depth:
                    logical.append(part)
                    missing_depth += 1
                    continue
                try:
                    next_fd = os.open(part, _DIR_FLAGS, dir_fd=fd)
                except OSError as exc:
                    if exc.errno != errno.ENOENT or parents == "existing":
                        _raise_name_error(exc, field="path", target="directory name")
                        raise _open_error(fd, part, display, exc) from None
                    if parents == "preflight":
                        logical.append(part)
                        missing_depth = 1
                        continue
                    try:
                        os.mkdir(part, dir_fd=fd)
                    except FileExistsError:
                        # Another actor created the name first; the no-follow
                        # open below still refuses a symlink or non-directory.
                        pass
                    except OSError as mkdir_exc:
                        _raise_name_error(mkdir_exc, field="path", target="directory name")
                        raise _open_error(fd, part, display, mkdir_exc) from None
                    try:
                        next_fd = os.open(part, _DIR_FLAGS, dir_fd=fd)
                    except OSError as retry_exc:
                        _raise_name_error(retry_exc, field="path", target="directory name")
                        raise _open_error(fd, part, display, retry_exc) from None
                logical.append(part)
            os.close(fd)
            fd = next_fd
        validate_name(leaf, fd, field="path", target="filename")
    except BaseException:
        _close(fd)
        raise
    return fd, leaf, tuple(logical)


def _require_kind(fd: int, final: Literal["dir", "file", "any"], path: str) -> None:
    if final == "any":
        return
    kind = _fstat_kind(fd, path)
    if final == "dir" and kind != "dir":
        raise WorkspaceError("not a directory", path=path)
    if final == "file" and kind != "file":
        raise WorkspaceError("not a regular file", path=path)


def _escape(name: str) -> str:
    """Escape a filename so one entry can never be mistaken for two lines."""

    return name.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")


def _fit_output(text: str) -> str:
    """Cap a result at the UTF-8 output limit, marking truncation explicitly."""

    data = text.encode("utf-8")
    if len(data) <= MAX_OUTPUT_BYTES:
        return text
    marker = _TRUNCATION_MARKER.encode()
    head = data[: MAX_OUTPUT_BYTES - len(marker)].decode("utf-8", errors="ignore")
    return head + _TRUNCATION_MARKER


def _entry_type(name: str, dir_fd: int, components: Sequence[str]) -> str:
    try:
        info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError as exc:
        raise _fs_error(_relative([*components, name]), exc) from None
    if stat.S_ISLNK(info.st_mode):
        return "link"
    if stat.S_ISDIR(info.st_mode):
        return "dir"
    if stat.S_ISREG(info.st_mode):
        return "file"
    return "other"


def _file_size(fd: int, rel: str) -> int:
    try:
        return os.fstat(fd).st_size
    except OSError as exc:
        raise _fs_error(rel, exc) from None


def _nth_newline(data: bytes | bytearray, nth: int) -> int:
    """Return the offset just after the ``nth`` (1-based) newline."""

    seen = 0
    for index, byte in enumerate(data):
        if byte == _NEWLINE:
            seen += 1
            if seen == nth:
                return index + 1
    return len(data)


def _split_byte_lines(data: bytes) -> list[bytes]:
    """Split raw bytes into lines, keeping each line's newline when present."""

    lines: list[bytes] = []
    start = 0
    while True:
        index = data.find(b"\n", start)
        if index < 0:
            if start < len(data):
                lines.append(data[start:])
            return lines
        lines.append(data[start : index + 1])
        start = index + 1


def _read_line_range(fd: int, rel: str, start_line: int, line_count: int) -> str:
    """Read the 1-based ``[start_line, start_line + line_count)`` line range.

    Line endings are preserved. Bytes before the range count toward the read
    limit and are validated as UTF-8; a start line past EOF yields empty text.
    """

    wanted_last = start_line + line_count - 1
    size = _file_size(fd, rel)
    data = bytearray()
    newlines = 0
    boundary: int | None = None
    try:
        while boundary is None and len(data) < size:
            allowance = MAX_READ_BYTES - len(data)
            if allowance <= 0:
                raise WorkspaceError(f"read limit of {MAX_READ_BYTES} bytes exceeded", path=rel)
            chunk = os.read(fd, min(_READ_CHUNK_BYTES, allowance))
            if not chunk:
                break
            newlines += chunk.count(b"\n")
            data.extend(chunk)
            if newlines >= wanted_last:
                boundary = _nth_newline(data, wanted_last)
    except OSError as exc:
        raise _fs_error(rel, exc) from None
    payload = bytes(data if boundary is None else data[:boundary])
    try:
        payload.decode("utf-8")
    except UnicodeDecodeError:
        raise WorkspaceError("not valid UTF-8", path=rel) from None
    selected = _split_byte_lines(payload)[start_line - 1 : start_line - 1 + line_count]
    return b"".join(selected).decode("utf-8")


class _Scan:
    """Per-call budgets shared across every file and directory inspected."""

    __slots__ = ("bytes_read", "entries")

    def __init__(self) -> None:
        self.bytes_read = 0
        self.entries = 0


def _read_whole(fd: int, rel: str, state: _Scan) -> bytes:
    """Read a whole regular file within the shared per-call byte budget."""

    size = _file_size(fd, rel)
    if state.bytes_read + size > MAX_READ_BYTES:
        raise WorkspaceError(f"read limit of {MAX_READ_BYTES} bytes exceeded", path=rel)
    chunks: list[bytes] = []
    read = 0
    try:
        while read < size:
            chunk = os.read(fd, min(_READ_CHUNK_BYTES, size - read))
            if not chunk:
                break
            chunks.append(chunk)
            read += len(chunk)
    except OSError as exc:
        raise _fs_error(rel, exc) from None
    state.bytes_read += read
    return b"".join(chunks)


def _split_text_lines(text: str) -> list[str]:
    """Split text into lines without their newline characters."""

    lines: list[str] = []
    start = 0
    while True:
        index = text.find("\n", start)
        if index < 0:
            if start < len(text):
                lines.append(text[start:])
            return lines
        lines.append(text[start:index])
        start = index + 1


def _matches_in_file(
    fd: int, rel: str, pattern: str, state: _Scan, *, strict: bool
) -> list[tuple[str, int, str]]:
    """Return ``(path, line number, line)`` matches of a literal pattern.

    Recursive callers pass ``strict=False`` so non-UTF-8 files are skipped;
    a direct search of a non-UTF-8 file is an error.
    """

    data = _read_whole(fd, rel, state)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        if strict:
            raise WorkspaceError("not valid UTF-8", path=rel) from None
        return []
    return [
        (rel, number, line)
        for number, line in enumerate(_split_text_lines(text), start=1)
        if pattern in line
    ]


def _scan_tree(
    start_fd: int,
    start_components: Sequence[str],
    pattern: str,
    state: _Scan,
) -> list[tuple[str, int, str]]:
    """Search a directory tree iteratively; closes start_fd and every child fd.

    Symbolic links, special files and non-UTF-8 files are skipped, and both
    the entry and byte budgets are shared with the rest of the call.
    """

    pending: list[tuple[int, tuple[str, ...]]] = [(start_fd, tuple(start_components))]
    matches: list[tuple[str, int, str]] = []
    try:
        while pending:
            fd, components = pending.pop()
            try:
                rel_dir = _relative(components)
                try:
                    names = os.listdir(fd)
                except OSError as exc:
                    raise _fs_error(rel_dir, exc) from None
                state.entries += len(names)
                if state.entries > MAX_ENTRIES:
                    raise WorkspaceError(
                        f"directory entry limit of {MAX_ENTRIES} exceeded", path=rel_dir
                    )
                for name in sorted(names):
                    rel = _relative([*components, name])
                    try:
                        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    except OSError as exc:
                        raise _fs_error(rel, exc) from None
                    if stat.S_ISDIR(info.st_mode):
                        try:
                            child = os.open(name, _DIR_FLAGS, dir_fd=fd)
                        except OSError as exc:
                            raise _open_error(fd, name, rel, exc) from None
                        pending.append((child, (*components, name)))
                    elif stat.S_ISREG(info.st_mode):
                        try:
                            child = os.open(name, _FILE_FLAGS, dir_fd=fd)
                        except OSError as exc:
                            raise _fs_error(rel, exc) from None
                        try:
                            matches.extend(
                                _matches_in_file(child, rel, pattern, state, strict=False)
                            )
                        finally:
                            _close(child)
            finally:
                _close(fd)
    except BaseException:
        for leftover_fd, _ in pending:
            _close(leftover_fd)
        raise
    return matches


def _edit_lock(root: Path) -> threading.Lock:
    """The process-wide lock for one workspace root.

    Every turn's registry resolves the same root to the same lock, so two
    turns cannot read, match and commit one file at the same time.
    """

    key = str(root)
    with _EDIT_LOCKS_GUARD:
        lock = _EDIT_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _EDIT_LOCKS[key] = lock
        return lock


def _count_occurrences(data: bytes, needle: bytes) -> int:
    """Count literal occurrences of ``needle``, counting overlapping ones."""

    count = 0
    start = 0
    while True:
        index = data.find(needle, start)
        if index < 0:
            return count
        count += 1
        # Advance one byte so an occurrence overlapping the previous one counts.
        start = index + 1


def _replace_once(data: bytes, old: bytes, new: bytes, rel: str) -> bytes:
    """Replace the single literal occurrence of ``old`` with ``new``.

    Bytes outside the match are preserved exactly, so line endings and the
    encoding of the surrounding text never change.
    """

    count = _count_occurrences(data, old)
    if count == 0:
        raise WorkspaceError("text to replace was not found", path=rel)
    if count > 1:
        raise WorkspaceError(f"text to replace is not unique ({count} occurrences)", path=rel)
    index = data.find(old)
    result = data[:index] + new + data[index + len(old) :]
    if len(result) > MAX_EDIT_BYTES:
        raise WorkspaceError(f"result exceeds the edit limit of {MAX_EDIT_BYTES} bytes", path=rel)
    return result


def _read_for_edit(fd: int, rel: str) -> bytes:
    """Read a whole regular file within the edit byte limit."""

    size = _file_size(fd, rel)
    if size > MAX_EDIT_BYTES:
        raise WorkspaceError(f"file exceeds the edit limit of {MAX_EDIT_BYTES} bytes", path=rel)
    chunks: list[bytes] = []
    read = 0
    try:
        while read < size:
            chunk = os.read(fd, min(_READ_CHUNK_BYTES, size - read))
            if not chunk:
                break
            chunks.append(chunk)
            read += len(chunk)
    except OSError as exc:
        raise _fs_error(rel, exc) from None
    return b"".join(chunks)


def _require_unchanged(parent_fd: int, leaf: str, before: os.stat_result, rel: str) -> None:
    """Refuse to commit over a file that changed while the replacement was prepared."""

    try:
        current = os.stat(leaf, dir_fd=parent_fd, follow_symlinks=False)
    except OSError as exc:
        _raise_name_error(exc, field="path", target="filename")
        raise _fs_error(rel, exc) from None
    if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
        raise WorkspaceError("file was replaced during the edit", path=rel)
    if current.st_mtime_ns != before.st_mtime_ns or current.st_size != before.st_size:
        raise WorkspaceError("file changed during the edit", path=rel)


class Workspace:
    """A turn-local view of the configured workspace root."""

    def __init__(self, root: Path, initial_directory: Path | str | None = None) -> None:
        self._root = Path(root).resolve()
        self._cwd: tuple[str, ...] = ()
        if initial_directory is not None:
            try:
                candidate = Path(initial_directory).resolve(strict=True)
                relative = candidate.relative_to(self._root)
                components = self.enter_directory(relative.as_posix() or ".")
                self._cwd = components
            except (OSError, RuntimeError, ValueError, WorkspaceError):
                # Projects can become unavailable or ineligible between turns.
                self._cwd = ()

    def check_mutation_path(self, path: str) -> None:
        """Check name constraints before inspecting content or creating directories."""
        fd, _, _ = _open_parent(self._root, self._cwd, path, parents="preflight")
        _close(fd)

    def create_file(self, path: str, text: str, cancelled: threading.Event | None = None) -> str:
        encoded = _encode_text(text, "create")
        if len(encoded) > MAX_EDIT_BYTES:
            raise WorkspaceError(f"result exceeds the file limit of {MAX_EDIT_BYTES} bytes")
        with _edit_lock(self._root):
            parent_fd, leaf, logical = _open_parent(self._root, self._cwd, path, parents="create")
            rel = _relative((*logical, leaf))
            try:
                self._publish_new_file(parent_fd, leaf, encoded, rel, cancelled, "create")
                return _fit_output(f"created {rel}")
            except OSError as exc:
                raise _open_error(parent_fd, leaf, rel, exc) from None
            finally:
                _close(parent_fd)

    def write_file(
        self, path: str, text: str, mode: str, cancelled: threading.Event | None = None
    ) -> str:
        addition = _encode_text(text, "write")
        if len(addition) > MAX_EDIT_BYTES:
            components, from_root = _components(self._root, path)
            rel = _relative(components if from_root else (*self._cwd, *components))
            raise WorkspaceError(f"text exceeds the file limit of {MAX_EDIT_BYTES} bytes", path=rel)
        with _edit_lock(self._root):
            parent_fd, leaf, logical = _open_parent(self._root, self._cwd, path, parents="create")
            rel = _relative((*logical, leaf))
            try:
                try:
                    fd = os.open(leaf, _LEAF_WRITE_FLAGS, dir_fd=parent_fd)
                except OSError as exc:
                    if exc.errno == errno.ENOENT:
                        try:
                            self._publish_new_file(
                                parent_fd, leaf, addition, rel, cancelled, "write"
                            )
                        except OSError as publish_error:
                            raise _fs_error(rel, publish_error) from None
                        return _fit_output(f"wrote {rel}")
                    _raise_name_error(exc, field="path", target="filename")
                    raise _open_error(parent_fd, leaf, rel, exc) from None
                try:
                    if _fstat_kind(fd, rel) != "file":
                        raise WorkspaceError("not a regular file", path=rel)
                    before = os.fstat(fd)
                    original = _read_for_edit(fd, rel)
                    try:
                        original.decode("utf-8")
                    except UnicodeDecodeError:
                        raise WorkspaceError("not valid UTF-8", path=rel) from None
                    result = original + addition if mode == "append" else addition
                    if len(result) > MAX_EDIT_BYTES:
                        raise WorkspaceError(
                            f"result exceeds the file limit of {MAX_EDIT_BYTES} bytes", path=rel
                        )
                    try:
                        self._commit(parent_fd, leaf, result, before, rel, cancelled)
                    except OSError as exc:
                        raise _fs_error(rel, exc) from None
                finally:
                    _close(fd)
            finally:
                _close(parent_fd)
        return _fit_output(f"wrote {rel}")

    @staticmethod
    def _publish_new_file(
        parent_fd: int,
        leaf: str,
        data: bytes,
        rel: str,
        cancelled: threading.Event | None,
        operation: str,
    ) -> None:
        """Stage and exclusively publish a complete new file in its parent."""

        temp = f".aodev-create-{os.getpid()}-{next(_TEMP_COUNTER)}"
        fd: int | None = None
        try:
            fd = os.open(temp, _TEMP_FLAGS, 0o600, dir_fd=parent_fd)
            _write_all(fd, data)
            os.fsync(fd)
            os.close(fd)
            fd = None
            if cancelled is not None and cancelled.is_set():
                raise WorkspaceError(f"{operation} was cancelled before commit", path=rel)
            validate_name(leaf, parent_fd, field="path", target="filename")
            try:
                os.link(
                    temp, leaf, src_dir_fd=parent_fd, dst_dir_fd=parent_fd, follow_symlinks=False
                )
            except OSError as exc:
                _raise_name_error(exc, field="path", target="filename")
                raise
        except BaseException:
            if fd is not None:
                _close(fd)
            try:
                os.unlink(temp, dir_fd=parent_fd)
            except OSError:
                pass
            raise
        try:
            os.unlink(temp, dir_fd=parent_fd)
        except OSError:
            pass

    @property
    def cwd(self) -> str:
        """The current directory as a workspace-relative path."""
        return _relative(self._cwd)

    @property
    def root(self) -> Path:
        """The configured workspace root."""
        return self._root

    def set_cwd(self, components: Sequence[str]) -> None:
        """Publish a directory reached successfully by :meth:`enter_directory`."""
        self._cwd = tuple(components)

    @property
    def absolute_cwd(self) -> Path:
        """The current directory as an absolute path beneath the workspace root."""
        return self._root.joinpath(*self._cwd)

    def enter_directory(self, path: str) -> tuple[str, ...]:
        """Resolve ``path`` and return its components without publishing them."""
        fd, logical = _walk(self._root, self._cwd, path, final="dir")
        _close(fd)
        return logical

    def list_directory(self, path: str) -> str:
        """List immediate entries as ``<type> <name>`` lines in lexical order."""

        fd, logical = _walk(self._root, self._cwd, path, final="dir")
        rel = _relative(logical)
        try:
            names = os.listdir(fd)
            if len(names) > MAX_ENTRIES:
                raise WorkspaceError(f"directory entry limit of {MAX_ENTRIES} exceeded", path=rel)
            entries = [(name, _entry_type(name, fd, logical)) for name in sorted(names)]
        except OSError as exc:
            raise _fs_error(rel, exc) from None
        finally:
            _close(fd)
        text = "\n".join(f"{kind} {_escape(name)}" for name, kind in entries)
        return _fit_output(text)

    def read_file(self, path: str, start_line: int, line_count: int) -> str:
        """Read a UTF-8 line range of a regular file, preserving line endings."""

        fd, logical = _walk(self._root, self._cwd, path, final="file")
        rel = _relative(logical)
        try:
            text = _read_line_range(fd, rel, start_line, line_count)
        finally:
            _close(fd)
        return _fit_output(text)

    def cat_file(self, path: str) -> str:
        """Read a regular file's UTF-8 text from the beginning, preserving line endings."""

        fd, logical = _walk(self._root, self._cwd, path, final="file")
        rel = _relative(logical)
        try:
            data = _read_whole(fd, rel, _Scan())
        finally:
            _close(fd)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise WorkspaceError("not valid UTF-8", path=rel) from None
        return _fit_output(text)

    def search(self, path: str, pattern: str) -> str:
        """Search a file or directory tree for case-sensitive literal matches."""

        fd, logical = _walk(self._root, self._cwd, path, final="any")
        rel = _relative(logical)
        try:
            kind = _fstat_kind(fd, rel)
        except Exception:
            _close(fd)
            raise
        if kind == "dir":
            # The scan owns the descriptor and closes it on every path.
            matches = _scan_tree(fd, logical, pattern, _Scan())
        elif kind == "file":
            try:
                matches = _matches_in_file(fd, rel, pattern, _Scan(), strict=True)
            finally:
                _close(fd)
        else:
            _close(fd)
            raise WorkspaceError("not a regular file or directory", path=rel)
        matches.sort(key=lambda match: (match[0], match[1]))
        lines = [f"{_escape(match_rel)}:{number}:{text}" for match_rel, number, text in matches]
        return _fit_output("\n".join(lines))

    def replace_in_file(
        self,
        path: str,
        old_text: str,
        new_text: str,
        cancelled: threading.Event | None = None,
    ) -> str:
        """Replace one literal occurrence of ``old_text`` in a workspace file.

        The target is resolved from the current working directory when relative,
        or from the workspace root when absolute, and committed through a
        temporary sibling in its own directory, so a reader sees either the old
        or the new contents. The whole sequence runs under the workspace lock, so
        a second turn validates its replacement against the latest committed
        contents.
        """

        with _edit_lock(self._root):
            return self._replace_in_file(path, old_text, new_text, cancelled)

    def _replace_in_file(
        self,
        path: str,
        old_text: str,
        new_text: str,
        cancelled: threading.Event | None,
    ) -> str:
        parent_fd, leaf, logical = _open_parent(self._root, self._cwd, path)
        rel = _relative((*logical, leaf))
        leaf_fd: int | None = None
        try:
            try:
                leaf_fd = os.open(leaf, _LEAF_WRITE_FLAGS, dir_fd=parent_fd)
            except OSError as exc:
                _raise_name_error(exc, field="path", target="filename")
                raise _open_error(parent_fd, leaf, rel, exc) from None
            try:
                if _fstat_kind(leaf_fd, rel) != "file":
                    raise WorkspaceError("not a regular file", path=rel)
                before = os.fstat(leaf_fd)
                data = _read_for_edit(leaf_fd, rel)
                try:
                    data.decode("utf-8")
                except UnicodeDecodeError:
                    raise WorkspaceError("not valid UTF-8", path=rel) from None
                try:
                    old = old_text.encode("utf-8")
                    new = new_text.encode("utf-8")
                except UnicodeEncodeError:
                    raise WorkspaceError("edit text is not valid UTF-8") from None
                result = _replace_once(data, old, new, rel)
                self._commit(parent_fd, leaf, result, before, rel, cancelled)
            except OSError as exc:
                raise _fs_error(rel, exc) from None
            finally:
                _close(leaf_fd)
        finally:
            _close(parent_fd)
        return _fit_output(f"edited {rel}")

    def _commit(
        self,
        parent_fd: int,
        leaf: str,
        data: bytes,
        before: os.stat_result,
        rel: str,
        cancelled: threading.Event | None,
    ) -> None:
        """Replace the target's contents with ``data`` through a temporary sibling.

        The replacement is staged in a file created exclusively in the target's
        own directory, given the target's ordinary permission bits and closed
        before an atomic rename, so a reader never sees partial contents. A
        failure before the rename removes the staged file and leaves the
        original untouched.
        """

        temp_name = f".aodev-edit-{os.getpid()}-{next(_TEMP_COUNTER)}"
        temp_fd: int | None = None
        try:
            temp_fd = os.open(temp_name, _TEMP_FLAGS, 0o600, dir_fd=parent_fd)
            written = 0
            while written < len(data):
                written += os.write(temp_fd, data[written:])
            os.fchmod(temp_fd, stat.S_IMODE(before.st_mode))
            os.fsync(temp_fd)
            os.close(temp_fd)
            temp_fd = None
            validate_name(leaf, parent_fd, field="path", target="filename")
            _require_unchanged(parent_fd, leaf, before, rel)
            if cancelled is not None and cancelled.is_set():
                raise WorkspaceError("edit was cancelled before it was committed", path=rel)
            try:
                os.rename(temp_name, leaf, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
            except OSError as exc:
                _raise_name_error(exc, field="path", target="filename")
                raise
        except BaseException:
            if temp_fd is not None:
                _close(temp_fd)
            try:
                os.unlink(temp_name, dir_fd=parent_fd)
            except OSError:
                pass
            raise


class CdTool:
    """Changes the working directory for the current turn."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="cd",
            description=(
                "Change the working directory for this turn; returns its "
                "workspace-relative path ('.' for the workspace root)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": _PATH_DESCRIPTION,
                    }
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "path")
        if "path" not in arguments:
            raise ToolArgumentError("cd requires a 'path' argument")
        components = await asyncio.to_thread(self._workspace.enter_directory, arguments["path"])
        # Publish only after the change succeeded, so a failed cd keeps the old directory.
        self._workspace.set_cwd(components)
        return ToolResult(tool_call_id=call.id, content=_relative(components))


class PwdTool:
    """Reports the absolute current directory for this turn."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="pwd",
            description="Return the absolute path of the current workspace directory.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        checked_arguments(call)
        return ToolResult(tool_call_id=call.id, content=str(self._workspace.absolute_cwd))


class LsTool:
    """Lists the immediate entries of a directory in the workspace."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="ls",
            description=(
                "List a directory's immediate entries in lexical order as "
                "'<type> <name>' lines (dir, link, file or other)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": _PATH_DESCRIPTION,
                    }
                },
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "path")
        path = arguments.get("path", ".")
        content = await asyncio.to_thread(self._workspace.list_directory, path)
        return ToolResult(tool_call_id=call.id, content=content)


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ToolArgumentError(f"{name} must be a positive integer")
    return value


class ReadTool:
    """Reads a UTF-8 line range from a regular file in the workspace."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="read",
            description=(
                "Read UTF-8 text from a file by 1-based line range; returns the "
                "requested lines with their original line endings."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": _PATH_DESCRIPTION,
                    },
                    "start_line": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "First line to read (default 1).",
                    },
                    "line_count": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Number of lines to read (default 200).",
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "path", "start_line", "line_count")
        if "path" not in arguments:
            raise ToolArgumentError("read requires a 'path' argument")
        start_line = _positive_int(arguments.get("start_line", DEFAULT_START_LINE), "start_line")
        line_count = _positive_int(arguments.get("line_count", DEFAULT_LINE_COUNT), "line_count")
        content = await asyncio.to_thread(
            self._workspace.read_file, arguments["path"], start_line, line_count
        )
        return ToolResult(tool_call_id=call.id, content=content)


class CatTool:
    """Reads a whole UTF-8 file from its beginning."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="cat",
            description=(
                "Read a whole UTF-8 file from its beginning; returns the file's "
                "text with its original line endings, bounded to the output limit "
                "with an explicit truncation marker. Use 'read' for later ranges."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": _PATH_DESCRIPTION,
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "path")
        if "path" not in arguments:
            raise ToolArgumentError("cat requires a 'path' argument")
        content = await asyncio.to_thread(self._workspace.cat_file, arguments["path"])
        return ToolResult(tool_call_id=call.id, content=content)


class GrepTool:
    """Searches a file or directory tree for a literal string."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="grep",
            description=(
                "Case-sensitive literal search of a file or directory tree; "
                "returns 'path:line:matching line' in path and line order."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Literal text to find; must not contain line breaks.",
                    },
                    "path": {
                        "type": "string",
                        "description": _PATH_DESCRIPTION,
                    },
                },
                "required": ["pattern"],
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "pattern", "path")
        if "pattern" not in arguments:
            raise ToolArgumentError("grep requires a 'pattern' argument")
        pattern = arguments["pattern"]
        if not isinstance(pattern, str):
            raise ToolArgumentError("grep pattern must be a string")
        if pattern == "":
            raise ToolArgumentError("grep pattern must not be empty")
        if "\n" in pattern or "\r" in pattern:
            raise ToolArgumentError("grep pattern must not contain line breaks")
        path = arguments.get("path", ".")
        content = await asyncio.to_thread(self._workspace.search, path, pattern)
        return ToolResult(tool_call_id=call.id, content=content)


class ExecError(ToolExecutionError):
    """A workspace program execution failure reported as a tool error."""


_EXEC_STREAM_LIMIT = (MAX_OUTPUT_BYTES - 256) // 2


class _ExecOutput(asyncio.SubprocessProtocol):
    """Drain both pipes while retaining only the prefix used in the result."""

    def __init__(self) -> None:
        self.finished = asyncio.Event()
        self.streams = {1: bytearray(), 2: bytearray()}

    def pipe_data_received(self, fd: int, data: bytes) -> None:
        stream = self.streams[fd]
        # One extra byte distinguishes exactly full output from truncated output.
        remaining = _EXEC_STREAM_LIMIT + 1 - len(stream)
        stream.extend(data[:remaining])

    def connection_lost(self, exc: Exception | None) -> None:
        self.finished.set()


def _limit_text(text: str, limit: int) -> str:
    """Cap text at ``limit`` UTF-8 bytes with an explicit truncation marker."""

    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    marker = b"\n[truncated]\n"
    head = data[: max(0, limit - len(marker))].decode("utf-8", errors="ignore")
    return head + marker.decode()


def _child_env() -> dict[str, str]:
    """A minimal child environment without service credentials."""

    env: dict[str, str] = {}
    path = os.environ.get("PATH")
    if path:
        env["PATH"] = path
    return env


def _execution_directory(workspace: Workspace, cwd: str | None) -> str:
    if not cwd:
        fd, logical = _walk(workspace.root, workspace._cwd, ".", final="dir")
    else:
        path = Path(cwd)
        if path.is_absolute():
            try:
                cwd = path.relative_to(workspace.root).as_posix()
            except ValueError:
                raise ToolArgumentError("absolute cwd must be inside the workspace root") from None
        fd, logical = _walk(workspace.root, (), cwd, final="dir", field="cwd")
    _close(fd)
    launch_path = os.path.join(workspace.root, *logical)
    if cwd:
        # A subprocess receives an absolute pathname, so lookup starts at /.
        validate_full_path(launch_path, os.sep, field="cwd")
    return launch_path


_MISSING_EXEC_DIRECTORY = "The working directory was not found."


def _missing_exec_target(filename: str | None, executable: str, cwd: str) -> str:
    if filename == cwd and filename != executable:
        return _MISSING_EXEC_DIRECTORY
    if filename == executable and filename != cwd:
        name = os.path.basename(executable)
        if name.isprintable() and safe_diagnostic(name, limit=80) == name:
            return f"Could not launch executable {name!r} (file not found)."
        return "Could not launch the executable (file not found)."
    return "Process launch failed (file not found)."


async def _execute(tool: str, args: Sequence[str], cwd: str, *, explicit_cwd: bool) -> str:
    output = _ExecOutput()
    loop = asyncio.get_running_loop()
    launch = asyncio.create_task(
        loop.subprocess_exec(
            lambda: output,
            *args,
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_child_env(),
            start_new_session=True,
        )
    )
    transport = None
    timed_out = False
    try:
        try:
            transport, _ = await asyncio.shield(launch)
        except OSError as exc:
            if explicit_cwd and exc.filename == cwd and cwd != args[0]:
                _raise_name_error(exc, field="cwd", target="path")
            report_server_error(
                "workspace", tool, error=exc, kind=f"{tool}_launch", diagnostic=exc.strerror
            )
            reason = {
                errno.ENOENT: "The program or working directory was not found.",
                errno.EACCES: "Permission was denied when starting the program.",
                errno.EPERM: "Permission was denied when starting the program.",
                errno.ENOEXEC: "The program is not in an executable format.",
            }.get(exc.errno, "The operating system could not start the program.")
            if tool == "exec" and exc.errno == errno.ENOENT:
                reason = _missing_exec_target(exc.filename, args[0], cwd)
            raise ExecError(reason, detail=f"launch failed: {exc.strerror or exc}") from None

        try:
            async with asyncio.timeout(EXEC_DEADLINE_SECONDS):
                await output.finished.wait()
        except TimeoutError:
            timed_out = True
            report_server_error("workspace", tool, kind="timeout", diagnostic=f"{tool} deadline")
    except asyncio.CancelledError:
        # The child may already exist even if pipe setup has not finished.
        if transport is None:
            with contextlib.suppress(OSError):
                transport, _ = await launch
        raise
    finally:
        if transport is not None and not output.finished.is_set():
            try:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(transport.get_pid(), signal.SIGKILL)
            finally:
                # Close our pipes even if a descendant left the process group.
                transport.close()
                await output.finished.wait()

    return _format_execution(output, transport.get_returncode(), timed_out)


def _format_execution(output: _ExecOutput, returncode: int | None, timed_out: bool) -> str:
    exited = not timed_out and returncode is not None and returncode >= 0
    lines = [f"exit_code={returncode if exited else ''}"]
    if not timed_out and returncode is not None and returncode < 0:
        lines.append(f"signal={-returncode}")
    if timed_out:
        lines.append(f"timeout={EXEC_DEADLINE_SECONDS}s")
        lines.append("[timeout] process group stopped")
    for fd, label in ((1, "stdout"), (2, "stderr")):
        text = output.streams[fd].decode("utf-8", errors="replace")
        lines.extend((f"{label}:", _limit_text(text, _EXEC_STREAM_LIMIT) or "(empty)"))
    return _fit_output("\n".join(lines))


def _execution_spec(name: str, description: str, command_help: str) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": command_help},
                "cwd": {
                    "type": "string",
                    "description": (
                        "Existing directory inside the workspace, relative to the workspace "
                        "root or an absolute path inside it. Use the turn's current directory "
                        "by omitting cwd or passing an empty string."
                    ),
                },
            },
            "required": ["command"],
            "additionalProperties": False,
        },
        reusable_approval_eligible=False,
    )


class _WorkspaceExecutionTool:
    def __init__(self, workspace: Workspace, spec: ToolSpec) -> None:
        self._workspace = workspace
        self.spec = spec

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "command", "cwd")
        name = self.spec.name
        if "command" not in arguments:
            raise ToolArgumentError(f"{name} requires a 'command' argument")
        command = arguments["command"]
        if not isinstance(command, str) or not command or "\x00" in command:
            raise ToolArgumentError(f"{name} command must be a non-empty string without NUL")
        cwd = arguments.get("cwd", "")
        if not isinstance(cwd, str):
            raise ToolArgumentError(f"{name} cwd must be a string")

        args = self._command_args(command)
        try:
            cwd_path = await asyncio.to_thread(_execution_directory, self._workspace, cwd)
        except _MissingWorkspacePath as exc:
            if name != "exec":
                raise
            raise WorkspaceError(_MISSING_EXEC_DIRECTORY, detail=str(exc)) from exc
        content = await _execute(name, args, cwd_path, explicit_cwd=bool(cwd))
        return ToolResult(tool_call_id=call.id, content=content)

    def _command_args(self, command: str) -> list[str]:
        raise NotImplementedError


class ExecTool(_WorkspaceExecutionTool):
    """Launch a single executable directly."""

    def __init__(self, workspace: Workspace) -> None:
        super().__init__(
            workspace,
            _execution_spec(
                "exec",
                "Run one executable directly with literal arguments. "
                "Use 'shell' for shell built-ins, chains, pipes, redirections, and expansion. "
                "To change only the starting directory, put that directory in 'cwd' "
                "and leave the leading 'cd' out of 'command'. For a single program in "
                'a subdirectory, pass {"command":"make test","cwd":"subdir"}. '
                "With no 'cwd', the program starts in the turn's current directory. "
                "The program runs with the service account's OS permissions.",
                "One executable and its literal arguments, split with POSIX quoting. "
                "Use 'cwd' for the starting directory and 'shell' for built-ins, "
                "chains such as '&&', pipes, redirections, or expansion.",
            ),
        )

    def _command_args(self, command: str) -> list[str]:
        try:
            args = shlex.split(command)
        except ValueError as exc:
            raise ExecError(
                "The command could not be parsed. Check its quoting and escapes.",
                detail=f"invalid command: {exc}",
            ) from None
        if not args:
            raise ExecError("empty command")
        return args


class ShellTool(_WorkspaceExecutionTool):
    """Interpret the supplied script in a non-interactive POSIX shell."""

    def __init__(self, workspace: Workspace) -> None:
        super().__init__(
            workspace,
            _execution_spec(
                "shell",
                "Run a POSIX shell script with /bin/sh for built-ins, chains, pipes, "
                "redirections, and expansion. Use 'exec' for one executable with literal "
                "arguments. Use 'cwd' to choose the starting directory. For a pipeline in "
                'a subdirectory, pass {"command":"git status --short | wc -l","cwd":"subdir"}. '
                "With no 'cwd', the shell starts in the turn's current directory. "
                "The script runs with the service account's OS permissions.",
                "A POSIX shell script for built-ins, chains, pipes, redirections, or expansion. "
                "Use 'cwd' for the starting directory and 'exec' for one executable "
                "with literal arguments.",
            ),
        )

    def _command_args(self, command: str) -> list[str]:
        if not command.strip():
            raise ToolArgumentError("shell command must be a nonblank string")
        return ["/bin/sh", "-c", command]


class EditTool:
    """Replaces one literal occurrence of text in a workspace file.

    The replacement is committed through a temporary sibling in the target's own
    directory, so a reader sees either the old or the new contents. A call
    whose text is absent or ambiguous leaves the file untouched.
    """

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="edit",
            description=(
                "Replace one exact occurrence of 'old_text' with 'new_text' in a "
                "file; the file must exist and contain 'old_text' exactly once. "
                "The file must be UTF-8 encoded, and the file and the result are "
                "each limited to 8 MiB. Returns the edited workspace-relative path."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "minLength": 1,
                        "description": _PATH_DESCRIPTION,
                    },
                    "old_text": {
                        "type": "string",
                        "minLength": 1,
                        "description": (
                            "Exact text to replace; must occur exactly once. Compared "
                            "character by character, including whitespace, line breaks "
                            "and other non-printable characters."
                        ),
                    },
                    "new_text": {
                        "type": "string",
                        "description": "Replacement text; an empty string removes the match.",
                    },
                },
                "required": ["path", "old_text", "new_text"],
                "additionalProperties": False,
            },
            reusable_approval_eligible=False,
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "path", "old_text", "new_text")
        if "path" not in arguments:
            raise ToolArgumentError("edit requires a 'path' argument")
        path = arguments["path"]
        if not isinstance(path, str) or path == "":
            raise ToolArgumentError("edit path must be a non-empty string")
        await asyncio.to_thread(self._workspace.check_mutation_path, path)
        for name in ("old_text", "new_text"):
            if name not in arguments:
                raise ToolArgumentError(f"edit requires a '{name}' argument")
        old_text = arguments["old_text"]
        new_text = arguments["new_text"]
        if not isinstance(old_text, str) or old_text == "":
            raise ToolArgumentError("edit old_text must be a non-empty string")
        if not isinstance(new_text, str):
            raise ToolArgumentError("edit new_text must be a string")
        cancelled = threading.Event()
        try:
            content = await asyncio.to_thread(
                self._workspace.replace_in_file, path, old_text, new_text, cancelled
            )
        except asyncio.CancelledError:
            # The worker keeps running after the turn is cancelled; ask it to
            # abandon the edit before it commits, so the file stays intact.
            cancelled.set()
            raise
        return ToolResult(tool_call_id=call.id, content=content)


class CreateTool:
    """Creates a new UTF-8 file in the workspace."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="create",
            description=(
                "Create a new UTF-8 file, making missing parent directories. "
                "Optional text defaults to an empty file."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "minLength": 1,
                        "description": _PATH_DESCRIPTION,
                    },
                    "text": {
                        "type": "string",
                        "default": "",
                        "description": "Initial file text, default empty.",
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        args = checked_arguments(call, "path", "text")
        path, content = args.get("path"), args.get("text", "")
        if not isinstance(path, str) or not path:
            raise ToolArgumentError("create path must be a non-empty string")
        await asyncio.to_thread(self._workspace.check_mutation_path, path)
        if not isinstance(content, str):
            raise ToolArgumentError("create text must be a string")
        _encode_text(content, "create")
        cancelled = threading.Event()
        try:
            result = await asyncio.to_thread(self._workspace.create_file, path, content, cancelled)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ToolResult(tool_call_id=call.id, content=result)


class WriteTool:
    """Creates, appends to, or overwrites a UTF-8 workspace file."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self.spec = ToolSpec(
            name="write",
            description=(
                "Create a UTF-8 file and any missing parent directories; "
                "append text to an existing "
                "file by default, or replace its contents with mode='overwrite'."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "minLength": 1,
                        "description": _PATH_DESCRIPTION,
                    },
                    "text": {"type": "string"},
                    "mode": {
                        "type": "string",
                        "enum": ["append", "overwrite"],
                        "default": "append",
                    },
                },
                "required": ["path", "text"],
                "additionalProperties": False,
            },
            reusable_approval_eligible=False,
        )

    async def invoke(self, call: ToolCall) -> ToolResult:
        args = checked_arguments(call, "path", "text", "mode")
        path, content, mode = args.get("path"), args.get("text"), args.get("mode", "append")
        if not isinstance(path, str) or not path:
            raise ToolArgumentError("write path must be a non-empty string")
        await asyncio.to_thread(self._workspace.check_mutation_path, path)
        if not isinstance(content, str):
            raise ToolArgumentError("write text must be a string")
        _encode_text(content, "write")
        if mode not in ("append", "overwrite"):
            raise ToolArgumentError("write mode must be 'append' or 'overwrite'")
        cancelled = threading.Event()
        try:
            result = await asyncio.to_thread(
                self._workspace.write_file, path, content, mode, cancelled
            )
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ToolResult(tool_call_id=call.id, content=result)
