"""Contained, exclusive directory publication for approved change plans.

Directories are created strictly beneath a trusted root using descriptor-relative
traversal with symlink following disabled. Existing ancestors are reused only
when they are real directories; the final component is created exclusively, so
a concurrent creator wins and every other attempt reports a conflict. The root
identity is checked before and after publication so a replaced parent fails
closed instead of writing outside the reviewed root.
"""

from __future__ import annotations

import os
import stat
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


def publish_directory(
    root: Path, relative: str, *, expected_root: DirectoryIdentity
) -> DirectoryIdentity:
    """Create the leaf of ``relative`` exclusively below ``root``.

    Raises :class:`DirectoryConflict` when the leaf already exists and
    :class:`UnsafeDirectory` when a component is unsafe or the root changed.
    """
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
        for part in parts[:-1]:
            try:
                next_descriptor = os.open(part, _directory_flags(), dir_fd=descriptor)
            except FileNotFoundError:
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
        leaf = parts[-1]
        try:
            os.mkdir(leaf, dir_fd=descriptor)
        except FileExistsError:
            raise DirectoryConflict("destination already exists") from None
        except OSError as exc:
            raise UnsafeDirectory("could not create the directory") from exc
        try:
            info = os.stat(leaf, dir_fd=descriptor, follow_symlinks=False)
        except OSError as exc:
            raise UnsafeDirectory("could not read the created directory") from exc
        if not stat.S_ISDIR(info.st_mode):
            raise UnsafeDirectory("created destination is not a directory")
        identity = DirectoryIdentity(info.st_dev, info.st_ino)
    finally:
        os.close(descriptor)
    if require_root_identity(root) != expected_root:
        raise UnsafeDirectory("trusted root changed during publication")
    return identity
