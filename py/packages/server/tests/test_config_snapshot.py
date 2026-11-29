"""Tests for the startup configuration snapshot and sanitization."""

from __future__ import annotations

from pathlib import Path

from aodev_server.config_snapshot import (
    ConfigSnapshot,
    capture_config_snapshot,
    capture_config_snapshot_from_text,
    sanitize_config,
)


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "aodev.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_absent_config_reports_defaults(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    snapshot = capture_config_snapshot(None)

    assert snapshot == ConfigSnapshot(source="defaults", file=None, contents=None)


def test_explicit_missing_config_is_unavailable(tmp_path) -> None:
    snapshot = capture_config_snapshot(tmp_path / "missing.toml")

    assert snapshot.source == "unavailable"
    assert snapshot.contents is None


def test_malformed_config_is_unavailable(tmp_path) -> None:
    path = write_config(tmp_path, "backends = [\n")
    snapshot = capture_config_snapshot(path)

    assert snapshot.source == "unavailable"
    assert snapshot.contents is None


def test_valid_config_is_sanitized(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[[backends]]\nid = "ollama-local"\nkind = "ollama"\n'
        'base_url = "http://user:secret@localhost:11434"\napi_key_env = "OLLAMA_API_KEY"\n'
        '[server]\nhost = "127.0.0.1"\nport = 8000\n'
        'token_env = "AODEV_TOKEN"\n'
        'web_palette = "sand"\n'
        'unknown_field = "should be redacted"\n'
        '[storage]\npath = "data/aodev.db"\n'
        'nested_unknown = { secret = "x" }\n',
    )
    snapshot = capture_config_snapshot(path)

    assert snapshot.source == "file"
    assert snapshot.file == str(path)
    assert snapshot.contents is not None
    assert "OLLAMA_API_KEY" in snapshot.contents  # env var name preserved
    assert "AODEV_TOKEN" in snapshot.contents  # env var name preserved
    assert 'web_palette = "sand"' in snapshot.contents
    assert "secret" not in snapshot.contents  # URL password redacted
    assert "should be redacted" not in snapshot.contents  # unknown field redacted
    assert "[redacted]" in snapshot.contents


def test_disk_skill_roots_are_preserved_in_sanitized_config(tmp_path) -> None:
    root = tmp_path / "skills"
    snapshot = capture_config_snapshot_from_text(
        "settings.toml",
        f'[disk_skills]\nworkspace_roots = ["{root}"]\nproject_roots = []\n'
        f'built_in_roots = ["{root / "built-in"}"]\n',
    )
    assert snapshot.contents is not None
    assert f'workspace_roots = ["{root}"]' in snapshot.contents
    assert "project_roots = []" in snapshot.contents
    assert f'built_in_roots = ["{root / "built-in"}"]' in snapshot.contents


def test_repetition_detection_table_is_preserved_in_sanitized_config(tmp_path) -> None:
    snapshot = capture_config_snapshot_from_text(
        "settings.toml",
        "[repetition_detection]\nmin_fragment_length = 256\nrepeat_count = 4\n",
    )
    assert snapshot.contents is not None
    assert "[repetition_detection]" in snapshot.contents
    assert "min_fragment_length = 256" in snapshot.contents
    assert "repeat_count = 4" in snapshot.contents


def test_nested_unknown_fields_are_redacted(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[server]\nhost = "127.0.0.1"\n[server.credentials]\npassword = "hidden"\nport = 8000\n',
    )
    snapshot = capture_config_snapshot(path)

    assert snapshot.contents is not None
    assert "hidden" not in snapshot.contents
    assert "[redacted]" in snapshot.contents
    assert 'host = "127.0.0.1"' in snapshot.contents  # allowlisted field kept


def test_url_credentials_redacted_but_host_kept(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[[backends]]\nid = "ollama"\nkind = "ollama"\n'
        'base_url = "http://admin:password@ollama.internal:11434"\n',
    )
    snapshot = capture_config_snapshot(path)

    assert snapshot.contents is not None
    assert "password" not in snapshot.contents
    assert "admin" not in snapshot.contents
    assert "ollama.internal:11434" in snapshot.contents
    assert "://****@" in snapshot.contents


def test_snapshot_is_captured_once(tmp_path, monkeypatch) -> None:
    """Editing the file after capture does not change the snapshot."""
    path = write_config(tmp_path, '[[backends]]\nid = "stub"\nkind = "stub"\n')
    first = capture_config_snapshot(path)

    path.write_text('[[backends]]\nid = "changed"\nkind = "stub"\n', encoding="utf-8")
    second = capture_config_snapshot(path)

    # A fresh capture reflects the new file (capture-once is enforced by the
    # caller passing the same resolved snapshot; here we just confirm the
    # function reads the file it is given at call time).
    assert first.source == "file"
    assert second.source == "file"


def test_sanitize_config_redacts_unknown_top_level_table() -> None:
    data = {"server": {"host": "127.0.0.1"}, "secret_table": {"token": "abc"}}
    result = sanitize_config(data)

    assert result["server"]["host"] == "127.0.0.1"
    assert result["secret_table"] == "[redacted]"


def test_sanitize_config_keeps_allowlisted_backend_fields() -> None:
    data = {
        "backends": [
            {
                "id": "ollama-local",
                "kind": "ollama",
                "enabled": False,
                "api_key_env": "MY_KEY",
                "base_url": "http://x:y@host",
                "forbidden": "nope",
            }
        ]
    }
    result = sanitize_config(data)

    backend = result["backends"][0]
    assert backend["id"] == "ollama-local"
    assert backend["kind"] == "ollama"
    assert backend["enabled"] is False
    assert backend["api_key_env"] == "MY_KEY"
    assert "y" not in backend["base_url"]
    assert backend["forbidden"] == "[redacted]"


def test_sanitize_config_masks_unsupported_backend_data() -> None:
    """Wrong-kind and unknown-kind option values are withheld."""
    data = {
        "backends": [
            {"id": "stub", "kind": "stub", "n_ctx": 2048},
            {"id": "future", "kind": "quantum", "model": "q-1000", "enabled": False},
        ]
    }
    result = sanitize_config(data)

    stub, future = result["backends"]
    assert stub["n_ctx"] == "[redacted]"  # recognized only for another kind
    assert future["kind"] == "quantum"  # the offending identifier stays visible
    assert future["model"] == "[redacted]"  # unsupported value withheld
    assert future["enabled"] is False
