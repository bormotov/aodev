import os
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier

import pytest
from aodev_core.paths import UserDirectories
from aodev_server.backends import default_registry
from aodev_server.config import ConfigError, load_backends_from_data
from aodev_server.config_snapshot import capture_config_snapshot_from_text
from aodev_server.config_validation import (
    ConfigOptionError,
    UnsupportedDiagnostic,
    supported_backend_kinds,
    validate_file_options,
)
from aodev_server.managed_config import (
    ManagedRevisionConflict,
    apply_managed_patch,
    render_managed_toml,
    replay_configuration_logs,
    resolve_and_save_configuration,
    resolve_configuration,
    resolve_managed_candidate,
    save_managed_configuration,
    setup_resolved_logging,
)
from aodev_server.managed_store import ManagedConfigurationStore
from aodev_server.system_config import build_system_config, project_pending_config
from loguru import logger


@pytest.fixture(autouse=True)
def _isolate_user_directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import aodev_server.managed_config as managed_config

    directories = UserDirectories(
        config=tmp_path / "user-config" / "aodev",
        data=tmp_path / "user-data" / "aodev",
        state=tmp_path / "user-state" / "aodev",
        logs=tmp_path / "user-state" / "aodev",
        cache=tmp_path / "user-cache" / "aodev",
    )
    directories.logs.mkdir(parents=True)
    monkeypatch.setattr(managed_config, "user_directories", lambda: directories)
    monkeypatch.setattr(managed_config, "DEFAULT_LOG_FILE", directories.logs / "aodev.log")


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
    assert env_only.managed_path == tmp_path / "env-data" / "aodev.toml"


def test_platform_config_and_data_directories_are_independent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import aodev_server.managed_config as managed_config

    directories = UserDirectories(
        config=tmp_path / "config" / "aodev",
        data=tmp_path / "share" / "aodev",
        state=tmp_path / "state" / "aodev",
        logs=tmp_path / "state" / "aodev",
        cache=tmp_path / "cache" / "aodev",
    )
    monkeypatch.setattr(managed_config, "user_directories", lambda: directories)

    first = resolve_configuration(environ={}, cwd=tmp_path / "one")
    second = resolve_configuration(environ={}, cwd=tmp_path / "two")

    assert first.data_dir == directories.data
    assert first.managed_path == directories.config / "aodev.toml"
    assert first.default_db_path == directories.data / "aodev.db"
    assert first.get("memory", "path") == str(directories.data / "memory.db")
    assert (first.managed_path, first.data_dir) == (second.managed_path, second.data_dir)


@pytest.mark.parametrize("value", ["-1", "1.5", "true"])
def test_memory_digest_budget_rejects_invalid_environment_values(
    tmp_path: Path, value: str
) -> None:
    with pytest.raises((ConfigOptionError, ConfigError)):
        resolve_configuration(environ={"AODEV_MEMORY_DIGEST_BUDGET_BYTES": value}, cwd=tmp_path)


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


def test_disk_skill_roots_layer_as_whole_absolute_path_arrays(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text(
        f'[disk_skills]\nworkspace_roots = ["{tmp_path / "workspace-a"}"]\n',
        encoding="utf-8",
    )
    second.write_text(
        f'[disk_skills]\nworkspace_roots = ["{tmp_path / "workspace-b"}"]\nproject_roots = []\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    assert resolved.get("disk_skills", "workspace_roots") == [str(tmp_path / "workspace-b")]
    assert resolved.get("disk_skills", "project_roots") == []
    assert resolved.source("disk_skills", "workspace_roots") == str(second)


def test_built_in_roots_default_is_application_relative(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import aodev_server.managed_config as managed_config

    root = Path(managed_config.__file__).resolve().with_name("built_in_skills")
    first = resolve_configuration(cwd=tmp_path, environ={})
    second = resolve_configuration(cwd=tmp_path / "elsewhere", environ={})
    assert first.get("disk_skills", "built_in_roots") == [str(root)]
    assert second.get("disk_skills", "built_in_roots") == [str(root)]
    assert "built_in_roots" not in first.file_values.get("disk_skills", {})
    save_managed_configuration(first)
    moved_server = tmp_path / "updated" / "aodev_server"
    monkeypatch.setattr(managed_config, "__file__", str(moved_server / "managed_config.py"))
    restarted = resolve_configuration(cwd=tmp_path, environ={})
    assert restarted.get("disk_skills", "built_in_roots") == [str(moved_server / "built_in_skills")]


def test_built_in_roots_override_preserves_order_and_accepts_empty(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    roots = [str(tmp_path / "z"), str(tmp_path / "a")]
    first.write_text(f"[disk_skills]\nbuilt_in_roots = {roots!r}\n", encoding="utf-8")
    second.write_text("[disk_skills]\nbuilt_in_roots = []\n", encoding="utf-8")
    configured = resolve_configuration(config_paths=[first], cwd=tmp_path, environ={})
    cleared = resolve_configuration(config_paths=[first, second], cwd=tmp_path, environ={})
    assert configured.get("disk_skills", "built_in_roots") == roots
    assert configured.source("disk_skills", "built_in_roots") == str(first)
    assert cleared.get("disk_skills", "built_in_roots") == []
    assert cleared.source("disk_skills", "built_in_roots") == str(second)


@pytest.mark.parametrize("field", ["project_roots", "built_in_roots"])
def test_disk_skill_roots_require_absolute_paths(tmp_path: Path, field: str) -> None:
    source = tmp_path / "relative.toml"
    source.write_text(f'[disk_skills]\n{field} = ["relative/project"]\n', encoding="utf-8")
    with pytest.raises(ConfigOptionError, match=rf"disk_skills\.{field}\.0.*absolute"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_built_in_roots_environment_override_is_validated(tmp_path: Path) -> None:
    name = "AODEV_DISK_SKILLS_BUILT_IN_ROOTS"
    resolved = resolve_configuration(cwd=tmp_path, environ={name: ""})
    assert resolved.get("disk_skills", "built_in_roots") == []
    with pytest.raises(ConfigOptionError, match=r"disk_skills\.built_in_roots\.0.*absolute"):
        resolve_configuration(cwd=tmp_path, environ={name: "relative"})


def test_missing_workspace_root_error_includes_value_and_recovery(tmp_path: Path) -> None:
    missing = tmp_path / "moved-workspace"
    with pytest.raises(ConfigOptionError) as error:
        validate_file_options({"workspace": {"root": str(missing)}})
    message = str(error.value)
    assert str(missing) in message
    assert "create it" in message
    assert "update [workspace].root" in message
    assert "remove that setting" in message


def test_workspace_write_features_reject_read_only_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setattr(
        "aodev_server.config_validation.os.access",
        lambda _path, mode: mode != (os.W_OK | os.X_OK),
    )
    with pytest.raises(ConfigOptionError) as error:
        validate_file_options({"workspace": {"root": str(root), "write_enabled": True}})
    assert str(root) in str(error.value)
    assert "not writable by the service account" in str(error.value)
    assert "workspace.write_enabled" in str(error.value)


@pytest.mark.parametrize("section,option", [("logging", "file"), ("storage", "path")])
def test_file_destination_errors_name_path_and_required_access(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    section: str,
    option: str,
) -> None:
    destination = tmp_path / "out" / "data.db"
    destination.parent.mkdir()
    destination.touch()
    monkeypatch.setattr("aodev_server.config_validation.os.access", lambda *_args: False)
    with pytest.raises(ConfigOptionError) as error:
        validate_file_options({section: {option: str(destination)}})
    assert str(destination) in str(error.value)
    assert "readable and writable" in str(error.value)


def test_log_destination_can_create_missing_platform_parent(tmp_path: Path) -> None:
    destination = tmp_path / "new" / "nested" / "aodev.log"

    validate_file_options({"logging": {"file": str(destination)}})

    assert not destination.parent.exists()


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


def test_backend_enabled_defaults_and_tracks_id_across_kind_changes(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[[backends]]\nid="local"\nkind="ollama"\nenabled=false\n', encoding="utf-8")
    second.write_text('[[backends]]\nid="local"\nkind="stub"\n', encoding="utf-8")

    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    local = next(item for item in resolved.get("backends") if item["id"] == "local")
    assert local["enabled"] is False
    assert resolved.source("backends", "local", "enabled") == str(first)

    second.write_text('[[backends]]\nid="local"\nkind="stub"\nenabled=true\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    local = next(item for item in resolved.get("backends") if item["id"] == "local")
    assert local["enabled"] is True
    assert resolved.source("backends", "local", "enabled") == str(second)


def test_backend_enabled_defaults_to_true_for_legacy_entries(tmp_path: Path) -> None:
    source = tmp_path / "legacy.toml"
    source.write_text('[[backends]]\nid="custom"\nkind="stub"\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[source], cwd=tmp_path)
    custom = next(item for item in resolved.get("backends") if item["id"] == "custom")
    assert custom.get("enabled", True) is True
    assert resolved.source("backends", "custom", "enabled") == "built-in default"


@pytest.mark.parametrize("value", ['"false"', "0", "1"])
def test_backend_enabled_requires_a_toml_boolean(tmp_path: Path, value: str) -> None:
    source = tmp_path / "invalid-enabled.toml"
    source.write_text(
        f'[[backends]]\nid="custom"\nkind="stub"\nenabled={value}\n', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match=r"backends\.custom\.enabled") as excinfo:
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    assert str(source) in str(excinfo.value)


def test_duplicate_backend_ids_in_one_source_are_rejected(tmp_path: Path) -> None:
    source = tmp_path / "dupes.toml"
    source.write_text(
        '[[backends]]\nid="same"\nkind="stub"\n[[backends]]\nid="same"\nkind="stub"\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="duplicate backend id"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_invalid_known_backend_value_is_rejected_with_source(tmp_path: Path) -> None:
    source = tmp_path / "invalid-backend.toml"
    source.write_text('[[backends]]\nid="local"\nkind="stub"\nname=4\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="name") as excinfo:
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    assert str(source) in str(excinfo.value)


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


def test_managed_patch_updates_backend_kind_and_preserves_legacy_keys(tmp_path: Path) -> None:
    startup = resolve_configuration(data_dir=tmp_path)
    managed = {
        "server": {"port": 8181, "private_extension": "keep this"},
        "backends": [
            {"id": "ollama-local", "kind": "ollama", "model": "old"},
            {"id": "stub", "name": "untouched"},
        ],
    }
    candidate = apply_managed_patch(
        startup,
        managed,
        {"server": {"port": None}, "backends": [{"id": "ollama-local", "kind": "stub"}]},
    )
    assert candidate == {
        "server": {"private_extension": "keep this"},
        "backends": [
            {"id": "ollama-local", "kind": "stub"},
            {"id": "stub", "name": "untouched"},
        ],
    }
    assert resolve_managed_candidate(startup, candidate)["server"]["port"] == 8000
    assert managed["server"]["port"] == 8181


def test_managed_patch_stages_and_removes_built_in_roots(tmp_path: Path) -> None:
    startup = resolve_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    revision, _ = store.read()
    roots = [str(tmp_path / "first"), str(tmp_path / "second")]
    for value in (roots, [], None):
        revision = store.patch(revision, {"disk_skills": {"built_in_roots": value}}).etag
        restarted = resolve_configuration(data_dir=tmp_path, environ={})
        expected = startup.get("disk_skills", "built_in_roots") if value is None else value
        assert restarted.get("disk_skills", "built_in_roots") == expected
        assert startup.get("disk_skills", "built_in_roots") != roots
    assert "built_in_roots" not in store.read()[1].get("disk_skills", {})


@pytest.mark.parametrize(
    ("patch", "field"),
    [
        ({"server": {"port": -1, "web_palette": "brown"}}, "server.port"),
        ({"server": {"private_extension": None}}, "server.private_extension"),
        ({"repetition_detection": {"repeat_count": 64}}, "repetition_detection.repeat_count"),
        (
            {"repetition_detection": {"min_fragment_length": True}},
            "repetition_detection.min_fragment_length",
        ),
        ({"disk_skills": {"built_in_roots": ["relative"]}}, "disk_skills.built_in_roots.0"),
        ({"backends": [{"id": "stub"}, {"id": "stub"}]}, "backends.stub.id"),
        ({"backends": [{"id": "custom", "kind": None}]}, "backends.custom.kind"),
        (
            {"backends": [{"id": "ollama-local", "read_timeout": 0}]},
            "backends.ollama-local.read_timeout",
        ),
    ],
)
def test_managed_patch_rejects_invalid_candidates(tmp_path: Path, patch: dict, field: str) -> None:
    startup = resolve_configuration(data_dir=tmp_path, cli={"server.port": 8111})
    managed = {"backends": [{"id": "custom", "kind": "stub", "name": "named"}]}
    with pytest.raises(ConfigError, match=field):
        resolve_managed_candidate(startup, apply_managed_patch(startup, managed, patch))
    assert managed == {"backends": [{"id": "custom", "kind": "stub", "name": "named"}]}


def test_managed_store_handles_missing_and_externally_replaced_files(tmp_path: Path) -> None:
    startup = resolve_configuration(data_dir=tmp_path)
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    missing, document = store.read()
    assert document == {}
    assert store.patch(missing, {}).etag == missing
    assert not startup.managed_path.exists()

    created = store.patch(missing, {"server": {"port": 8182}})
    assert created.etag != missing
    assert store.read()[0] == created.etag
    replacement = tmp_path / "replacement.toml"
    replacement.write_bytes(startup.managed_path.read_bytes())
    replacement.replace(startup.managed_path)
    with pytest.raises(ManagedRevisionConflict):
        store.patch(created.etag, {})
    current, _ = store.read()
    startup.managed_path.write_text("[invalid")
    with pytest.raises(ManagedRevisionConflict):
        store.patch(current, {})
    assert startup.managed_path.read_text() == "[invalid"


def test_managed_store_serializes_revisions_and_startup(tmp_path: Path) -> None:
    startup = resolve_and_save_configuration(data_dir=tmp_path)
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    config = tmp_path / "explicit.toml"
    config.write_text('[server]\nweb_palette = "sand"\n')
    gate = Barrier(3)

    def patch(port: int) -> bool:
        gate.wait()
        try:
            store.patch(tag, {"server": {"port": port}})
        except ManagedRevisionConflict:
            return False
        return True

    def start() -> None:
        gate.wait()
        resolve_and_save_configuration(data_dir=tmp_path, config_paths=[config])

    with ThreadPoolExecutor(max_workers=3) as workers:
        edits = [workers.submit(patch, port) for port in (8183, 8184)]
        restart = workers.submit(start)
        committed = [result.result() for result in edits]
        restart.result()
    assert sum(committed) <= 1
    assert store.read()[1]["server"]["web_palette"] == "sand"
    assert store.read()[1]["server"]["port"] == (
        8183 if committed[0] else 8184 if committed[1] else 8000
    )


@pytest.mark.parametrize("hard_link", [True, False])
def test_managed_store_rejects_new_explicit_alias(tmp_path: Path, hard_link: bool) -> None:
    config = tmp_path / "explicit.toml"
    config.write_text("[server]\nport = 8185\n")
    startup = resolve_and_save_configuration(data_dir=tmp_path, config_paths=[config])
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    config.unlink()
    if hard_link:
        config.hardlink_to(store.path)
    else:
        config.symlink_to(store.path)
    tag, _ = store.read()
    with pytest.raises(ConfigError, match="aliases managed destination"):
        store.patch(tag, {"server": {"port": 8186}})
    assert store.read()[0] == tag
    assert not list(tmp_path.glob("*.bak-*"))


def test_managed_store_cleans_up_failed_publication(tmp_path: Path, monkeypatch) -> None:
    from aodev_server import managed_config

    startup = resolve_and_save_configuration(data_dir=tmp_path)
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    real_replace = managed_config.os.replace

    def fail_replace(source: Path, destination: Path) -> None:
        if destination == store.path:
            raise OSError("injected publication failure")
        real_replace(source, destination)

    monkeypatch.setattr(managed_config.os, "replace", fail_replace)
    with pytest.raises(ConfigError, match="injected publication failure"):
        store.patch(tag, {"server": {"port": 8187}})
    assert store.read()[0] == tag
    assert not list(tmp_path.glob("*.bak-*"))
    assert not list(tmp_path.glob(".aodev-config-*"))


def test_managed_store_rotates_most_recent_ten_backups(tmp_path: Path) -> None:
    startup = resolve_and_save_configuration(data_dir=tmp_path)
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    for port in range(8100, 8112):
        result = store.patch(tag, {"server": {"port": port}})
        assert result.publication.backup == "created"
        tag = result.etag
    backups = sorted(tmp_path.glob("*.bak-*"))
    assert len(backups) == 10
    assert [tomllib.loads(backup.read_text())["server"]["port"] for backup in backups] == list(
        range(8101, 8111)
    )
    assert store.patch(tag, {"server": {"port": 8111}}).publication.outcome == "skipped"
    assert backups == sorted(tmp_path.glob("*.bak-*"))


def test_memory_save_default_precedence_and_restart(tmp_path: Path) -> None:
    key = ("memory", "save_on_events")
    startup = resolve_configuration(data_dir=tmp_path, environ={})
    assert startup.get(*key) is True
    assert startup.source(*key) == "built-in default"
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    store.patch(store.read()[0], {"memory": {"save_on_events": False}})
    assert startup.get(*key) is True
    restarted = resolve_configuration(data_dir=tmp_path, environ={})
    assert restarted.get(*key) is False
    assert restarted.source(*key) == str(tmp_path / "aodev.toml")

    explicit = tmp_path / "override.toml"
    explicit.write_text("[memory]\nsave_on_events = true\n")
    assert (
        resolve_configuration(data_dir=tmp_path, config_paths=[explicit], environ={}).get(*key)
        is True
    )
    resolved = resolve_configuration(
        data_dir=tmp_path,
        config_paths=[explicit],
        environ={"AODEV_MEMORY_SAVE_ON_EVENTS": "false"},
    )
    assert resolved.get(*key) is False
    assert resolved.source(*key) == "AODEV_MEMORY_SAVE_ON_EVENTS"
    with pytest.raises(ConfigError, match="AODEV_MEMORY_SAVE_ON_EVENTS"):
        resolve_configuration(data_dir=tmp_path, environ={"AODEV_MEMORY_SAVE_ON_EVENTS": "yes"})
    explicit.write_text("[memory]\nsave_on_events = 1\n")
    with pytest.raises(ConfigOptionError, match="memory.save_on_events"):
        resolve_configuration(data_dir=tmp_path, config_paths=[explicit], environ={})


def test_repetition_detection_defaults_precedence_and_validation(tmp_path: Path) -> None:
    minimum = ("repetition_detection", "min_fragment_length")
    count = ("repetition_detection", "repeat_count")

    # Built-in defaults match the detector's thresholds.
    startup = resolve_configuration(data_dir=tmp_path, environ={})
    assert startup.get(*minimum) == 128
    assert startup.get(*count) == 8
    assert startup.source(*minimum) == "built-in default"

    # A staged managed change applies at restart, not to the running startup.
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    store.patch(store.read()[0], {"repetition_detection": {"min_fragment_length": 256}})
    assert startup.get(*minimum) == 128
    restarted = resolve_configuration(data_dir=tmp_path, environ={})
    assert restarted.get(*minimum) == 256

    # Environment overrides the managed file under normal precedence.
    resolved = resolve_configuration(
        data_dir=tmp_path, environ={"AODEV_REPETITION_DETECTION_REPEAT_COUNT": "4"}
    )
    assert resolved.get(*count) == 4
    assert resolved.source(*count) == "AODEV_REPETITION_DETECTION_REPEAT_COUNT"

    # Strict validation rejects malformed and out-of-range values.
    with pytest.raises(ConfigError, match="AODEV_REPETITION_DETECTION_REPEAT_COUNT"):
        resolve_configuration(
            data_dir=tmp_path, environ={"AODEV_REPETITION_DETECTION_REPEAT_COUNT": "yes"}
        )
    explicit = tmp_path / "override.toml"
    for contents, field in (
        (
            "[repetition_detection]\nmin_fragment_length = true\n",
            "repetition_detection.min_fragment_length",
        ),
        (
            "[repetition_detection]\nmin_fragment_length = 0\n",
            "repetition_detection.min_fragment_length",
        ),
        ("[repetition_detection]\nrepeat_count = 64\n", "repetition_detection.repeat_count"),
        ("[repetition_detection]\nrepeat_count = 1.5\n", "repetition_detection.repeat_count"),
    ):
        explicit.write_text(contents)
        with pytest.raises(ConfigError, match=field):
            resolve_configuration(data_dir=tmp_path, config_paths=[explicit], environ={})


def test_managed_patch_stages_and_removes_repetition_thresholds(tmp_path: Path) -> None:
    startup = resolve_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    revision, _ = store.read()
    for value in (16, 32, None):
        revision = store.patch(revision, {"repetition_detection": {"repeat_count": value}}).etag
        restarted = resolve_configuration(data_dir=tmp_path, environ={})
        expected = 8 if value is None else value
        assert restarted.get("repetition_detection", "repeat_count") == expected
        assert startup.get("repetition_detection", "repeat_count") == 8
    assert "repeat_count" not in store.read()[1].get("repetition_detection", {})


# Opaque fixture content shared by the raw-preservation checks below: one entry
# with an unregistered kind, one known-kind entry with an unrecognized option,
# and unknown configuration outside the backend array. These mirror the managed
# file of the documented config-seed conformance fixture.
_OPAQUE_MANAGED_FIXTURE = """\
[future_section]
opaque_key = "opaque-section-value"

[server]
future_option = "opaque-server-value"

[[backends]]
id = "quantum-future"
kind = "quantum"
model = "q-1000"

[[backends]]
id = "ollama-future"
kind = "ollama"
base_url = "http://localhost:21434"
future_knob = "opaque-knob-value"
"""


def _assert_opaque_content_preserved(managed: Path) -> dict:
    saved = tomllib.loads(managed.read_text(encoding="utf-8"))
    entries = {entry["id"]: entry for entry in saved.get("backends", [])}
    assert entries["quantum-future"]["kind"] == "quantum"
    assert entries["quantum-future"]["model"] == "q-1000"
    assert entries["ollama-future"]["future_knob"] == "opaque-knob-value"
    assert entries["ollama-future"]["base_url"] == "http://localhost:21434"
    assert saved["future_section"] == {"opaque_key": "opaque-section-value"}
    assert saved["server"]["future_option"] == "opaque-server-value"
    return saved


def test_unsupported_backend_content_survives_startup_save(tmp_path: Path) -> None:
    """Regular startup saves retain unsupported entries and unknown keys raw."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(_OPAQUE_MANAGED_FIXTURE, encoding="utf-8")
    resolve_and_save_configuration(data_dir=tmp_path, environ={})
    _assert_opaque_content_preserved(managed)


def test_unrelated_managed_write_preserves_unsupported_content(tmp_path: Path) -> None:
    """A managed write to a supported option keeps opaque content raw."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(_OPAQUE_MANAGED_FIXTURE, encoding="utf-8")
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    revision, _ = store.read()
    result = store.patch(revision, {"server": {"web_palette": "brown"}})
    assert result.changes
    saved = _assert_opaque_content_preserved(managed)
    assert saved["server"]["web_palette"] == "brown"


def test_managed_read_tolerates_stored_unknown_data(tmp_path: Path) -> None:
    """Reads expose the raw stored document, opaque entries and keys included."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(_OPAQUE_MANAGED_FIXTURE, encoding="utf-8")
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, document = store.read()
    assert tag
    entries = {entry["id"]: entry for entry in document["backends"]}
    assert entries["quantum-future"] == {
        "id": "quantum-future",
        "kind": "quantum",
        "model": "q-1000",
    }
    assert entries["ollama-future"]["future_knob"] == "opaque-knob-value"
    assert document["future_section"] == {"opaque_key": "opaque-section-value"}
    assert document["server"]["future_option"] == "opaque-server-value"


@pytest.mark.parametrize(
    "edits",
    [
        {"backends": [{"id": "quantum-future", "model": "changed"}]},
        {"backends": [{"id": "quantum-future", "enabled": False}]},
        {"backends": [{"id": "ollama-future", "enabled": None}]},
        {"backends": [{"id": "ollama-future", "base_url": "http://elsewhere:11434"}]},
    ],
)
def test_patch_rejects_edits_targeting_inert_entries(tmp_path: Path, edits: dict) -> None:
    """Replace, enable, update or remove attempts on an inert entry all fail."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(_OPAQUE_MANAGED_FIXTURE, encoding="utf-8")
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    content = managed.read_bytes()
    backups = sorted(tmp_path.glob("aodev.toml.bak-*"))
    with pytest.raises(ConfigOptionError, match="unsupported backend entry") as excinfo:
        store.patch(tag, edits)
    assert "future" in excinfo.value.option
    # The rejected patch changes nothing on disk or in the revision.
    assert managed.read_bytes() == content
    assert store.read()[0] == tag
    assert sorted(tmp_path.glob("aodev.toml.bak-*")) == backups


@pytest.mark.parametrize(
    ("edits", "option"),
    [
        ({"backends": [{"id": "ollama-local", "n_ctx": 4096}]}, "backends.ollama-local.n_ctx"),
        ({"backends": [{"id": "ollama-local", "n_ctx": None}]}, "backends.ollama-local.n_ctx"),
        ({"backends": [{"id": "stub", "base_url": None}]}, "backends.stub.base_url"),
        ({"backends": [{"id": "apple-fm", "keep_alive": "5m"}]}, "backends.apple-fm.keep_alive"),
        ({"backends": [{"id": "llamacpp-local", "options": {"a": 1}}]}, "backends.llamacpp-local"),
    ],
)
def test_patch_strictly_validates_submitted_keys_by_kind(
    tmp_path: Path, edits: dict, option: str
) -> None:
    """Keys the effective kind does not accept fail, null removals included."""
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    content = startup.managed_path.read_bytes()
    with pytest.raises(ConfigError, match=option):
        store.patch(tag, edits)
    assert startup.managed_path.read_bytes() == content
    assert store.read()[0] == tag
    assert not list(tmp_path.glob("aodev.toml.bak-*"))


def test_patch_null_removal_of_a_kind_compatible_option_succeeds(tmp_path: Path) -> None:
    """A null removal the entry's kind accepts still drops the stored value."""
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    result = store.patch(tag, {"backends": [{"id": "llamacpp-local", "n_ctx": None}]})
    assert [change.path for change in result.changes] == [("backends", "llamacpp-local", "n_ctx")]
    stored = {entry["id"]: entry for entry in store.read()[1]["backends"]}
    assert "n_ctx" not in stored["llamacpp-local"]
    restarted = resolve_configuration(data_dir=tmp_path, environ={})
    entry = next(e for e in restarted.get("backends") if e["id"] == "llamacpp-local")
    # The managed value is gone; the code default wins again after restart.
    assert restarted.source("backends", "llamacpp-local", "n_ctx") == "built-in default"
    assert entry["n_ctx"] == 0


def test_rejected_and_noop_patches_preserve_file_revision_and_backups(tmp_path: Path) -> None:
    """Rejected and no-op writes leave the file, revision and backup set alone."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(_OPAQUE_MANAGED_FIXTURE, encoding="utf-8")
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    valid = store.patch(tag, {"server": {"web_palette": "sand"}})
    assert valid.publication.outcome == "committed"
    content = managed.read_bytes()
    backups = sorted(tmp_path.glob("aodev.toml.bak-*"))
    assert backups  # the valid patch rotated one prior version

    for rejected in (
        {"backends": [{"id": "quantum-future", "enabled": False}]},
        {"backends": [{"id": "ollama-local", "n_ctx": None}]},
        {"server": {"web_palette": "unknown-palette"}},
    ):
        with pytest.raises(ConfigError):
            store.patch(valid.etag, rejected)
        assert managed.read_bytes() == content
        assert store.read()[0] == valid.etag
        assert sorted(tmp_path.glob("aodev.toml.bak-*")) == backups
    _assert_opaque_content_preserved(managed)

    # A patch that changes nothing is reported as skipped with no new backup.
    noop = store.patch(valid.etag, {"server": {"web_palette": "sand"}})
    assert noop.etag == valid.etag
    assert noop.publication.outcome == "skipped"
    assert noop.changes == ()
    assert managed.read_bytes() == content
    assert sorted(tmp_path.glob("aodev.toml.bak-*")) == backups


# File classification: unsupported kinds and options stay inert with one safe
# warning per source entry, while shape, identity and recognized values keep
# failing startup with source-aware errors.


def test_unknown_kind_is_tolerated_and_inert(tmp_path: Path) -> None:
    """An unregistered kind stays inert and warns once for the kind."""
    source = tmp_path / "future.toml"
    source.write_text(
        '[[backends]]\nid="future"\nkind="quantum"\nmodel="q-1000"\n', encoding="utf-8"
    )
    resolved = resolve_configuration(config_paths=[source], cwd=tmp_path)
    assert "future" not in {entry["id"] for entry in resolved.get("backends")}
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["future"] == {"id": "future", "kind": "quantum", "model": "q-1000"}
    assert resolved.unsupported == (UnsupportedDiagnostic(str(source), "future", "quantum", True),)


def test_unknown_option_makes_entry_inert_with_one_warning_per_source(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text(
        '[[backends]]\nid="local"\nkind="stub"\nfuture_knob="hidden-1"\n', encoding="utf-8"
    )
    second.write_text('[[backends]]\nid="local"\nfuture_knob="hidden-2"\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    assert "local" not in {entry["id"] for entry in resolved.get("backends")}
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["local"]["future_knob"] == "hidden-2"  # later layer wins by precedence
    assert resolved.unsupported == (
        UnsupportedDiagnostic(str(first), "local", "future_knob", False),
        UnsupportedDiagnostic(str(second), "local", "future_knob", False),
    )


def test_unknown_data_is_tolerated_from_managed_and_explicit_sources(tmp_path: Path) -> None:
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        '[future_section]\nopaque_key = "from-managed"\n'
        '[[backends]]\nid="managed-future"\nkind="quantum"\nmodel="q-1000"\n',
        encoding="utf-8",
    )
    explicit = tmp_path / "explicit.toml"
    explicit.write_text(
        '[server]\nfuture_option = "from-explicit"\n'
        '[[backends]]\nid="explicit-future"\nkind="ollama"\nfuture_knob="knob"\n',
        encoding="utf-8",
    )
    resolved = resolve_and_save_configuration(
        data_dir=tmp_path, config_paths=[explicit], environ={}
    )
    ids = {entry["id"] for entry in resolved.get("backends")}
    assert "managed-future" not in ids
    assert "explicit-future" not in ids
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["managed-future"]["model"] == "q-1000"
    assert raw["explicit-future"]["future_knob"] == "knob"
    assert resolved.file_values["future_section"]["opaque_key"] == "from-managed"
    assert resolved.file_values["server"]["future_option"] == "from-explicit"
    assert resolved.unsupported == (
        UnsupportedDiagnostic(str(managed), "managed-future", "quantum", True),
        UnsupportedDiagnostic(str(explicit), "explicit-future", "future_knob", False),
    )


def test_partial_entries_classify_under_inherited_kind(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[[backends]]\nid="local"\nkind="quantum"\n', encoding="utf-8")
    second.write_text('[[backends]]\nid="local"\nmodel="m"\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    assert "local" not in {entry["id"] for entry in resolved.get("backends")}
    assert resolved.unsupported == (
        UnsupportedDiagnostic(str(first), "local", "quantum", True),
        UnsupportedDiagnostic(str(second), "local", "quantum", True),
    )


def test_kind_change_resets_recognized_settings_and_retains_unrecognized(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text(
        '[[backends]]\nid="local"\nkind="stub"\nname="label"\nthink=true\nfuture_knob="keep"\n',
        encoding="utf-8",
    )
    second.write_text('[[backends]]\nid="local"\nkind="ollama"\n', encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    entry = raw["local"]
    assert entry["kind"] == "ollama"
    assert "name" not in entry  # recognized for the previous kind: reset
    assert entry["think"] is True  # unrecognized before: retained
    assert entry["future_knob"] == "keep"
    assert "local" not in {item["id"] for item in resolved.get("backends")}  # still inert
    # Retained leaves keep their provenance from the layer that set them.
    assert resolved.source("backends", "local", "think") == str(first)
    assert resolved.source("backends", "local", "base_url") == "built-in default"


def test_kind_change_reclassifies_retained_values_under_the_new_kind(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text(
        '[[backends]]\nid="local"\nkind="stub"\nn_ctx=128\nstale="x"\nfuture_knob="keep"\n'
        '[[backends]]\nid="clean"\nkind="stub"\nn_ctx=256\n',
        encoding="utf-8",
    )
    second.write_text(
        '[[backends]]\nid="local"\nkind="llamacpp"\nfuture_knob="override"\n'
        '[[backends]]\nid="clean"\nkind="llamacpp"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[first, second], cwd=tmp_path)
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["local"]["n_ctx"] == 128  # retained and now recognized for llamacpp
    assert raw["local"]["stale"] == "x"
    assert raw["local"]["future_knob"] == "override"  # unless the later layer supplies it
    effective = {entry["id"]: entry for entry in resolved.get("backends")}
    assert effective["clean"]["n_ctx"] == 256  # recognized data survives the change
    assert resolved.source("backends", "clean", "n_ctx") == str(first)


def test_opaque_toml_values_are_tolerated_and_preserved(tmp_path: Path) -> None:
    source = tmp_path / "opaque.toml"
    source.write_text(
        '[[backends]]\nid="local"\nkind="stub"\n'
        "when = 2026-01-02T03:04:05Z\n"
        'table = { nested = "value" }\n'
        "list = [1, 2, 3]\n",
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[source], cwd=tmp_path)
    assert "local" not in {entry["id"] for entry in resolved.get("backends")}
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["local"]["when"] == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert raw["local"]["table"] == {"nested": "value"}
    assert raw["local"]["list"] == [1, 2, 3]
    assert [item.identifier for item in resolved.unsupported] == ["when", "table", "list"]


def test_malformed_identity_and_missing_kind_are_rejected(tmp_path: Path) -> None:
    source = tmp_path / "identity.toml"
    source.write_text('[[backends]]\nid="bad id!"\nkind="stub"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="malformed 'id'"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    source.write_text('[[backends]]\nkind="stub"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="non-empty string 'id'"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    source.write_text('[[backends]]\nid="fresh"\n', encoding="utf-8")
    with pytest.raises(ConfigOptionError, match="required option"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    source.write_text('[[backends]]\nid="local"\nkind=7\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid 'kind'"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


def test_recognized_values_and_credentials_checked_even_when_inert(tmp_path: Path) -> None:
    source = tmp_path / "mixed.toml"
    source.write_text(
        '[[backends]]\nid="local"\nkind="stub"\nname=4\nfuture_knob="x"\n', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="name") as excinfo:
        resolve_configuration(config_paths=[source], cwd=tmp_path)
    assert str(source) in str(excinfo.value)
    source.write_text(
        '[[backends]]\nid="remote"\nkind="ollama"\nfuture_knob="x"\napi_key_env="SERVICE_KEY"\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="SERVICE_KEY"):
        resolve_configuration(config_paths=[source], environ={}, cwd=tmp_path)


def test_inert_entries_are_omitted_from_effective_values_and_audit(tmp_path: Path) -> None:
    source = tmp_path / "mixed.toml"
    source.write_text(
        '[[backends]]\nid="local"\nkind="stub"\nfuture_knob="knob-secret"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[source], cwd=tmp_path)
    assert "local" not in {entry["id"] for entry in resolved.get("backends")}
    assert "local" in {entry["id"] for entry in resolved.file_values["backends"]}
    # Per-option provenance survives; audit changes carry no inert paths.
    assert resolved.source("backends", "local", "future_knob") == str(source)
    assert all(
        not (len(change.path) > 1 and change.path[:2] == ("backends", "local"))
        for change in resolved.changes
    )


def test_unsupported_warnings_replay_safe_and_mask_logs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "future.toml"
    source.write_text(
        '[future_section]\nopaque_key = "section-secret"\n'
        '[[backends]]\nid="future"\nkind="quantum"\nmodel="q-secret"\n'
        '[[backends]]\nid="local"\nkind="stub"\nfuture_knob="knob-secret"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[source], cwd=tmp_path)
    logs: list[str] = []
    sink_id = logger.add(lambda message: logs.append(str(message)), level="DEBUG")
    try:
        replay_configuration_logs(resolved)
    finally:
        logger.remove(sink_id)
    joined = "".join(logs)
    warnings = [line for line in logs if "config unsupported backend" in line]
    assert len(warnings) == 2  # one kind and one option, once per source entry
    kind_warning = next(line for line in warnings if 'kind="quantum"' in line)
    option_warning = next(line for line in warnings if 'option="future_knob"' in line)
    assert f"source={source}" in kind_warning
    assert 'id="future"' in kind_warning
    assert f"source={source}" in option_warning
    assert 'id="local"' in option_warning
    # Unsupported values stay out of the logs entirely.
    for secret in ("q-secret", "knob-secret", "section-secret"):
        assert secret not in joined
    assert capsys.readouterr().out == ""


# Startup seeding: regular writable startup appends one disabled entry for
# each registered kind the merged file layers do not represent, inside the
# existing managed lock, before validation and publication.


def _stored_backends(managed: Path) -> dict[str, dict]:
    saved = tomllib.loads(managed.read_text(encoding="utf-8"))
    return {entry["id"]: entry for entry in saved.get("backends", [])}


def test_startup_seeds_every_registered_kind(tmp_path: Path) -> None:
    """Every registered kind is represented after a saving startup; seeds are disabled."""
    baseline = resolve_configuration(data_dir=tmp_path, environ={})
    default_kinds = {entry["kind"] for entry in baseline.get("backends")}
    managed = tmp_path / "aodev.toml"
    assert not managed.exists()

    resolved = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    stored = _stored_backends(managed)
    seed_kinds = set(supported_backend_kinds()) - default_kinds
    for kind in supported_backend_kinds():
        matching = [entry for entry in stored.values() if entry["kind"] == kind]
        assert matching, f"no entry represents {kind!r}"
        if kind not in seed_kinds:
            continue
        # Deterministic seed: the kind string as id, disabled, kind defaults only.
        assert [entry["id"] for entry in matching] == [kind]
        assert matching[0]["enabled"] is False
        # Visible in this process's snapshot with default provenance on insertion.
        assert resolved.source("backends", kind, "enabled") == "built-in default"
        runtime = {entry["id"]: entry for entry in resolved.get("backends")}
        assert runtime[kind]["enabled"] is False
    # Seeds are appended in stable kind order.
    seed_ids = [entry["id"] for entry in stored.values() if entry["kind"] in seed_kinds]
    assert seed_ids == sorted(seed_ids)


def test_existing_and_inert_entries_suppress_seeds(tmp_path: Path) -> None:
    """Represented kinds count disabled and inert entries; unknown kinds seed nothing."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        '[[backends]]\nid = "refl-a"\nkind = "reflection"\nenabled = false\n'
        '[[backends]]\nid = "refl-inert"\nkind = "reflection"\nenabled = false\n'
        'future_knob = "opaque"\n'
        '[[backends]]\nid = "or-a"\nkind = "openrouter"\nenabled = false\n'
        '[[backends]]\nid = "future"\nkind = "quantum"\nmodel = "q-1000"\n',
        encoding="utf-8",
    )
    resolved = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    stored = _stored_backends(managed)
    assert set(stored) == {
        "stub",
        "ollama-local",
        "llamacpp-local",
        "apple-fm",
        "refl-a",
        "refl-inert",
        "or-a",
        "opencode",
        "future",
    }
    assert stored["refl-inert"]["future_knob"] == "opaque"
    runtime_ids = {entry["id"] for entry in resolved.get("backends")}
    # Inert entries still suppress a seed for their kind but stay out of runtime.
    assert "refl-inert" not in runtime_ids
    assert "refl-a" in runtime_ids


def test_seed_id_collision_is_deterministic_and_reused(tmp_path: Path) -> None:
    """An occupied preferred id is skipped; the next identical startup reuses the seed."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        '[[backends]]\nid = "openrouter"\nkind = "reflection"\nenabled = false\n'
        '[[backends]]\nid = "reflection"\nkind = "reflection"\nenabled = false\n',
        encoding="utf-8",
    )
    resolved = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    stored = _stored_backends(managed)
    assert stored["openrouter"]["kind"] == "reflection"  # occupant intact
    seed = stored.get("openrouter-2")
    assert seed is not None
    assert (seed["kind"], seed["enabled"]) == ("openrouter", False)
    assert resolved.source("backends", "openrouter-2", "enabled") == "built-in default"

    content = managed.read_bytes()
    backups = sorted(tmp_path.glob("aodev.toml.bak-*"))
    again = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    assert managed.read_bytes() == content
    assert sorted(tmp_path.glob("aodev.toml.bak-*")) == backups
    assert again.source("backends", "openrouter-2", "enabled") == str(managed)
    assert "openrouter-2" in {entry["id"] for entry in again.get("backends")}


def test_seeding_an_existing_managed_file_rotates_one_backup(tmp_path: Path) -> None:
    """Seeds use the normal atomic publication: one backup, none on an identical restart."""
    managed = tmp_path / "aodev.toml"
    managed.write_text('[server]\nweb_palette = "brown"\n', encoding="utf-8")
    resolve_and_save_configuration(data_dir=tmp_path, environ={})
    backups = sorted(tmp_path.glob("aodev.toml.bak-*"))
    assert len(backups) == 1
    previous = tomllib.loads(backups[0].read_text(encoding="utf-8"))
    assert previous == {"server": {"web_palette": "brown"}}  # pre-seed content
    stored = _stored_backends(managed)
    assert stored["openrouter"]["enabled"] is False

    content = managed.read_bytes()
    resolve_and_save_configuration(data_dir=tmp_path, environ={})
    assert managed.read_bytes() == content
    assert sorted(tmp_path.glob("aodev.toml.bak-*")) == backups


def test_restart_reports_seed_from_managed_without_new_write(tmp_path: Path) -> None:
    """After restart the seed reports managed provenance with no pending rows or write."""
    managed = tmp_path / "aodev.toml"
    resolve_and_save_configuration(data_dir=tmp_path, environ={})
    content = managed.read_bytes()
    backups = sorted(tmp_path.glob("aodev.toml.bak-*"))

    restarted = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    for kind in ("reflection", "openrouter"):
        assert restarted.source("backends", kind, "kind") == str(managed)
        assert restarted.source("backends", kind, "enabled") == str(managed)
    assert managed.read_bytes() == content
    assert sorted(tmp_path.glob("aodev.toml.bak-*")) == backups

    config = build_system_config(restarted)
    kind_row = next(
        option
        for option in config.options
        if option.backend_id == "openrouter" and option.key == ["kind"]
    )
    enabled_row = next(
        option
        for option in config.options
        if option.backend_id == "openrouter" and option.key == ["enabled"]
    )
    assert (kind_row.value, kind_row.source) == ("openrouter", "managed")
    assert (enabled_row.value, enabled_row.source) == (False, "managed")
    store = ManagedConfigurationStore(restarted, read_only=False, auth_enabled=True)
    _, document = store.read()
    pending = project_pending_config(config, restarted, document)
    for row in pending["options"]:
        if row.get("backend_id") in {"reflection", "openrouter"}:
            assert "pending_value" not in row


# 4.2: publication rules and the paths that must not seed.


def test_startup_publication_failure_leaves_the_file_intact(tmp_path: Path, monkeypatch) -> None:
    from aodev_server import managed_config

    managed = tmp_path / "aodev.toml"
    managed.write_text('[server]\nweb_palette = "brown"\n', encoding="utf-8")
    content = managed.read_bytes()
    real_replace = managed_config.os.replace

    def fail_replace(source, destination) -> None:
        if Path(destination) == managed:
            raise OSError("injected startup publication failure")
        real_replace(source, destination)

    monkeypatch.setattr(managed_config.os, "replace", fail_replace)
    with pytest.raises(ConfigError, match="injected startup publication failure"):
        resolve_and_save_configuration(data_dir=tmp_path, environ={})
    monkeypatch.undo()
    assert managed.read_bytes() == content
    assert not list(tmp_path.glob("aodev.toml.bak-*"))
    assert not list(tmp_path.glob(".aodev-config-*"))


def test_startup_saves_rotate_the_backup_set(tmp_path: Path) -> None:
    """Repeated saving startups keep the most recent ten previous versions."""
    extra = tmp_path / "extra.toml"
    for port in range(8100, 8112):
        extra.write_text(f"[server]\nport = {port}\n", encoding="utf-8")
        resolve_and_save_configuration(data_dir=tmp_path, config_paths=[extra], environ={})
    backups = sorted(tmp_path.glob("aodev.toml.bak-*"))
    assert len(backups) == 10
    ports = {
        tomllib.loads(backup.read_text(encoding="utf-8"))["server"]["port"] for backup in backups
    }
    assert ports == set(range(8101, 8111))


def test_no_save_startup_adds_no_seeds_or_managed_file(tmp_path: Path) -> None:
    captured: dict = {}
    resolved = resolve_and_save_configuration(
        data_dir=tmp_path,
        environ={},
        no_save=True,
        validate=lambda current: captured.update(resolved=current),
    )
    assert captured["resolved"] is resolved
    assert not (tmp_path / "aodev.toml").exists()
    assert not list(tmp_path.glob("aodev.toml.bak-*"))
    kinds = {entry["kind"] for entry in resolved.get("backends")}
    assert "reflection" not in kinds and "openrouter" not in kinds


def test_read_only_resolution_adds_no_seeds(tmp_path: Path) -> None:
    """Conformance startup and read-only CLI paths share the seeding-free resolver."""
    resolved = resolve_configuration(data_dir=tmp_path, environ={})
    kinds = {entry["kind"] for entry in resolved.get("backends")}
    assert "reflection" not in kinds and "openrouter" not in kinds
    assert not (tmp_path / "aodev.toml").exists()


def test_startup_initializes_no_provider_for_a_disabled_seed(tmp_path: Path) -> None:
    resolved = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    built: list[str] = []
    registry = default_registry()

    class RecordingRegistry:
        def build(self, config):
            built.append(config.id)
            return registry.build(config)

    loaded = load_backends_from_data(resolved.values, registry=RecordingRegistry())
    assert "reflection" not in built and "openrouter" not in built
    for seed in ("reflection", "openrouter"):
        backend = loaded.backends[seed]
        assert getattr(backend, "_disabled_reason", None), seed


def test_staged_enablement_of_a_seed_applies_after_restart(tmp_path: Path) -> None:
    managed = tmp_path / "aodev.toml"
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    runtime = {entry["id"]: entry for entry in startup.get("backends")}
    assert runtime["reflection"]["enabled"] is False
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    result = store.patch(
        tag,
        {"backends": [{"id": "reflection", "enabled": True, "api_key": "seed-stage-key"}]},
    )
    assert result.changes
    stored = _stored_backends(managed)
    assert stored["reflection"]["enabled"] is True
    assert stored["reflection"]["api_key"] == "seed-stage-key"
    # The running process keeps the disabled seed until restart.
    runtime = {entry["id"]: entry for entry in startup.get("backends")}
    assert runtime["reflection"]["enabled"] is False

    restarted = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    entry = {e["id"]: e for e in restarted.get("backends")}["reflection"]
    assert entry["enabled"] is True
    assert entry["api_key"] == "seed-stage-key"
    loaded = load_backends_from_data(restarted.values)
    backend = loaded.backends["reflection"]
    assert getattr(backend, "_disabled_reason", None) is None  # provider initialized


def test_removing_the_only_entry_of_a_seedable_kind_reseeds(tmp_path: Path) -> None:
    managed = tmp_path / "aodev.toml"
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, _ = store.read()
    removal = store.patch(
        tag,
        {
            "backends": [
                {
                    "id": "reflection",
                    "kind": None,
                    "enabled": None,
                    "model": None,
                    "connect_timeout": None,
                    "read_timeout": None,
                    "api_key": None,
                    "api_key_env": None,
                }
            ]
        },
    )
    assert removal.changes
    stored = _stored_backends(managed)
    assert "reflection" not in stored

    restarted = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    entry = {e["id"]: e for e in restarted.get("backends")}["reflection"]
    assert entry["enabled"] is False
    stored = _stored_backends(managed)
    assert (stored["reflection"]["kind"], stored["reflection"]["enabled"]) == (
        "reflection",
        False,
    )
