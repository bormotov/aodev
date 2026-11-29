"""Configuration layering, validation and registration for the reflection kind."""

from __future__ import annotations

from pathlib import Path

import pytest
from aodev_inference.reflection import ReflectionBackend
from aodev_server.backends import default_registry
from aodev_server.config import ConfigError, load_backends, load_backends_from_data
from aodev_server.config_redaction import audit_value, mask_option
from aodev_server.config_validation import UnsupportedDiagnostic, supported_option_paths
from aodev_server.managed_config import (
    apply_managed_patch,
    resolve_configuration,
    resolve_managed_candidate,
)


def test_default_registry_registers_reflection() -> None:
    assert "reflection" in default_registry().kinds()


def test_reflection_factory_builds_backend(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("REFLECTION_API_KEY", "fixture-credential")
    path = tmp_path / "reflection.toml"
    path.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\nmodel="Beam-1.0-501B-A23B"\n'
        'api_key_env="REFLECTION_API_KEY"\n',
        encoding="utf-8",
    )

    loaded = load_backends(path)

    backend = loaded.select("refl")
    assert isinstance(backend, ReflectionBackend)
    assert loaded.list()[0].enabled is True


def test_reflection_direct_credential_precedes_environment_fallback(monkeypatch) -> None:
    from aodev_core.domain import BackendConfig
    from aodev_server.backends import reflection_factory

    monkeypatch.setenv("REFLECTION_API_KEY", "environment-secret")
    direct = reflection_factory(
        BackendConfig(
            id="direct",
            kind="reflection",
            params={"api_key": "direct-secret", "api_key_env": "REFLECTION_API_KEY"},
        )
    )
    fallback = reflection_factory(
        BackendConfig(
            id="fallback",
            kind="reflection",
            params={"api_key_env": "REFLECTION_API_KEY"},
        )
    )

    assert direct._api_key == "direct-secret"
    assert fallback._api_key == "environment-secret"


def test_reflection_direct_credential_does_not_require_environment_value(monkeypatch) -> None:
    from aodev_core.domain import BackendConfig
    from aodev_server.backends import reflection_factory

    monkeypatch.delenv("MISSING_REFLECTION_KEY", raising=False)
    backend = reflection_factory(
        BackendConfig(
            id="direct",
            kind="reflection",
            params={"api_key": "direct-secret", "api_key_env": "MISSING_REFLECTION_KEY"},
        )
    )

    assert backend._api_key == "direct-secret"


def test_reflection_direct_credential_must_be_nonblank(tmp_path: Path) -> None:
    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\napi_key="  "\n', encoding="utf-8"
    )

    with pytest.raises(ConfigError, match=r"backends\.refl\.api_key"):
        resolve_configuration(config_paths=[source], environ={}, cwd=tmp_path)


def test_reflection_environment_credential_must_be_nonblank(monkeypatch) -> None:
    from aodev_core.domain import BackendConfig
    from aodev_server.backends import reflection_factory

    monkeypatch.setenv("REFLECTION_API_KEY", " \t")
    with pytest.raises(ConfigError, match=r"REFLECTION_API_KEY.*blank"):
        reflection_factory(
            BackendConfig(
                id="refl",
                kind="reflection",
                params={"api_key_env": "REFLECTION_API_KEY"},
            )
        )


def test_reflection_secret_readback_and_audit_are_masked() -> None:
    secret = "direct-reflection-secret"

    assert mask_option(("backends", "refl", "api_key"), secret) == "[redacted]"
    assert audit_value(("backends", "refl", "api_key"), secret) == "[redacted]"


def test_config_layering_merges_reflection_entries_by_id(tmp_path: Path) -> None:
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\nmodel="first-model"\n'
        'api_key="direct-layer-secret"\napi_key_env="REFLECTION_API_KEY"\n',
        encoding="utf-8",
    )
    second.write_text(
        '[[backends]]\nid="refl"\nmodel="second-model"\nconnect_timeout=9\n',
        encoding="utf-8",
    )

    resolved = resolve_configuration(
        config_paths=[first, second],
        environ={"REFLECTION_API_KEY": "fixture-credential"},
        cwd=tmp_path,
    )

    entry = next(item for item in resolved.get("backends") if item["id"] == "refl")
    assert entry["kind"] == "reflection"
    assert entry["model"] == "second-model"
    assert entry["connect_timeout"] == 9
    assert entry["api_key"] == "direct-layer-secret"
    assert entry["api_key_env"] == "REFLECTION_API_KEY"


def test_enabled_reflection_requires_a_credential_reference(tmp_path: Path) -> None:
    source = tmp_path / "reflection.toml"
    source.write_text('[[backends]]\nid="refl"\nkind="reflection"\n', encoding="utf-8")

    with pytest.raises(ConfigError, match=r"backends\.refl\.api_key"):
        resolve_configuration(config_paths=[source], environ={}, cwd=tmp_path)


def test_enabled_reflection_requires_the_named_environment_variable(
    tmp_path: Path,
) -> None:
    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\napi_key_env="MISSING_KEY"\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="MISSING_KEY"):
        resolve_configuration(config_paths=[source], environ={}, cwd=tmp_path)


def test_disabled_reflection_entry_needs_no_credential(tmp_path: Path) -> None:
    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\nenabled=false\n',
        encoding="utf-8",
    )

    loaded = load_backends_from_data(
        resolve_configuration(config_paths=[source], environ={}, cwd=tmp_path).values
    )

    config = next(c for c in loaded.list() if c.id == "refl")
    assert config.enabled is False
    assert config.params == {}


def test_disabled_reflection_entry_skips_the_factory(monkeypatch) -> None:
    monkeypatch.setenv("REFLECTION_API_KEY", "fixture-credential")
    calls: list[str] = []

    from aodev_server.backends import BackendRegistry, reflection_factory

    def spy(config):
        calls.append(config.id)
        return reflection_factory(config)

    registry = BackendRegistry()
    registry.register("reflection", spy)
    loaded = load_backends_from_data(
        {
            "backends": [
                {"id": "off", "kind": "reflection", "enabled": False},
                {
                    "id": "on",
                    "kind": "reflection",
                    "enabled": True,
                    "api_key_env": "REFLECTION_API_KEY",
                },
            ]
        },
        registry=registry,
    )

    # Only the enabled entry resolves its credential through the factory.
    assert calls == ["on"]
    assert next(c for c in loaded.list() if c.id == "off").enabled is False
    assert isinstance(loaded.select("on"), ReflectionBackend)


def test_invalid_kind_specific_option_value_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\napi_key_env="REFLECTION_API_KEY"\n'
        "connect_timeout=0\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match=r"backends\.refl\.connect_timeout"):
        resolve_configuration(
            config_paths=[source],
            environ={"REFLECTION_API_KEY": "fixture-credential"},
            cwd=tmp_path,
        )


def test_option_valid_only_for_another_kind_makes_entry_inert(tmp_path: Path) -> None:
    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\napi_key_env="REFLECTION_API_KEY"\n'
        "n_ctx=4096\n",
        encoding="utf-8",
    )
    resolved = resolve_configuration(
        config_paths=[source],
        environ={"REFLECTION_API_KEY": "fixture-credential"},
        cwd=tmp_path,
    )
    assert "refl" not in {entry["id"] for entry in resolved.get("backends")}
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["refl"]["n_ctx"] == 4096
    assert resolved.unsupported == (UnsupportedDiagnostic(str(source), "refl", "n_ctx", False),)


def test_managed_write_shares_startup_validation(tmp_path: Path) -> None:
    startup = resolve_configuration(
        data_dir=tmp_path, environ={"REFLECTION_API_KEY": "fixture-credential"}
    )
    managed = {"backends": [{"id": "custom", "kind": "stub", "name": "named"}]}

    # A missing credential reference fails the managed write like startup.
    with pytest.raises(ConfigError, match=r"backends\.refl\.api_key"):
        resolve_managed_candidate(
            startup,
            apply_managed_patch(
                startup, managed, {"backends": [{"id": "refl", "kind": "reflection"}]}
            ),
        )

    # An unset environment variable fails too.
    with pytest.raises(ConfigError, match="UNSET_SECRET"):
        resolve_managed_candidate(
            startup,
            apply_managed_patch(
                startup,
                managed,
                {"backends": [{"id": "refl", "kind": "reflection", "api_key_env": "UNSET_SECRET"}]},
            ),
        )

    # A valid entry resolves through the same path.
    candidate = apply_managed_patch(
        startup,
        managed,
        {
            "backends": [
                {
                    "id": "refl",
                    "kind": "reflection",
                    "api_key": "managed-secret",
                    "api_key_env": "REFLECTION_API_KEY",
                }
            ]
        },
    )
    resolved = resolve_managed_candidate(startup, candidate)
    entry = next(item for item in resolved["backends"] if item["id"] == "refl")
    assert entry["kind"] == "reflection"
    assert entry["api_key"] == "managed-secret"
    assert entry["api_key_env"] == "REFLECTION_API_KEY"

    preserved = apply_managed_patch(
        startup,
        candidate,
        {"backends": [{"id": "refl", "model": "next-model"}]},
    )
    preserved_entry = next(item for item in preserved["backends"] if item["id"] == "refl")
    assert preserved_entry["api_key"] == "managed-secret"
    cleared = apply_managed_patch(
        startup, preserved, {"backends": [{"id": "refl", "api_key": None}]}
    )
    cleared_entry = next(item for item in cleared["backends"] if item["id"] == "refl")
    assert "api_key" not in cleared_entry


def test_disabled_reflection_survives_managed_writes_without_credential(
    tmp_path: Path,
) -> None:
    startup = resolve_configuration(data_dir=tmp_path, environ={})
    managed: dict = {}
    candidate = apply_managed_patch(
        startup,
        managed,
        {
            "backends": [
                {
                    "id": "refl",
                    "kind": "reflection",
                    "enabled": False,
                    "model": "saved-model",
                    "api_key": "saved-secret",
                }
            ]
        },
    )
    resolved = resolve_managed_candidate(startup, candidate)
    entry = next(item for item in resolved["backends"] if item["id"] == "refl")
    assert entry["enabled"] is False
    assert entry["model"] == "saved-model"
    assert entry["api_key"] == "saved-secret"
    assert "api_key_env" not in entry
    visible = set(supported_option_paths(resolved))
    assert {
        ("backends", "refl", "api_key"),
        ("backends", "refl", "api_key_env"),
        ("backends", "refl", "model"),
        ("backends", "refl", "connect_timeout"),
        ("backends", "refl", "read_timeout"),
    } <= visible


def test_reflection_credentials_are_redacted_in_logs(tmp_path: Path, monkeypatch) -> None:
    from loguru import logger

    monkeypatch.setenv("REFLECTION_API_KEY", "super-secret-reflection-value")
    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\napi_key_env="REFLECTION_API_KEY"\n',
        encoding="utf-8",
    )

    logs: list[str] = []
    sink_id = logger.add(lambda message: logs.append(str(message)), level="DEBUG")
    try:
        loaded = load_backends(source)
    finally:
        logger.remove(sink_id)

    assert isinstance(loaded.select("refl"), ReflectionBackend)
    joined = "".join(logs)
    assert "super-secret-reflection-value" not in joined


def test_startup_makes_no_provider_request(monkeypatch, tmp_path: Path) -> None:
    """Building the backend must not touch the network."""

    class NoClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("startup must not construct an HTTP client")

    monkeypatch.setenv("REFLECTION_API_KEY", "fixture-credential")
    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", NoClient)

    source = tmp_path / "reflection.toml"
    source.write_text(
        '[[backends]]\nid="refl"\nkind="reflection"\napi_key_env="REFLECTION_API_KEY"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(
        config_paths=[source], environ=dict(__import__("os").environ), cwd=tmp_path
    )
    loaded = load_backends_from_data(resolved.values)

    assert isinstance(loaded.select("refl"), ReflectionBackend)


def test_disabled_reflection_entry_stays_addressable(monkeypatch) -> None:
    loaded = load_backends_from_data(
        {"backends": [{"id": "off", "kind": "reflection", "enabled": False}]}
    )
    backend = loaded.select("off")
    assert backend.check is not None
    assert backend.capabilities.tool_mode is not None


def test_disabled_reflection_reports_catalog_support_without_provider_io() -> None:
    """A disabled Reflection entry stays in catalog metadata but never dials out."""

    from aodev_core.domain import Capabilities, ToolMode
    from aodev_core.runtime import SystemClock, Uuid4IdGenerator
    from aodev_server.api.app import create_app
    from aodev_server.config import BackendConfig
    from starlette.testclient import TestClient

    class DisabledMirror:
        capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=True)

        async def stream(self, request):
            if False:  # pragma: no cover - async generator anchor
                yield None
            raise AssertionError("disabled reflection must not stream")

        async def check(self, load: bool = False):
            raise AssertionError("disabled reflection must not answer health checks")

        async def aclose(self) -> None:
            return None

    from aodev_server.config import ServerSettings
    from aodev_store import InMemorySessionStore

    store = InMemorySessionStore()
    config = BackendConfig(id="refl", kind="reflection", enabled=False)
    settings = ServerSettings(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=("testserver",),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=20,
        max_events_per_turn=500,
        max_request_bytes=1_000_000,
        cancel_wait_seconds=10,
        shutdown_grace_seconds=10,
        web_dir=None,
        web_palette="blue",
    )
    app = create_app(
        settings=settings,
        backends={"refl": DisabledMirror()},
        backend_configs={"refl": config},
        store=store,
        turn_store=store,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    client = TestClient(app)

    backends = client.get("/v1/backends").json()["backends"]
    assert backends[0]["kind"] == "reflection"
    assert backends[0]["supports_model_catalog"] is True

    # The catalog route reports unavailable instead of unsupported, without
    # constructing or contacting a provider.
    response = client.get("/v1/backends/refl/models")
    assert response.status_code == 503
    assert response.json()["code"] == "backend_model_catalog_unavailable"
