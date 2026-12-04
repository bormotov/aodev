import tomllib
from pathlib import Path

import pytest
from aodev_core.domain import BackendConfig
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_inference import StubInferenceBackend
from aodev_inference.apple_fm import AppleFmBackend
from aodev_inference.llamacpp import LlamaCppBackend
from aodev_inference.ollama import OllamaBackend
from aodev_server.backends import (
    BackendRegistry,
    default_registry,
    llamacpp_factory,
    ollama_factory,
)
from aodev_server.composition import backend_model_bindings
from aodev_server.config import (
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    ConfigError,
    load_backends,
    load_backends_from_data,
    load_server_settings,
    load_workspace_edit_enabled,
    load_workspace_exec_enabled,
    load_workspace_root,
    load_workspace_write_enabled,
    resolve_config_path,
    validate_bind_address,
)


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "aodev.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_web_dir_precedence_and_invalid_directory(tmp_path, monkeypatch) -> None:
    configured = tmp_path / "configured"
    environment = tmp_path / "environment"
    option = tmp_path / "option"
    for path in (configured, environment, option):
        path.mkdir()
    monkeypatch.delenv("AODEV_SERVER_WEB_DIR", raising=False)
    assert load_server_settings({}).web_dir is None
    assert load_server_settings({"server": {"web_dir": str(configured)}}).web_dir == str(configured)
    monkeypatch.setenv("AODEV_SERVER_WEB_DIR", str(environment))
    assert load_server_settings({"server": {"web_dir": str(configured)}}).web_dir == str(
        environment
    )
    assert load_server_settings({}, web_dir=str(option)).web_dir == str(option)
    with pytest.raises(ConfigError):
        load_server_settings({}, web_dir=str(tmp_path / "missing"))


def test_web_palette_default_supported_values_and_validation(monkeypatch) -> None:
    assert load_server_settings({}).web_palette == "blue"
    for palette in ("blue", "brown", "sand"):
        assert load_server_settings({"server": {"web_palette": palette}}).web_palette == palette
    with pytest.raises(ConfigError, match="server.web_palette"):
        load_server_settings({"server": {"web_palette": "purple"}})

    monkeypatch.setenv("AODEV_SERVER_WEB_PALETTE", "brown")
    assert load_server_settings({"server": {"web_palette": "sand"}}).web_palette == "brown"
    assert (
        load_server_settings({"server": {"web_palette": "sand"}}, web_palette="blue").web_palette
        == "blue"
    )


def test_option_beats_environment_and_default(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_CONFIG", str(tmp_path / "env.toml"))
    option = tmp_path / "option.toml"

    assert resolve_config_path(option) == option


def test_environment_beats_default(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_CONFIG", str(tmp_path / "env.toml"))
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, "")

    assert resolve_config_path(None) is None


def test_working_directory_config_is_not_discovered_implicitly(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, "")

    assert resolve_config_path(None) is None


def test_missing_default_path_returns_none(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    assert resolve_config_path(None) is None


def test_explicit_backend_enabled_defaults_and_is_not_a_provider_parameter(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[[backends]]\nid="custom"\nkind="stub"\nenabled=false\n',
    )
    backend = load_backends(path).list()[0]
    assert backend.enabled is False
    assert backend.params == {}


def test_explicit_backend_enabled_defaults_true(tmp_path) -> None:
    path = write_config(tmp_path, '[[backends]]\nid="custom"\nkind="stub"\n')
    assert load_backends(path).list()[0].enabled is True


def test_explicit_backend_enabled_rejects_non_boolean(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[[backends]]\nid="custom"\nkind="stub"\nenabled="false"\n',
    )
    with pytest.raises(ConfigError, match=r"backends\.custom\.enabled"):
        load_backends(path)


@pytest.mark.asyncio
async def test_disabled_backend_skips_factory_and_stays_addressable() -> None:
    calls = []
    registry = BackendRegistry()

    def factory(config):
        calls.append(config.id)
        return StubInferenceBackend(config.id)

    registry.register("stub", factory)
    loaded = load_backends_from_data(
        {
            "backends": [
                {"id": "disabled", "kind": "stub", "enabled": False},
                {"id": "active", "kind": "stub", "enabled": True},
            ]
        },
        registry=registry,
    )

    assert calls == ["active"]
    assert [config.id for config in loaded.list()] == ["disabled", "active"]
    disabled = loaded.select("disabled")
    status = await disabled.check(load=True)
    assert status.ok is False
    assert status.detail == "backend disabled by configuration"
    with pytest.raises(BackendError) as excinfo:
        async for _chunk in disabled.stream(None):  # type: ignore[arg-type]
            pass
    assert excinfo.value.kind is BackendErrorKind.UNAVAILABLE


def test_enabled_apple_backend_keeps_prerequisite_reason_separate(monkeypatch) -> None:
    from aodev_server import backends as backend_module
    from aodev_server.system_config import collect_component_runtime

    calls = []

    def unavailable_apple(config):
        calls.append(config.id)
        backend = StubInferenceBackend(config.id)
        backend._disabled_reason = "Apple Foundation Models requires macOS on Apple Silicon"
        return backend

    monkeypatch.setattr(backend_module, "apple_fm_factory", unavailable_apple)
    loaded = load_backends_from_data(
        {"backends": [{"id": "apple-fm", "kind": "apple-fm", "enabled": True}]}
    )
    assert loaded.configs[0].enabled is True
    component = collect_component_runtime(loaded.backends)[0]
    assert component.backend_id == "apple-fm"
    assert component.state.value == "disabled"
    assert component.reason.startswith("Apple Foundation Models requires")
    assert calls == ["apple-fm"]

    disabled = load_backends_from_data(
        {"backends": [{"id": "apple-off", "kind": "apple-fm", "enabled": False}]}
    )
    assert disabled.configs[0].enabled is False
    assert calls == ["apple-fm"]


def test_missing_default_file_lists_all_builtin_backends(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    loaded = load_backends()

    assert [config.id for config in loaded.list()] == [
        "stub",
        "ollama-local",
        "llamacpp-local",
        "apple-fm",
    ]
    assert [config.kind for config in loaded.list()] == ["stub", "ollama", "llamacpp", "apple-fm"]
    assert isinstance(loaded.select("stub"), StubInferenceBackend)
    assert isinstance(loaded.select("ollama-local"), OllamaBackend)
    assert isinstance(loaded.select("llamacpp-local"), LlamaCppBackend)
    assert isinstance(loaded.select("apple-fm"), AppleFmBackend)


def test_explicit_missing_path_is_an_error(tmp_path) -> None:
    missing = tmp_path / "missing.toml"

    with pytest.raises(ConfigError) as excinfo:
        load_backends(missing)

    assert str(missing) in str(excinfo.value)


def test_aodev_config_environment_variable_is_ignored(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_CONFIG", str(tmp_path / "missing.toml"))
    monkeypatch.chdir(tmp_path)

    loaded = load_backends()
    assert loaded.select("stub") is not None


def test_malformed_toml_names_the_file(tmp_path) -> None:
    path = write_config(tmp_path, "backends = [\n")

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert str(path) in str(excinfo.value)


def test_missing_backends_is_an_error(tmp_path) -> None:
    path = write_config(tmp_path, "")

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "backends" in str(excinfo.value)


def test_empty_backends_is_an_error(tmp_path) -> None:
    path = write_config(tmp_path, "backends = []\n")

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "no backends" in str(excinfo.value)


def test_backends_must_be_a_list(tmp_path) -> None:
    path = write_config(tmp_path, "[backends]\n")

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "array of tables" in str(excinfo.value)


def test_backend_entry_must_be_a_table(tmp_path) -> None:
    path = write_config(tmp_path, "backends = [1]\n")

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "must be a table" in str(excinfo.value)


def test_missing_id_is_an_error(tmp_path) -> None:
    path = write_config(tmp_path, '[[backends]]\nkind = "stub"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "id" in str(excinfo.value)


def test_empty_id_is_an_error(tmp_path) -> None:
    path = write_config(tmp_path, '[[backends]]\nid = ""\nkind = "stub"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "id" in str(excinfo.value)


def test_missing_kind_is_an_error(tmp_path) -> None:
    path = write_config(tmp_path, '[[backends]]\nid = "stub"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "kind" in str(excinfo.value)


def test_empty_kind_is_an_error(tmp_path) -> None:
    path = write_config(tmp_path, '[[backends]]\nid = "stub"\nkind = ""\n')

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "kind" in str(excinfo.value)


def test_duplicate_ids_are_an_error(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[[backends]]\nid = "one"\nkind = "stub"\n\n[[backends]]\nid = "one"\nkind = "stub"\n',
    )

    with pytest.raises(ConfigError) as excinfo:
        load_backends(path)

    assert "duplicate" in str(excinfo.value)
    assert "one" in str(excinfo.value)


def test_loads_backends_and_passes_kind_params(tmp_path) -> None:
    path = write_config(
        tmp_path,
        '[[backends]]\nid = "custom"\nkind = "stub"\nname = "named"\n',
    )

    loaded = load_backends(path)

    assert loaded.list() == (BackendConfig(id="custom", kind="stub", params={"name": "named"}),)
    backend = loaded.select("custom")
    assert isinstance(backend, StubInferenceBackend)
    assert backend.name == "named"


def test_select_unknown_id_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    loaded = load_backends()

    with pytest.raises(ConfigError) as excinfo:
        loaded.select("missing")

    assert "missing" in str(excinfo.value)


def test_loads_example_config_file() -> None:
    loaded = load_backends("docs/aodev.example.toml")

    assert [b.id for b in loaded.list()] == ["stub", "ollama", "llamacpp", "apple-fm", "reflection"]
    assert isinstance(loaded.select("stub"), StubInferenceBackend)
    assert isinstance(loaded.select("ollama"), OllamaBackend)
    assert isinstance(loaded.select("llamacpp"), LlamaCppBackend)
    assert isinstance(loaded.select("apple-fm"), AppleFmBackend)
    # The documented Reflection entry is opt-in: disabled without a credential
    # it stays addressable but never initializes a provider.
    assert loaded.list()[4].enabled is False
    assert loaded.list()[4].kind == "reflection"


def test_config_logging_records_source_and_ids(tmp_path, monkeypatch) -> None:
    from loguru import logger

    log_lines: list[str] = []

    def sink(message):
        log_lines.append(message.record["message"])

    logger.remove()
    logger.add(sink, level="INFO", colorize=False)

    try:
        load_backends("docs/aodev.example.toml")
    finally:
        logger.remove()

    text = "\n".join(log_lines)
    assert "docs/aodev.example.toml" in text
    assert "id=stub kind=stub" in text
    assert "id=ollama kind=ollama" in text


def test_config_logging_never_records_secret(tmp_path, monkeypatch) -> None:
    from loguru import logger

    monkeypatch.setenv("OLLAMA_API_KEY", "super-secret-value")

    log_lines: list[str] = []

    def sink(message):
        log_lines.append(message.record["message"])

    logger.remove()
    logger.add(sink, level="INFO", colorize=False)

    try:
        path = write_config(
            tmp_path,
            '[[backends]]\nid = "s"\nkind = "ollama"\n'
            'base_url = "http://localhost:11434"\nmodel = "llama3"\n'
            'api_key_env = "OLLAMA_API_KEY"\n',
        )
        load_backends(path)
    finally:
        logger.remove()
        monkeypatch.delenv("OLLAMA_API_KEY", raising=False)

    text = "\n".join(log_lines)
    assert "super-secret-value" not in text


def test_default_registry_knows_stub_and_ollama() -> None:
    kinds = default_registry().kinds()
    assert "ollama" in kinds
    assert "stub" in kinds


def test_ollama_factory_builds_backend() -> None:
    registry = BackendRegistry()
    registry.register("ollama", ollama_factory)
    config = BackendConfig(
        id="my-ollama",
        kind="ollama",
        params={"base_url": "http://localhost:11434", "model": "llama3"},
    )
    backend = registry.build(config)
    assert isinstance(backend, OllamaBackend)


def test_ollama_factory_unknown_key_is_an_error() -> None:
    config = BackendConfig(
        id="bad",
        kind="ollama",
        params={"base_url": "http://localhost:11434", "model": "llama3", "modle": "x"},
    )
    with pytest.raises(ConfigError) as excinfo:
        ollama_factory(config)

    assert "modle" in str(excinfo.value)
    assert "bad" in str(excinfo.value)


def test_ollama_factory_allows_unset_model() -> None:
    config = BackendConfig(
        id="bad",
        kind="ollama",
        params={"base_url": "http://localhost:11434"},
    )
    backend = ollama_factory(config)
    status = __import__("asyncio").run(backend.check())
    assert not status.ok
    assert "model is not configured" in status.detail


def test_ollama_factory_invalid_timeout_is_an_error() -> None:
    config = BackendConfig(
        id="bad",
        kind="ollama",
        params={
            "base_url": "http://localhost:11434",
            "model": "llama3",
            "read_timeout": -5,
        },
    )
    with pytest.raises(ConfigError) as excinfo:
        ollama_factory(config)

    assert "read_timeout" in str(excinfo.value)


def test_ollama_factory_missing_secret_variable_is_an_error(monkeypatch) -> None:
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    config = BackendConfig(
        id="secret",
        kind="ollama",
        params={
            "base_url": "http://localhost:11434",
            "model": "llama3",
            "api_key_env": "OLLAMA_API_KEY",
        },
    )
    with pytest.raises(ConfigError) as excinfo:
        ollama_factory(config)

    assert "OLLAMA_API_KEY" in str(excinfo.value)
    assert "secret" in str(excinfo.value)


def test_ollama_factory_unknown_kind_is_an_error() -> None:
    config = BackendConfig(id="x", kind="no-such-kind", params={})
    with pytest.raises(ConfigError) as excinfo:
        default_registry().build(config)

    assert "no-such-kind" in str(excinfo.value)
    assert "ollama" in str(excinfo.value)
    assert "stub" in str(excinfo.value)


def test_default_registry_knows_llamacpp() -> None:
    kinds = default_registry().kinds()
    assert "llamacpp" in kinds


def test_llamacpp_factory_builds_backend() -> None:
    registry = BackendRegistry()
    registry.register("llamacpp", llamacpp_factory)
    config = BackendConfig(
        id="my-llamacpp",
        kind="llamacpp",
        params={"model_path": "/models/llama.gguf"},
    )
    backend = registry.build(config)
    assert isinstance(backend, LlamaCppBackend)


def test_llamacpp_factory_unknown_key_is_an_error() -> None:
    config = BackendConfig(
        id="bad",
        kind="llamacpp",
        params={"model_path": "/models/llama.gguf", "modle_path": "x"},
    )
    with pytest.raises(ConfigError) as excinfo:
        llamacpp_factory(config)

    assert "modle_path" in str(excinfo.value)
    assert "bad" in str(excinfo.value)


def test_llamacpp_factory_allows_unset_model_path() -> None:
    config = BackendConfig(
        id="bad",
        kind="llamacpp",
        params={},
    )
    backend = llamacpp_factory(config)
    status = __import__("asyncio").run(backend.check())
    assert not status.ok
    assert "Set model_path to a GGUF file or model to a Hugging Face model ID" in status.detail


def test_llamacpp_factory_invalid_n_ctx_is_an_error() -> None:
    config = BackendConfig(
        id="bad",
        kind="llamacpp",
        params={
            "model_path": "/models/llama.gguf",
            "n_ctx": -1,
        },
    )
    with pytest.raises(ConfigError) as excinfo:
        llamacpp_factory(config)

    assert "n_ctx" in str(excinfo.value)


def test_server_settings_defaults() -> None:
    settings = load_server_settings(None)
    assert settings.host == DEFAULT_SERVER_HOST
    assert settings.port == DEFAULT_SERVER_PORT
    assert settings.token_env == "AODEV_TOKEN"
    assert settings.cors_origins == ()
    assert settings.event_retention_seconds == 300
    assert settings.max_retained_turns == 1000
    assert settings.max_events_per_turn == 100_000
    assert settings.max_request_bytes == 1_048_576
    assert settings.cancel_wait_seconds == 5
    assert settings.shutdown_grace_seconds == 10


def test_server_settings_precedence_option_env_file_default(tmp_path, monkeypatch) -> None:
    path = write_config(
        tmp_path,
        '[server]\nhost = "file-host"\nport = "1000"\ntoken_env = "FILE_TOKEN"\n',
    )
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    # Default.
    default = load_server_settings(data)
    assert default.host == "file-host"
    assert default.port == 1000
    assert default.token_env == "FILE_TOKEN"

    # Environment beats file.
    monkeypatch.setenv("AODEV_SERVER_HOST", "env-host")
    env = load_server_settings(data)
    assert env.host == "env-host"
    assert env.port == 1000  # still from file

    # Option beats environment.
    option = load_server_settings(data, host="option-host")
    assert option.host == "option-host"
    assert option.port == 1000


def test_server_settings_cors_from_file_array_and_env_csv(tmp_path, monkeypatch) -> None:
    path = write_config(
        tmp_path,
        '[server]\ncors_origins = ["http://a.com", "http://b.com"]\n',
    )
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert load_server_settings(data).cors_origins == ("http://a.com", "http://b.com")

    monkeypatch.setenv("AODEV_SERVER_CORS_ORIGINS", "http://env.com, http://env2.com")
    assert load_server_settings({}).cors_origins == ("http://env.com", "http://env2.com")


def test_validate_bind_address_allows_loopback_without_token() -> None:
    for host in ("127.0.0.1", "::1", "localhost"):
        validate_bind_address(host, 8000, True)


def test_validate_bind_address_refuses_non_loopback_without_token() -> None:
    with pytest.raises(ConfigError):
        validate_bind_address("0.0.0.0", 8000, False)
    with pytest.raises(ConfigError):
        validate_bind_address("192.168.1.5", 8000, False)


def test_validate_bind_address_allows_non_loopback_with_token(monkeypatch) -> None:
    monkeypatch.setenv("AODEV_TOKEN", "secret")
    validate_bind_address("0.0.0.0", 8000, True)


def test_validate_bind_address_refuses_non_loopback_when_token_env_unset(monkeypatch) -> None:
    monkeypatch.delenv("AODEV_TOKEN", raising=False)
    with pytest.raises(ConfigError):
        validate_bind_address("0.0.0.0", 8000, False)


def test_server_settings_auth_enabled_by_default() -> None:
    settings = load_server_settings(None)
    assert settings.auth_enabled is True
    assert settings.allowed_hosts == ()


def test_server_settings_no_auth_disables_auth() -> None:
    settings = load_server_settings(None, no_auth=True)
    assert settings.auth_enabled is False
    assert settings.token is None


def test_server_settings_token_from_environment(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_TOKEN", "env-secret")
    settings = load_server_settings(None, db_path=tmp_path / "aodev.db")
    assert settings.auth_enabled is True
    assert settings.token == "env-secret"


def test_server_settings_token_from_local_file(tmp_path) -> None:
    settings = load_server_settings(None, db_path=tmp_path / "aodev.db")
    assert settings.auth_enabled is True
    assert settings.token is not None
    assert (tmp_path / "aodev.token").is_file()


def test_server_settings_allowed_hosts_from_file(tmp_path) -> None:
    path = tmp_path / "aodev.toml"
    path.write_text('[server]\nallowed_hosts = ["127.0.0.1", "myhost"]\n', encoding="utf-8")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    settings = load_server_settings(data)
    assert settings.allowed_hosts == ("127.0.0.1", "myhost")


def test_server_settings_allowed_hosts_from_env(monkeypatch) -> None:
    monkeypatch.setenv("AODEV_SERVER_ALLOWED_HOSTS", "a.com, b.com")
    settings = load_server_settings({})
    assert settings.allowed_hosts == ("a.com", "b.com")


def test_workspace_root_omitted_is_disabled(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    assert load_workspace_root(tmp_path / "aodev.toml") is None


def test_workspace_root_without_config_file_is_disabled(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_CONFIG", str(tmp_path / "missing.toml"))

    assert load_workspace_root(tmp_path / "aodev.toml") is None


def test_workspace_root_valid_is_resolved(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    write_config(tmp_path, f'[workspace]\nroot = "{root}"\n')

    assert load_workspace_root(tmp_path / "aodev.toml") == root.resolve()


def test_workspace_root_relative_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, '[workspace]\nroot = "relative/dir"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_root(tmp_path / "aodev.toml")

    assert "absolute" in str(excinfo.value)


def test_workspace_root_missing_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, f'[workspace]\nroot = "{tmp_path / "missing"}"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_root(tmp_path / "aodev.toml")

    assert "directory is missing or inaccessible" in str(excinfo.value)
    assert str(tmp_path / "missing") in str(excinfo.value)
    assert "remove that setting" in str(excinfo.value)


def test_workspace_root_file_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    file_path = tmp_path / "plain.txt"
    file_path.write_text("not a directory", encoding="utf-8")
    write_config(tmp_path, f'[workspace]\nroot = "{file_path}"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_root(tmp_path / "aodev.toml")

    assert "directory is missing or inaccessible" in str(excinfo.value)
    assert str(file_path) in str(excinfo.value)


def test_workspace_root_non_string_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, "[workspace]\nroot = 42\n")

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_root(tmp_path / "aodev.toml")

    assert "must be a string" in str(excinfo.value)


def test_workspace_table_must_be_a_table(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, 'workspace = "nope"\n')

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_root(tmp_path / "aodev.toml")

    assert "must be a table" in str(excinfo.value)


def test_workspace_exec_enabled_disabled_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is False


def test_workspace_exec_enabled_without_config_is_false(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_CONFIG", str(tmp_path / "missing.toml"))

    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is False


def test_workspace_exec_enabled_without_root_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, "[workspace]\nexec_enabled = true\n")

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_exec_enabled(tmp_path / "aodev.toml")

    assert "exec_enabled requires [workspace].root" in str(excinfo.value)


def test_workspace_exec_enabled_with_valid_root(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nexec_enabled = true\n',
    )

    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is True


def test_workspace_exec_enabled_explicit_false(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nexec_enabled = false\n',
    )

    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is False


def test_workspace_edit_enabled_disabled_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is False


def test_workspace_edit_enabled_without_config_is_false(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AODEV_CONFIG", str(tmp_path / "missing.toml"))

    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is False


def test_workspace_edit_enabled_without_root_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, "[workspace]\nedit_enabled = true\n")

    with pytest.raises(ConfigError) as excinfo:
        load_workspace_edit_enabled(tmp_path / "aodev.toml")

    assert "edit_enabled requires [workspace].root" in str(excinfo.value)


def test_workspace_edit_enabled_with_valid_root(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nedit_enabled = true\n',
    )

    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is True


def test_workspace_edit_enabled_explicit_false(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nedit_enabled = false\n',
    )

    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is False


def test_workspace_edit_enabled_rejects_a_non_boolean(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()

    for value in ("1", '"true"', "[]"):
        write_config(
            tmp_path,
            f'[workspace]\nroot = "{root}"\nedit_enabled = {value}\n',
        )
        with pytest.raises(ConfigError) as excinfo:
            load_workspace_edit_enabled(tmp_path / "aodev.toml")
        assert "edit_enabled must be a boolean" in str(excinfo.value)


def test_workspace_edit_enabled_is_independent_of_exec_enabled(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()

    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nedit_enabled = true\n',
    )
    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is True
    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is False

    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nexec_enabled = true\n',
    )
    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is False
    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is True

    write_config(
        tmp_path,
        f'[workspace]\nroot = "{root}"\nexec_enabled = true\nedit_enabled = true\n',
    )
    assert load_workspace_edit_enabled(tmp_path / "aodev.toml") is True
    assert load_workspace_exec_enabled(tmp_path / "aodev.toml") is True


def test_workspace_write_enabled_defaults_false_and_is_independent(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    assert load_workspace_write_enabled(tmp_path / "aodev.toml") is False
    write_config(tmp_path, f'[workspace]\nroot = "{root}"\nedit_enabled = true\n')
    assert load_workspace_write_enabled(tmp_path / "aodev.toml") is False
    write_config(tmp_path, f'[workspace]\nroot = "{root}"\nwrite_enabled = true\n')
    assert load_workspace_write_enabled(tmp_path / "aodev.toml") is True


def test_workspace_write_enabled_rejects_invalid_values_and_missing_root(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.delenv("AODEV_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, '[workspace]\nwrite_enabled = "yes"\n')
    with pytest.raises(ConfigError, match="write_enabled must be a boolean"):
        load_workspace_write_enabled(tmp_path / "aodev.toml")
    write_config(tmp_path, "[workspace]\nwrite_enabled = true\n")
    with pytest.raises(ConfigError, match="write_enabled requires \\[workspace\\].root"):
        load_workspace_write_enabled(tmp_path / "aodev.toml")


# File classification at the loading boundary: inert entries never reach
# provider factories, the configured inventory or model selection.


def test_inert_entries_never_reach_provider_factories() -> None:
    built: list[str] = []
    registry = default_registry()

    class RecordingRegistry:
        def build(self, config):
            built.append(config.id)
            return registry.build(config)

    loaded = load_backends_from_data(
        {
            "backends": [
                {"id": "future", "kind": "quantum", "model": "q-1000"},
                {"id": "local", "kind": "stub", "future_knob": "x"},
                {"id": "alt", "kind": "stub"},
            ]
        },
        registry=RecordingRegistry(),
    )
    assert built == ["alt"]
    ids = {config.id for config in loaded.configs}
    assert ids == {"alt"}
    # The configured inventory and model selection see the same supported set.
    assert set(backend_model_bindings({config.id: config for config in loaded.configs})) == ids


def test_inert_default_id_keeps_explicit_selection() -> None:
    loaded = load_backends_from_data(
        {
            "backends": [
                {"id": "stub", "kind": "stub", "future_knob": "x"},
                {"id": "alt", "kind": "stub"},
            ]
        }
    )
    with pytest.raises(ConfigError, match="unknown backend id 'stub'"):
        loaded.select("stub")
    assert loaded.select("alt") is not None
