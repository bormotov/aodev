"""Tests for the structured public snapshot and runtime disablement."""

from __future__ import annotations

from pathlib import Path

from aodev_core.domain import BackendConfig
from aodev_server.backends import apple_fm_factory
from aodev_server.managed_config import resolve_configuration
from aodev_server.system_config import (
    build_system_config,
    build_system_config_sources,
    collect_component_runtime,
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
    )
    sources = build_system_config_sources(resolved)
    kinds = [s.kind.value for s in sources.sources]
    assert kinds[0] == "defaults"
    assert kinds[-1] == "cli"
    # Managed file is reported (even though it does not exist yet).
    managed = next(s for s in sources.sources if s.kind.value == "managed")
    assert managed.used is False
    assert managed.location == str(resolved.managed_path)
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
