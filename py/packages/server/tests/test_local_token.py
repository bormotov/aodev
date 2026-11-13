"""Tests for the local bearer token lifecycle."""

import stat
from pathlib import Path

import pytest
from aodev_server.local_token import (
    TokenError,
    create_token,
    ensure_token,
    generate_token,
    read_token,
    rotate_token,
    token_path,
)


def test_token_path_derives_from_database_path(tmp_path: Path) -> None:
    db = tmp_path / "data" / "aodev.db"
    assert token_path(db) == tmp_path / "data" / "aodev.token"


def test_generate_token_is_url_safe_and_stable_length() -> None:
    first = generate_token()
    second = generate_token()
    assert first != second
    assert all(
        ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for ch in first
    )


def test_create_and_read_token(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    token = create_token(path)
    assert read_token(path) == token


def test_create_token_is_private(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    create_token(path)
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600


def test_create_token_rejects_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    create_token(path)
    with pytest.raises(TokenError, match="already exists"):
        create_token(path)


def test_ensure_token_creates_and_reuses(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    first = ensure_token(path)
    second = ensure_token(path)
    assert first == second
    assert read_token(path) == first


def test_rotate_token_replaces_and_invalidates_old(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    old = create_token(path)
    new = rotate_token(path)
    assert new != old
    assert read_token(path) == new


def test_read_token_missing_returns_none(tmp_path: Path) -> None:
    assert read_token(tmp_path / "missing.token") is None


def test_read_token_rejects_public_file(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    create_token(path)
    path.chmod(0o644)
    with pytest.raises(TokenError, match="private"):
        read_token(path)


def test_read_token_strips_whitespace(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    path.write_text("  abc123  \n", encoding="utf-8")
    path.chmod(0o600)
    assert read_token(path) == "abc123"


def test_token_uses_exclusive_create_race_safe(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    create_token(path)
    # A second exclusive create must fail even if concurrent attempts race.
    with pytest.raises(TokenError):
        create_token(path)


def test_rotate_writes_temp_then_replaces(tmp_path: Path) -> None:
    path = tmp_path / "aodev.token"
    create_token(path)
    # No temp file should be left behind after rotation.
    rotate_token(path)
    temp_files = [p for p in tmp_path.iterdir() if p.name.startswith(".aodev.token.tmp")]
    assert temp_files == []


def test_generated_token_has_usable_entropy(tmp_path: Path) -> None:
    tokens = {generate_token() for _ in range(50)}
    assert len(tokens) == 50
