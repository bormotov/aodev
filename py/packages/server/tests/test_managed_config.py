import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from aodev_server.config import ConfigError
from aodev_server.config_snapshot import capture_config_snapshot_from_text
from aodev_server.managed_config import (
    render_managed_toml,
    replay_configuration_logs,
    resolve_and_save_configuration,
    resolve_configuration,
    save_managed_configuration,
    setup_resolved_logging,
)
from loguru import logger


def test_data_directory_precedence_and_default_database(tmp_path: Path) -> None:
    resolved = resolve_configuration(
        data_dir="cli-data",
        environ={"AODEV_DATA_DIR": "env-data"},
        cwd=tmp_path,
    )
    assert resolved.data_dir == tmp_path / "cli-data"
    assert resolved.managed_path == tmp_path / "cli-data" / "aodev.toml"
    assert resolved.default_db_path == tmp_path / "cli-data" / "aodev.db"
    assert "path" not in resolved.file_values["storage"]
    env_only = resolve_configuration(environ={"AODEV_DATA_DIR": "env-data"}, cwd=tmp_path)
    assert env_only.data_dir == tmp_path / "env-data"


def test_explicit_layers_environment_cli_and_provenance(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text("[server]\nhost='first'\nport=8100\n", encoding="utf-8")
    second.write_text("[server]\nhost='second'\n", encoding="utf-8")
    resolved = resolve_configuration(
        config_paths=[first, second],
        environ={"AODEV_SERVER_HOST": "environment"},
        cli={"server.port": 0},
        cwd=tmp_path,
    )
    assert resolved.get("server", "host") == "environment"
    assert resolved.get("server", "port") == 0
    assert resolved.source("server", "host") == "AODEV_SERVER_HOST"
    assert resolved.source("server", "port") == "--port"
    assert resolved.read_sources == (("explicit", str(first)), ("explicit", str(second)))
    assert resolved.file_values["server"]["host"] == "second"


def test_false_and_empty_values_override(tmp_path: Path) -> None:
    source = tmp_path / "empty.toml"
    source.write_text("[workspace]\nedit_enabled=true\n", encoding="utf-8")
    resolved = resolve_configuration(
        config_paths=[source],
        cli={"workspace.edit_enabled": False, "server.cors_origins": []},
        cwd=tmp_path,
    )
    assert resolved.get("workspace", "edit_enabled") is False
    assert resolved.get("server", "cors_origins") == []


def test_environment_values_are_converted_and_equal_values_keep_source(tmp_path: Path) -> None:
    resolved = resolve_configuration(
        environ={"AODEV_SERVER_PORT": "8000", "AODEV_WORKSPACE_EDIT_ENABLED": "false"},
        cwd=tmp_path,
    )
    assert resolved.get("server", "port") == 8000
    assert resolved.get("workspace", "edit_enabled") is False
    assert resolved.source("server", "port") == "AODEV_SERVER_PORT"
    assert resolved.source("workspace", "edit_enabled") == "AODEV_WORKSPACE_EDIT_ENABLED"


def test_invalid_file_errors_name_the_source(tmp_path: Path) -> None:
    source = tmp_path / "invalid.toml"
    source.write_text("[broken\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=str(source)):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_missing_explicit_file_errors_name_the_source(tmp_path: Path) -> None:
    source = tmp_path / "missing.toml"
    with pytest.raises(ConfigError, match=str(source)):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_backends_merge_by_id_and_partial_entries(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text(
        '[[backends]]\nid="local"\nkind="ollama"\nmodel="m1"\nbase_url="http://localhost"\n'
        '[[backends]]\nid="other"\nkind="stub"\n',
        encoding="utf-8",
    )
    second.write_text('[[backends]]\nid="local"\nmodel="m2"\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    backends = {entry["id"]: entry for entry in resolved.get("backends")}
    assert backends["local"] == {
        "id": "local",
        "kind": "ollama",
        "model": "m2",
        "base_url": "http://localhost",
        "connect_timeout": 5.0,
        "read_timeout": 300.0,
    }
    assert backends["other"] == {"id": "other", "kind": "stub"}
    assert resolved.source("backends", "local", "model") == str(second)


def test_backend_kind_change_discards_old_kind_options(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[[backends]]\nid="local"\nkind="ollama"\nmodel="m1"\n', encoding="utf-8")
    second.write_text('[[backends]]\nid="local"\nkind="stub"\n', encoding="utf-8")
    backends = {
        entry["id"]: entry
        for entry in resolve_configuration(config_paths=[first, second], cwd=tmp_path).get(
            "backends"
        )
    }
    assert backends["local"] == {"id": "local", "kind": "stub"}


def test_duplicate_backend_ids_in_one_source_are_rejected(tmp_path: Path) -> None:
    source = tmp_path / "dupes.toml"
    source.write_text(
        '[[backends]]\nid="same"\nkind="stub"\n[[backends]]\nid="same"\nkind="stub"\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="duplicate backend id"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_invalid_backend_values_and_unknown_kind_are_rejected(tmp_path: Path) -> None:
    source = tmp_path / "invalid-backend.toml"
    source.write_text('[[backends]]\nid="local"\nkind="stub"\nname=4\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="name"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    source.write_text('[[backends]]\nid="local"\nkind="unknown"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown kind"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_backend_secret_reference_is_validated_without_logging_value(tmp_path: Path) -> None:
    source = tmp_path / "secret.toml"
    source.write_text(
        '[[backends]]\nid="remote"\nkind="ollama"\nmodel="m"\n'
        'base_url="http://localhost:11434"\napi_key_env="SERVICE_KEY"\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="SERVICE_KEY"):
        resolve_configuration(config_paths=[source], environ={}, cwd=tmp_path)
    resolved = resolve_configuration(
        config_paths=[source], environ={"SERVICE_KEY": "secret-value"}, cwd=tmp_path
    )
    remote = next(item for item in resolved.get("backends") if item["id"] == "remote")
    assert remote["api_key_env"] == "SERVICE_KEY"


def test_configuration_logs_capture_order_changes_and_redact_credentials(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[server]\nhost="https://user:secret@host"\nport=8001\n', encoding="utf-8")
    second.write_text("[server]\nport=8001\n", encoding="utf-8")
    resolved = resolve_configuration(
        config_paths=[first, second], cli={"server.port": 8002}, cwd=tmp_path
    )
    logs: list[str] = []
    sink_id = logger.add(lambda message: logs.append(str(message)), level="INFO")
    try:
        replay_configuration_logs(resolved)
    finally:
        logger.remove(sink_id)
    joined = "".join(logs)
    assert joined.index(str(first)) < joined.index(str(second))
    assert "secret" not in joined
    assert "****@host" in joined
    assert "source=--port" in joined
    assert "old=8001 new=8002" in joined
    assert f"source={second}" not in joined
    assert capsys.readouterr().out == ""


def test_resolved_logging_uses_configured_level_and_never_writes_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logfile = tmp_path / "startup.log"
    resolved = resolve_configuration(
        cli={"logging.file": str(logfile), "logging.level": "WARNING"}, cwd=tmp_path
    )
    setup_resolved_logging(resolved)
    try:
        assert logfile.read_text(encoding="utf-8") == ""
        assert capsys.readouterr().out == ""
    finally:
        logger.remove()


def test_managed_toml_round_trips_file_values_and_omits_unset_values() -> None:
    data = {
        "server": {"host": "127.0.0.1", "port": 8000, "web_dir": None},
        "workspace": {"edit_enabled": False},
        "backends": [
            {
                "id": "external",
                "kind": "ollama",
                "base_url": "http://localhost:11434",
                "model": "chosen-model",
                "api_key_env": "SERVICE_KEY",
                "options": {"temperature": 0.2},
                "api_key": None,
            }
        ],
    }
    text = render_managed_toml(data)
    parsed = tomllib.loads(text)
    assert "rewritten automatically" in text
    assert parsed["server"] == {"host": "127.0.0.1", "port": 8000}
    assert parsed["workspace"]["edit_enabled"] is False
    assert parsed["backends"][0] == {
        "id": "external",
        "kind": "ollama",
        "base_url": "http://localhost:11434",
        "model": "chosen-model",
        "api_key_env": "SERVICE_KEY",
        "options": {"temperature": 0.2},
    }
    assert render_managed_toml(data) == text


def test_managed_toml_excludes_runtime_overrides_and_resolved_secrets(tmp_path: Path) -> None:
    source = tmp_path / "source.toml"
    source.write_text(
        "[server]\nport=8100\n"
        '[[backends]]\nid="remote"\nkind="ollama"\nmodel="m"\n'
        'base_url="http://localhost:11434"\napi_key_env="SERVICE_KEY"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(
        config_paths=[source],
        environ={"AODEV_SERVER_PORT": "8200", "SERVICE_KEY": "secret-value"},
        cli={"server.port": 8300},
        cwd=tmp_path,
    )
    saved = render_managed_toml(resolved.file_values)
    assert tomllib.loads(saved)["server"]["port"] == 8100
    assert "secret-value" not in saved
    assert "SERVICE_KEY" in saved
    assert resolved.get("server", "port") == 8300


def test_managed_save_first_write_noop_backup_and_no_save(tmp_path: Path) -> None:
    no_save_resolved = resolve_configuration(data_dir=tmp_path / "no-save", cwd=tmp_path)
    assert save_managed_configuration(no_save_resolved, no_save=True) is None
    assert not no_save_resolved.managed_path.exists()

    resolved = resolve_configuration(data_dir=tmp_path / "data", cwd=tmp_path)
    destination = resolved.managed_path
    assert save_managed_configuration(resolved) == destination
    initial = destination.read_bytes()
    assert list((tmp_path / "data").glob("aodev.toml.bak-*")) == []
    assert save_managed_configuration(resolved) == destination
    assert destination.read_bytes() == initial
    assert list((tmp_path / "data").glob("aodev.toml.bak-*")) == []
    assert save_managed_configuration(resolved, no_save=True) is None
    layer = tmp_path / "change.toml"
    layer.write_text("[server]\nport=8123\n", encoding="utf-8")
    changed = resolve_configuration(data_dir=tmp_path / "data", config_paths=[layer], cwd=tmp_path)
    save_managed_configuration(changed)
    backups = list((tmp_path / "data").glob("aodev.toml.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == initial


def test_managed_save_rejects_explicit_alias_without_touching_source(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    managed = data_dir / "aodev.toml"
    managed.parent.mkdir()
    managed.write_text("[server]\nport=8001\n", encoding="utf-8")
    original = managed.read_bytes()
    resolved = resolve_configuration(data_dir=data_dir, config_paths=[managed], cwd=tmp_path)
    with pytest.raises(ConfigError, match="aliases managed destination"):
        save_managed_configuration(resolved, explicit_paths=[managed])
    assert managed.read_bytes() == original
    assert list(data_dir.glob("*.bak-*")) == []


def test_managed_save_leaves_explicit_source_untouched(tmp_path: Path) -> None:
    source = tmp_path / "source.toml"
    source.write_text("[server]\nport=8126\n", encoding="utf-8")
    original = source.read_bytes()
    resolved = resolve_configuration(
        data_dir=tmp_path / "data", config_paths=[source], cwd=tmp_path
    )
    save_managed_configuration(resolved, explicit_paths=[source])
    assert source.read_bytes() == original


def test_managed_save_publication_failure_preserves_live_file(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    original = resolve_configuration(data_dir=data_dir, cwd=tmp_path)
    save_managed_configuration(original)
    old_bytes = original.managed_path.read_bytes()
    layer = tmp_path / "change.toml"
    layer.write_text("[server]\nport=8124\n", encoding="utf-8")
    changed = resolve_configuration(data_dir=data_dir, config_paths=[layer], cwd=tmp_path)
    import aodev_server.managed_config as managed_config

    real_replace = managed_config.os.replace
    calls = 0

    def fail_publication(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected publish failure")
        return real_replace(source, destination)

    monkeypatch.setattr(managed_config.os, "replace", fail_publication)
    with pytest.raises(ConfigError, match="injected publish failure"):
        save_managed_configuration(changed)
    assert original.managed_path.read_bytes() == old_bytes


def test_managed_save_backup_failure_preserves_live_file(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    original = resolve_configuration(data_dir=data_dir, cwd=tmp_path)
    save_managed_configuration(original)
    old_bytes = original.managed_path.read_bytes()
    layer = tmp_path / "change.toml"
    layer.write_text("[server]\nport=8127\n", encoding="utf-8")
    changed = resolve_configuration(data_dir=data_dir, config_paths=[layer], cwd=tmp_path)
    import aodev_server.managed_config as managed_config

    def fail_backup(_directory, _content):
        raise OSError("injected backup failure")

    monkeypatch.setattr(managed_config, "_stage_bytes", fail_backup)
    with pytest.raises(ConfigError, match="injected backup failure"):
        save_managed_configuration(changed)
    assert original.managed_path.read_bytes() == old_bytes


def test_managed_save_serializes_concurrent_layered_starts(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text("[server]\nhost='0.0.0.0'\n", encoding="utf-8")
    second.write_text("[server]\nport=8125\n", encoding="utf-8")

    def start(config: Path):
        return resolve_and_save_configuration(
            data_dir=data_dir, config_paths=[config], cwd=tmp_path
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(start, [first, second]))
    persisted = tomllib.loads((data_dir / "aodev.toml").read_text(encoding="utf-8"))
    assert persisted["server"]["host"] == "0.0.0.0"
    assert persisted["server"]["port"] == 8125


def test_managed_save_keeps_ten_prior_versions(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    save_managed_configuration(resolve_configuration(data_dir=data_dir, cwd=tmp_path))
    for port in range(8100, 8112):
        layer = tmp_path / "change.toml"
        layer.write_text(f"[server]\nport={port}\n", encoding="utf-8")
        changed = resolve_configuration(data_dir=data_dir, config_paths=[layer], cwd=tmp_path)
        save_managed_configuration(changed)
    assert len(list(data_dir.glob("aodev.toml.bak-*"))) == 10


def test_runtime_backend_readiness_does_not_change_saved_configuration(tmp_path: Path) -> None:
    from aodev_core.domain import BackendConfig
    from aodev_server.backends import apple_fm_factory

    source = tmp_path / "apple.toml"
    source.write_text(
        '[[backends]]\nid="apple-fm"\nkind="apple-fm"\nmodel="user-selected-model"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(
        data_dir=tmp_path / "data", config_paths=[source], cwd=tmp_path
    )
    runtime_backend = apple_fm_factory(
        BackendConfig(id="apple-fm", kind="apple-fm"), platform_eligible=False
    )
    assert not runtime_backend.check_startup_eligibility(platform_eligible=False).ok
    save_managed_configuration(resolved)
    apple_config = next(
        backend for backend in resolved.get("backends") if backend["kind"] == "apple-fm"
    )
    assert apple_config["model"] == "user-selected-model"
    restarted = resolve_configuration(data_dir=tmp_path / "data", cwd=tmp_path)
    apple_after_restart = next(
        backend for backend in restarted.get("backends") if backend["kind"] == "apple-fm"
    )
    assert apple_after_restart["model"] == "user-selected-model"
    assert "disabled_reason" not in (tmp_path / "data" / "aodev.toml").read_text(encoding="utf-8")


def test_inventory_snapshot_uses_last_captured_layer_without_rereading(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[server]\nhost="first.example"\n', encoding="utf-8")
    second.write_text('[server]\nport=8128\nsecret="do-not-show"\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    source, contents = resolved.file_snapshots[-1]
    second.write_text("[server]\nport=9999\n", encoding="utf-8")
    snapshot = capture_config_snapshot_from_text(source, contents)
    assert snapshot.source == "file"
    assert snapshot.file == str(second)
    assert "port = 8128" in snapshot.contents
    assert "do-not-show" not in snapshot.contents


def test_first_startup_does_not_snapshot_its_new_managed_file(tmp_path: Path) -> None:
    resolved = resolve_configuration(data_dir=tmp_path / "data", cwd=tmp_path)
    assert resolved.file_snapshots == ()
    save_managed_configuration(resolved)
    assert resolved.file_snapshots == ()
    restarted = resolve_configuration(data_dir=tmp_path / "data", cwd=tmp_path)
    assert restarted.file_snapshots[-1][0] == str(restarted.managed_path)
