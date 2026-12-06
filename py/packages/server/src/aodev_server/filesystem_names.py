"""Filename and path constraints for the Python server's POSIX filesystem calls."""

from __future__ import annotations

import errno
import os
from typing import Literal

from aodev_core.errors import ToolArgumentError

type PathField = Literal["path", "cwd", "directory"]
type NameTarget = Literal["filename", "directory name", "path"]
type NameViolation = Literal["empty", "nul", "separator", "encoding", "too_long"]

_NAME_REASONS: dict[NameViolation, str] = {
    "empty": "the name is empty",
    "nul": "NUL is not allowed",
    "separator": "a directory separator is not allowed in a name",
    "encoding": "the value cannot be represented in the filesystem encoding",
    "too_long": "the value exceeds the filesystem length limit",
}


class FilesystemNameError(ToolArgumentError):
    """A filename or path violation without the rejected value in the diagnostic."""

    def __init__(
        self,
        field: PathField,
        target: NameTarget,
        violation: NameViolation,
        *,
        limit: int | None = None,
    ) -> None:
        self.field = field
        self.target = target
        self.violation = violation
        self.limit = limit
        reason = _NAME_REASONS[violation]
        if limit is not None:
            reason += f" of {limit} bytes"
        super().__init__(f"Invalid {target} in {field}: {reason}.")


def _filesystem_limit(
    directory: int | str,
    setting: Literal["PC_NAME_MAX", "PC_PATH_MAX"],
) -> int | None:
    """Read a limit for this directory, if the filesystem supplies one."""
    try:
        if isinstance(directory, int):
            limit = os.fpathconf(directory, setting)
        else:
            limit = os.pathconf(directory, setting)
    except ValueError:
        return None
    except OSError as exc:
        if exc.errno in {errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP}:
            return None
        raise
    return limit if limit >= 0 else None


def _encoded_length(value: str, field: PathField, target: NameTarget) -> int:
    try:
        return len(os.fsencode(value))
    except UnicodeEncodeError:
        raise FilesystemNameError(field, target, "encoding") from None


def validate_name(
    name: str,
    parent_fd: int | None,
    *,
    field: PathField,
    target: Literal["filename", "directory name"],
) -> None:
    """Check a single parsed component against its parent's filesystem.

    When ``parent_fd`` is ``None`` the structural checks still run, but the
    per-directory length limit is deferred to the operation that can open the
    destination.
    """
    if not name:
        raise FilesystemNameError(field, target, "empty")
    if "\0" in name:
        raise FilesystemNameError(field, target, "nul")
    if os.sep in name:
        raise FilesystemNameError(field, target, "separator")

    length = _encoded_length(name, field, target)
    if parent_fd is not None:
        limit = _filesystem_limit(parent_fd, "PC_NAME_MAX")
        if limit is not None and length > limit:
            raise FilesystemNameError(field, target, "too_long", limit=limit)


def validate_full_path(path: str, directory: int | str, *, field: PathField) -> None:
    """Check the actual path passed to a POSIX call that takes a full path."""
    if "\0" in path:
        raise FilesystemNameError(field, "path", "nul")
    length = _encoded_length(path, field, "path") + 1  # Include the POSIX terminator.
    limit = _filesystem_limit(directory, "PC_PATH_MAX")
    if limit is not None and length > limit:
        raise FilesystemNameError(field, "path", "too_long", limit=limit)


def classify_name_error(
    error: OSError,
    *,
    field: PathField,
    target: NameTarget,
    limit: int | None = None,
) -> FilesystemNameError | None:
    """Classify a pathname operation's error using the kind of operand it took.

    Supply a limit only when it is known to apply to that operand. The
    native exception can contain the raw path and is never used as the message.
    """
    if error.errno == errno.ENAMETOOLONG:
        return FilesystemNameError(field, target, "too_long", limit=limit)
    if error.errno == errno.EILSEQ:
        return FilesystemNameError(field, target, "encoding")
    return None
