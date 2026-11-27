import os
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from aodev_server.config import ConfigError
from aodev_server.config_snapshot import capture_config_snapshot_from_text
from aodev_server.config_validation import ConfigOptionError, validate_file_options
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
    with pytest.raises(ConfigError, match=r"backends\.0\.enabled"):
        resolve_configuration(config_paths=[source], cwd=tmp_path)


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
    assert startup.get(*key) is False
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    store.patch(store.read()[0], {"memory": {"save_on_events": True}})
    assert startup.get(*key) is False
    assert resolve_configuration(data_dir=tmp_path, environ={}).get(*key) is True

    explicit = tmp_path / "override.toml"
    explicit.write_text("[memory]\nsave_on_events = false\n")
    assert (
        resolve_configuration(data_dir=tmp_path, config_paths=[explicit], environ={}).get(*key)
        is False
    )
    resolved = resolve_configuration(
        data_dir=tmp_path,
        config_paths=[explicit],
        environ={"AODEV_MEMORY_SAVE_ON_EVENTS": "true"},
    )
    assert resolved.get(*key) is True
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
