"""Tests for the structured public snapshot and runtime disablement."""

from __future__ import annotations

import json
from pathlib import Path

from aodev_core.domain import BackendConfig
from aodev_server.api.models.system_config import SystemConfig
from aodev_server.backends import apple_fm_factory
from aodev_server.managed_config import resolve_and_save_configuration, resolve_configuration
from aodev_server.managed_store import ManagedConfigurationStore
from aodev_server.system_config import (
    build_system_config,
    build_system_config_sources,
    collect_component_runtime,
    project_pending_config,
)


def _resolved(tmp_path: Path):
    return resolve_configuration(data_dir=tmp_path / "data", cwd=tmp_path)


def test_memory_path_uses_layered_configuration(tmp_path: Path) -> None:
    managed = tmp_path / "aodev.toml"
    explicit = tmp_path / "extra.toml"
    managed.write_text(f'[memory]\npath = "{tmp_path / "managed.db"}"\n')
    explicit.write_text(f'[memory]\npath = "{tmp_path / "explicit.db"}"\n')

    for files, env, filename, source in (
        ((), {}, "managed.db", "managed"),
        ((explicit,), {}, "explicit.db", f"config:{explicit}"),
        ((explicit,), {"AODEV_MEMORY_PATH": str(tmp_path / "env.db")}, "env.db", "env"),
    ):
        resolved = resolve_configuration(data_dir=tmp_path, config_paths=files, environ=env)
        option = next(
            o for o in build_system_config(resolved).options if o.key == ["memory", "path"]
        )
        assert (option.value, option.source) == (str(tmp_path / filename), source)
        assert not (tmp_path / filename).exists()


def test_memory_digest_budget_defaults_and_environment_source(tmp_path: Path) -> None:
    managed = tmp_path / "aodev.toml"
    managed.write_text("[memory]\ndigest_budget_bytes = 512\n", encoding="utf-8")
    for env, expected, source in (
        ({}, 512, "managed"),
        ({"AODEV_MEMORY_DIGEST_BUDGET_BYTES": "0"}, 0, "env"),
    ):
        resolved = resolve_configuration(data_dir=tmp_path, environ=env, cwd=tmp_path)
        option = next(
            o
            for o in build_system_config(resolved).options
            if o.key == ["memory", "digest_budget_bytes"]
        )
        assert (option.value, option.source) == (expected, source)

    managed.unlink()
    resolved = resolve_configuration(data_dir=tmp_path, environ={}, cwd=tmp_path)
    option = next(
        o
        for o in build_system_config(resolved).options
        if o.key == ["memory", "digest_budget_bytes"]
    )
    assert (option.value, option.source) == (2048, "default")


def test_memory_save_option_reports_default_true_and_environment_source(tmp_path: Path) -> None:
    resolved = resolve_configuration(data_dir=tmp_path, environ={})
    option = next(
        option
        for option in build_system_config(resolved).options
        if option.key == ["memory", "save_on_events"]
    )
    assert (option.value, option.source) == (True, "default")

    resolved = resolve_configuration(
        data_dir=tmp_path, environ={"AODEV_MEMORY_SAVE_ON_EVENTS": "false"}
    )
    option = next(
        option
        for option in build_system_config(resolved).options
        if option.key == ["memory", "save_on_events"]
    )
    assert (option.value, option.source) == (False, "env")


def test_repetition_detection_options_report_sources(tmp_path: Path) -> None:
    managed = tmp_path / "aodev.toml"
    managed.write_text("[repetition_detection]\nmin_fragment_length = 64\n", encoding="utf-8")
    for env, expected, source in (
        ({}, 64, "managed"),
        ({"AODEV_REPETITION_DETECTION_MIN_FRAGMENT_LENGTH": "192"}, 192, "env"),
    ):
        resolved = resolve_configuration(data_dir=tmp_path, environ=env, cwd=tmp_path)
        option = next(
            o
            for o in build_system_config(resolved).options
            if o.key == ["repetition_detection", "min_fragment_length"]
        )
        assert (option.value, option.source) == (expected, source)

    managed.unlink()
    resolved = resolve_configuration(data_dir=tmp_path, environ={}, cwd=tmp_path)
    options = {tuple(o.key): (o.value, o.source) for o in build_system_config(resolved).options}
    assert options[("repetition_detection", "min_fragment_length")] == (128, "default")
    assert options[("repetition_detection", "repeat_count")] == (8, "default")


def test_mcp_enabled_option_defaults_and_sources(tmp_path: Path) -> None:
    default = build_system_config(resolve_configuration(data_dir=tmp_path, cwd=tmp_path))
    option = next(o for o in default.options if o.key == ["server", "mcp_enabled"])
    assert (option.value, option.source) == (True, "default")

    managed = tmp_path / "aodev.toml"
    managed.write_text("[server]\nmcp_enabled = false\n", encoding="utf-8")
    from_managed = build_system_config(resolve_configuration(data_dir=tmp_path, cwd=tmp_path))
    option = next(o for o in from_managed.options if o.key == ["server", "mcp_enabled"])
    assert (option.value, option.source) == (False, "managed")

    from_env = build_system_config(
        resolve_configuration(
            data_dir=tmp_path, environ={"AODEV_MCP_ENABLED": "true"}, cwd=tmp_path
        )
    )
    option = next(o for o in from_env.options if o.key == ["server", "mcp_enabled"])
    assert (option.value, option.source) == (True, "env")


def test_forced_unsupported_platform_reports_disabled_component(tmp_path: Path) -> None:
    """A forced unsupported-platform outcome reports a disabled component."""
    backend = apple_fm_factory(
        BackendConfig(id="apple-fm", kind="apple-fm", params={"model": None}),
        platform_eligible=False,
    )
    components = collect_component_runtime({"apple-fm": backend})
    assert components is not None
    assert len(components) == 1
    component = components[0]
    assert component.backend_id == "apple-fm"
    assert component.state.value == "disabled"
    assert component.reason
    # The reason is the safe platform prerequisite, not arbitrary provider text.
    assert "macOS" in component.reason or "Apple Silicon" in component.reason


def test_disabled_component_options_and_sources_survive(tmp_path: Path) -> None:
    """Option values and sources remain unchanged by the runtime check."""
    first = tmp_path / "first.toml"
    first.write_text(
        "[server]\nport = 8100\n"
        '[[backends]]\nid = "apple-fm"\nkind = "apple-fm"\nmodel = "user-model"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[first], cli={"server.port": 8150}, cwd=tmp_path)
    backend = apple_fm_factory(
        BackendConfig(id="apple-fm", kind="apple-fm", params={"model": "user-model"}),
        platform_eligible=False,
    )
    components = collect_component_runtime({"apple-fm": backend})
    config = build_system_config(resolved, components=components)

    # The component runtime is reported as disabled.
    assert config.components is not None
    assert config.components[0].state.value == "disabled"

    # Option values and sources survive unchanged: port is CLI, model is config.
    options = {tuple(o.key): o for o in config.options}
    port_opt = options[("server", "port")]
    assert port_opt.value == 8150
    assert port_opt.source == "cli"
    model_opt = next(
        (o for o in config.options if o.backend_id == "apple-fm" and o.key == ["model"]),
        None,
    )
    assert model_opt is not None
    assert model_opt.value == "user-model"
    assert model_opt.source.startswith("config:")


def test_disk_skill_catalog_roots_appear_in_effective_configuration(tmp_path: Path) -> None:
    first = tmp_path / "disk-roots.toml"
    workspace_root = tmp_path / "workspace"
    project_root = tmp_path / "project"
    first.write_text(
        f'[disk_skills]\nworkspace_roots = ["{workspace_root}"]\n'
        f'project_roots = ["{project_root}"]\nbuilt_in_roots = []\n',
        encoding="utf-8",
    )
    config = build_system_config(resolve_configuration(config_paths=[first], cwd=tmp_path))
    options = {tuple(option.key): option for option in config.options}
    assert options[("disk_skills", "workspace_roots")].value == [str(workspace_root)]
    assert options[("disk_skills", "workspace_roots")].source.startswith("config:")
    assert options[("disk_skills", "project_roots")].value == [str(project_root)]
    assert options[("disk_skills", "built_in_roots")].value == []
    assert options[("disk_skills", "built_in_roots")].source.startswith("config:")


def test_sources_snapshot_is_ordered_and_complete(tmp_path: Path) -> None:
    """The sources snapshot lists defaults, managed, config, env and CLI in order."""
    first = tmp_path / "first.toml"
    first.write_text("[server]\nhost = 'first'\n", encoding="utf-8")
    resolved = resolve_configuration(
        config_paths=[first],
        environ={"AODEV_SERVER_HOST": "environment"},
        cli={"server.port": 8200},
        cwd=tmp_path,
        data_dir=tmp_path,
    )
    sources = build_system_config_sources(resolved)
    kinds = [s.kind.value for s in sources.sources]
    assert kinds[0] == "defaults"
    assert kinds[-1] == "cli"
    # Managed file is reported (even though it does not exist yet).
    managed = next(s for s in sources.sources if s.kind.value == "managed")
    assert managed.used is False
    assert managed.location == str(tmp_path / "aodev.toml")
    # The explicit file is read.
    config_entry = next(s for s in sources.sources if s.kind.value == "config")
    assert config_entry.used is True
    assert config_entry.location == str(first)
    # Env and CLI are used because they supply overrides.
    env_entry = next(s for s in sources.sources if s.kind.value == "env")
    assert env_entry.used is True
    cli_entry = next(s for s in sources.sources if s.kind.value == "cli")
    assert cli_entry.used is True


def test_build_system_config_masks_secrets(tmp_path: Path) -> None:
    """URL credentials are redacted and env reference names are preserved."""
    first = tmp_path / "first.toml"
    first.write_text(
        '[[backends]]\nid = "remote"\nkind = "ollama"\n'
        'base_url = "http://user:secret@host:11434"\n'
        'api_key_env = "SERVICE_KEY"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(
        config_paths=[first], environ={"SERVICE_KEY": "secret-value"}, cwd=tmp_path
    )
    config = build_system_config(resolved)
    options = {tuple(o.key): o for o in config.options if o.backend_id == "remote"}
    base_url = options[("base_url",)]
    assert "secret" not in str(base_url.value)
    assert "user" not in str(base_url.value)
    assert "host:11434" in str(base_url.value)
    assert "****@" in str(base_url.value)
    api_key_env = options[("api_key_env",)]
    assert api_key_env.value == "SERVICE_KEY"  # name preserved, not the secret


def test_build_system_config_includes_derived_db_path(tmp_path: Path) -> None:
    """The derived database path appears as a default option when unset."""
    resolved = _resolved(tmp_path)
    config = build_system_config(resolved)
    db_option = next((o for o in config.options if tuple(o.key) == ("storage", "path")), None)
    assert db_option is not None
    assert db_option.value == str(resolved.default_db_path)
    assert db_option.source == "default"


def test_build_system_config_includes_optional_values_and_runtime_defaults(tmp_path: Path) -> None:
    config = build_system_config(_resolved(tmp_path))
    options = {(option.backend_id, *option.key): option for option in config.options}
    for path, value in {
        (None, "workspace", "root"): None,
        (None, "server", "web_dir"): None,
        (None, "server", "allowed_hosts"): [],
        ("stub", "name"): "stub",
        ("ollama-local", "api_key_env"): None,
        ("ollama-local", "keep_alive"): None,
        ("ollama-local", "options"): {},
        ("ollama-local", "think"): None,
        ("llamacpp-local", "chat_format"): None,
    }.items():
        assert options[path].value == value
        assert options[path].source == "default"
    assert ("llamacpp-local", "api_key_env") not in options
    assert ("apple-fm", "options") not in options


def test_build_system_config_backend_key_paths(tmp_path: Path) -> None:
    """Backend options carry backend_id and TOML key paths without the prefix."""
    first = tmp_path / "first.toml"
    first.write_text(
        '[[backends]]\nid = "ollama-1"\nkind = "ollama"\nmodel = "m"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(config_paths=[first], cwd=tmp_path)
    config = build_system_config(resolved)
    model_opt = next(
        (o for o in config.options if o.backend_id == "ollama-1" and o.key == ["model"]),
        None,
    )
    assert model_opt is not None
    assert model_opt.value == "m"


def test_build_system_config_managed_path_and_option_sources(tmp_path: Path) -> None:
    """Managed path and per-option sources are reported consistently."""
    first = tmp_path / "first.toml"
    first.write_text("[server]\nhost = 'first'\n", encoding="utf-8")
    resolved = resolve_configuration(config_paths=[first], cli={"server.port": 8100}, cwd=tmp_path)
    config = build_system_config(resolved)
    assert config.managed_path == str(resolved.managed_path)
    options = {tuple(o.key): o for o in config.options}
    host_opt = options[("server", "host")]
    assert host_opt.source == f"config:{first}"
    port_opt = options[("server", "port")]
    assert port_opt.source == "cli"


def test_component_runtime_none_when_all_eligible(tmp_path: Path) -> None:
    """No components are reported when no backend is disabled."""
    from aodev_server.backends import default_registry

    registry = default_registry()
    stub = registry.build(BackendConfig(id="stub", kind="stub", params={}))
    components = collect_component_runtime({"stub": stub})
    assert components is None


# Unsupported content projection: unknown sections, unknown keys and inert
# backend entries never become option rows in effective or pending responses.

_OPAQUE_FILE = """\
[future_section]
opaque_key = "opaque-section-value"

[server]
port = 8123
future_option = "opaque-server-value"

[[backends]]
id = "quantum-future"
kind = "quantum"
model = "q-1000"

[[backends]]
id = "local"
kind = "stub"
future_knob = "opaque-knob-value"
"""


def _opaque_row_paths(rows: list[dict]) -> set[tuple]:
    return {(row.get("backend_id"), tuple(row["key"])) for row in rows}


def test_unknown_configuration_never_creates_an_option_row(tmp_path: Path) -> None:
    """Unknown sections, unknown keys and inert entries stay out of GET."""
    source = tmp_path / "future.toml"
    source.write_text(_OPAQUE_FILE, encoding="utf-8")
    resolved = resolve_configuration(config_paths=[source], cwd=tmp_path)
    config = build_system_config(resolved)
    paths = _opaque_row_paths([option.model_dump() for option in config.options])
    assert not any(key[:1] == ("future_section",) for _, key in paths)
    assert (None, ("server", "future_option")) not in paths
    assert all(backend_id not in {"quantum-future", "local"} for backend_id, _ in paths)
    # Supported options still report their winning sources.
    port = next(option for option in config.options if option.key == ["server", "port"])
    assert (port.value, port.source) == (8123, f"config:{source}")


def test_pending_projection_omits_opaque_managed_content(tmp_path: Path) -> None:
    """Pending rows cover supported staged changes only, and validate."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        '[server]\nweb_palette = "brown"\nfuture_option = "opaque-server-value"\n'
        '[future_section]\nopaque_key = "opaque-section-value"\n'
        '[[backends]]\nid = "quantum-future"\nkind = "quantum"\nmodel = "q-1000"\n'
        '[[backends]]\nid = "local"\nkind = "stub"\nfuture_knob = "opaque-knob-value"\n',
        encoding="utf-8",
    )
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    config = build_system_config(startup)
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    tag, document = store.read()

    pending = project_pending_config(config, startup, document)
    SystemConfig.model_validate(pending)  # the response schema still validates
    paths = _opaque_row_paths(pending["options"])
    assert not any(key[:1] == ("future_section",) for _, key in paths)
    assert (None, ("server", "future_option")) not in paths
    assert all(backend_id not in {"quantum-future", "local"} for backend_id, _ in paths)
    assert "opaque-knob-value" not in json.dumps(pending)

    # A supported staged entry becomes visible as a pending row.
    store.patch(tag, {"backends": [{"id": "staged", "kind": "ollama"}]})
    _, document = store.read()
    pending = project_pending_config(config, startup, document)
    staged = [row for row in pending["options"] if row.get("backend_id") == "staged"]
    assert [(row["key"], row["pending_value"]) for row in staged] == [(["kind"], "ollama")]
    SystemConfig.model_validate(pending)

    # Removing a supported managed value reports an explicit null.
    store.patch(store.read()[0], {"server": {"web_palette": None}})
    _, document = store.read()
    pending = project_pending_config(config, startup, document)
    palette = next(row for row in pending["options"] if row["key"] == ["server", "web_palette"])
    assert palette["value"] == "brown"
    assert palette["pending_value"] is None
    paths = _opaque_row_paths(pending["options"])
    assert all(backend_id not in {"quantum-future", "local"} for backend_id, _ in paths)


def test_pending_reports_on_disk_changes_with_provenance_and_masking(tmp_path: Path) -> None:
    """On-disk edits after startup surface as pending with source and masking."""
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        '[server]\nweb_palette = "brown"\n'
        '[[backends]]\nid = "remote"\nkind = "reflection"\napi_key = "private-startup"\n',
        encoding="utf-8",
    )
    startup = resolve_and_save_configuration(data_dir=tmp_path, environ={})
    config = build_system_config(startup)
    palette = next(o for o in config.options if o.key == ["server", "web_palette"])
    assert (palette.value, palette.source) == ("brown", "managed")
    stored_key = next(
        o for o in config.options if o.backend_id == "remote" and o.key == ["api_key"]
    )
    assert stored_key.value == "[redacted]"

    # The managed file changes after startup: one supported value, one secret,
    # plus opaque content that must not surface anywhere in the response.
    managed.write_text(
        '[server]\nweb_palette = "sand"\n'
        '[future_section]\nopaque_key = "opaque-section-value"\n'
        '[[backends]]\nid = "quantum-future"\nkind = "quantum"\nmodel = "q-1000"\n'
        '[[backends]]\nid = "remote"\nkind = "reflection"\napi_key = "private-second"\n',
        encoding="utf-8",
    )
    store = ManagedConfigurationStore(startup, read_only=False, auth_enabled=True)
    _, document = store.read()
    pending = project_pending_config(config, startup, document)
    SystemConfig.model_validate(pending)
    rows = _opaque_row_paths(pending["options"])
    palette_row = next(row for row in pending["options"] if row["key"] == ["server", "web_palette"])
    assert palette_row["value"] == "brown"
    assert palette_row["pending_value"] == "sand"
    assert palette_row["source"] == "managed"
    key_row = next(row for row in pending["options"] if row["key"] == ["api_key"])
    assert key_row["value"] == "[redacted]"
    assert key_row["pending_value"] == "[redacted]"
    payload = json.dumps(pending)
    assert "private-startup" not in payload and "private-second" not in payload
    assert "opaque-section-value" not in payload
    assert all(backend_id != "quantum-future" for backend_id, _ in rows)
