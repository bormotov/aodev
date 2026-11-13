"""Local bearer token lifecycle for single-host deployments.

The token is persisted next to the session database (for example
``data/aodev.db`` yields ``data/aodev.token``) with mode ``0600`` so it is
unreadable by other users on the same machine. It is generated once on first
start and reused across restarts; :func:`rotate_token` replaces it.
"""

from __future__ import annotations

import os
import secrets
import stat
import tempfile
from pathlib import Path


class TokenError(Exception):
    """Raised when the local token cannot be read, created or rotated."""


def token_path(db_path: str | Path) -> Path:
    """Return the token path derived from the database path.

    The database's suffix is replaced with ``.token`` so the token lives next
    to the database and follows ``--db`` or ``[storage] path``.
    """
    return Path(db_path).with_suffix(".token")


def generate_token() -> str:
    """Generate a fresh URL-safe bearer token."""
    return secrets.token_urlsafe(32)


def read_token(path: str | Path) -> str | None:
    """Read a private regular token file, or return None if it is absent."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as handle:
            mode = os.fstat(handle.fileno()).st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise TokenError(f"token file must be a private regular file: {path}")
            token = handle.read(4097).strip()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError) as exc:
        raise TokenError(f"cannot read token file {path}") from exc
    if not token or len(token) > 4096:
        raise TokenError(f"invalid token file: {path}")
    return token


def _write_token(path: Path, *, replace: bool) -> str:
    token = generate_token()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=path.parent)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(token + "\n")
            if replace:
                os.replace(temporary, path)
            else:
                os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    except FileExistsError as exc:
        raise TokenError(f"token file already exists: {path}") from exc
    except OSError as exc:
        raise TokenError(f"cannot write token file {path}") from exc
    return token


def create_token(path: str | Path) -> str:
    """Publish a complete token without replacing an existing one."""
    return _write_token(Path(path), replace=False)


def rotate_token(path: str | Path) -> str:
    """Atomically replace the token file with a new private file."""
    return _write_token(Path(path), replace=True)


def ensure_token(path: str | Path) -> str:
    """Return the existing token or create it on first use."""
    existing = read_token(path)
    if existing is not None:
        return existing
    try:
        return create_token(path)
    except TokenError as exc:
        if isinstance(exc.__cause__, FileExistsError):
            existing = read_token(path)
            if existing is not None:
                return existing
        raise
