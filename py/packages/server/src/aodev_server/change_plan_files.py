"""Contained, exclusive directory publication for approved change plans.

Directories are created strictly beneath a trusted root using descriptor-relative
traversal with symlink following disabled. Existing ancestors are reused only
when they are real directories; the final component is created exclusively, so
a concurrent creator wins and every other attempt reports a conflict. The root
identity is checked before and after publication so a replaced parent fails
closed instead of writing outside the reviewed root.
"""

from __future__ import annotations

import ctypes
import errno
import os
import secrets
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from aodev_core.change_plans import DirectoryIdentity


class DirectoryPublicationError(Exception):
    """A directory could not be published safely."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class DirectoryConflict(DirectoryPublicationError):
    """The final destination already exists."""


class UnsafeDirectory(DirectoryPublicationError):
    """A path component is unsafe or the trusted root changed."""


def _directory_flags() -> int:
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def directory_identity(path: Path) -> DirectoryIdentity | None:
    """Return ``path``'s identity when it is a real directory, else ``None``."""
    try:
        info = path.stat(follow_symlinks=False)
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        return None
    return DirectoryIdentity(info.st_dev, info.st_ino)


def require_root_identity(root: Path) -> DirectoryIdentity:
    """Return the identity of an existing, real root directory."""
    try:
        info = root.stat(follow_symlinks=False)
    except OSError as exc:
        raise UnsafeDirectory("trusted root is unavailable") from exc
    if not stat.S_ISDIR(info.st_mode):
        raise UnsafeDirectory("trusted root is not a directory")
    return DirectoryIdentity(info.st_dev, info.st_ino)


@contextmanager
def _publication_parent(
    root: Path, relative: str, expected_root: DirectoryIdentity, *, create: bool = True
) -> Iterator[tuple[int, str]]:
    parts = [part for part in relative.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise UnsafeDirectory("expected a contained relative directory")
    if require_root_identity(root) != expected_root:
        raise UnsafeDirectory("trusted root changed before publication")
    try:
        descriptor = os.open(root, _directory_flags())
    except OSError as exc:
        raise UnsafeDirectory("trusted root is unsafe") from exc
    try:
        root_info = os.fstat(descriptor)
        if DirectoryIdentity(root_info.st_dev, root_info.st_ino) != expected_root:
            raise UnsafeDirectory("opened root does not match the trusted directory")
        for part in parts[:-1]:
            try:
                next_descriptor = os.open(part, _directory_flags(), dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, dir_fd=descriptor)
                except FileExistsError:
                    pass
                except OSError as exc:
                    raise UnsafeDirectory("could not create a parent directory") from exc
                try:
                    next_descriptor = os.open(part, _directory_flags(), dir_fd=descriptor)
                except OSError as exc:
                    raise UnsafeDirectory("created parent is unsafe") from exc
            except OSError as exc:
                raise UnsafeDirectory("unsafe parent directory") from exc
            os.close(descriptor)
            descriptor = next_descriptor
        yield descriptor, parts[-1]
    finally:
        os.close(descriptor)
    if require_root_identity(root) != expected_root:
        raise UnsafeDirectory("trusted root changed during publication")


def directory_target_exists(root: Path, relative: str, *, expected_root: DirectoryIdentity) -> bool:
    """Inspect a destination entry without following links or creating parents."""
    try:
        with _publication_parent(root, relative, expected_root, create=False) as (descriptor, leaf):
            os.stat(leaf, dir_fd=descriptor, follow_symlinks=False)
    except FileNotFoundError:
        # A missing ancestor also means the destination does not exist.
        if require_root_identity(root) != expected_root:
            raise UnsafeDirectory("trusted root changed during inspection") from None
        return False
    return True


def _entry_identity(parent: int, name: str) -> DirectoryIdentity:
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISDIR(info.st_mode):
        raise UnsafeDirectory("directory publication entry is unsafe")
    return DirectoryIdentity(info.st_dev, info.st_ino)


def publish_directory(
    root: Path, relative: str, *, expected_root: DirectoryIdentity
) -> DirectoryIdentity:
    """Create the destination directory exclusively below the trusted root."""
    with _publication_parent(root, relative, expected_root) as (descriptor, leaf):
        try:
            os.mkdir(leaf, dir_fd=descriptor)
        except FileExistsError:
            raise DirectoryConflict("destination already exists") from None
        except OSError as exc:
            raise UnsafeDirectory("could not create the directory") from exc
        try:
            return _entry_identity(descriptor, leaf)
        except OSError as exc:
            raise UnsafeDirectory("could not read the created directory") from exc


def stage_directory(
    root: Path, relative: str, *, expected_root: DirectoryIdentity
) -> tuple[str, DirectoryIdentity]:
    """Prepare the inode beside its destination so its identity can be journaled first."""
    name = ".aodev-plan-" + secrets.token_hex(16)
    with _publication_parent(root, relative, expected_root) as (descriptor, _):
        os.mkdir(name, mode=0o777, dir_fd=descriptor)
        return name, _entry_identity(descriptor, name)


def _rename_exclusive(descriptor: int, source: str, destination: str) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename = getattr(libc, "renameatx_np", None)
        flag = 0x4  # RENAME_EXCL
    else:
        rename = getattr(libc, "renameat2", None)
        flag = 1  # RENAME_NOREPLACE
    if rename is None:
        raise UnsafeDirectory("exclusive directory publication is unavailable")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(descriptor, os.fsencode(source), descriptor, os.fsencode(destination), flag) == 0:
        return
    if ctypes.get_errno() in (errno.EEXIST, errno.ENOTEMPTY):
        raise DirectoryConflict("destination already exists")
    raise UnsafeDirectory("could not publish the staged directory")


def publish_staged_directory(
    root: Path,
    relative: str,
    *,
    expected_root: DirectoryIdentity,
    stage: str,
    identity: DirectoryIdentity,
) -> None:
    """Publish the exact journaled inode without replacing an existing entry."""
    if not stage.startswith(".aodev-plan-") or "/" in stage or stage == relative.rsplit("/", 1)[-1]:
        raise UnsafeDirectory("invalid staged directory")
    with _publication_parent(root, relative, expected_root, create=False) as (descriptor, leaf):
        if _entry_identity(descriptor, stage) != identity:
            raise UnsafeDirectory("staged directory changed before publication")
        _rename_exclusive(descriptor, stage, leaf)
        if _entry_identity(descriptor, leaf) != identity:
            raise UnsafeDirectory("published directory changed identity")


def discard_staged_directory(
    root: Path,
    relative: str,
    *,
    expected_root: DirectoryIdentity,
    stage: str,
    identity: DirectoryIdentity,
) -> None:
    """Best-effort cleanup of a stage, preserving any replaced entry."""
    if not stage.startswith(".aodev-plan-") or "/" in stage or stage == relative.rsplit("/", 1)[-1]:
        return
    try:
        with _publication_parent(root, relative, expected_root, create=False) as (descriptor, _):
            if _entry_identity(descriptor, stage) == identity:
                os.rmdir(stage, dir_fd=descriptor)
    except (OSError, DirectoryPublicationError):
        pass
