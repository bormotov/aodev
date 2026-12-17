"""Startup and managed configuration coverage for the OpenCode backend."""

from __future__ import annotations

import httpx
import pytest
from aodev_core.domain import BackendConfig
from aodev_inference.opencode import OpenCodeBackend
from aodev_server import cli
from aodev_server.backends import default_registry
from aodev_server.config import ConfigError
from aodev_server.config_validation import UnsupportedDiagnostic
from aodev_server.managed_config import resolve_configuration
from starlette.testclient import TestClient
from typer.testing import CliRunner

_BACKEND = '[[backends]]\nid = "hosted"\nkind = "opencode"\n'
_ENV_KEY = "OPENCODE_API_KEY"


@pytest.mark.parametrize(
    ("options", "environment", "diagnostic"),
    [
        ("", {}, "api_key"),
        ('api_key = "  "\n', {}, "api_key"),
        ('api_key_env = "   "\n', {}, "api_key_env"),
        ('api_key_env = "OPENCODE_API_KEY"\n', {}, "is not set"),
        ('api_key_env = "OPENCODE_API_KEY"\n', {_ENV_KEY: "\t "}, "is blank"),
        ('api_key = "direct"\nbase_url = ""\n', {}, "base_url"),
        ('api_key = "direct"\nmodel = ""\n', {}, "model"),
        ('api_key = "direct"\nconnect_timeout = 0\n', {}, "connect_timeout"),
        ('api_key = "direct"\nread_timeout = -1\n', {}, "read_timeout"),
        ('api_key = "direct"\nread_timeout = inf\n', {}, "read_timeout"),
    ],
)
def test_invalid_opencode_startup_options(tmp_path, options, environment, diagnostic):
    (tmp_path / "aodev.toml").write_text(_BACKEND + options, encoding="utf-8")
    with pytest.raises(ConfigError, match=diagnostic):
        resolve_configuration(data_dir=tmp_path, environ=environment)


def test_opencode_wrong_kind_option_makes_entry_inert(tmp_path):
    """An option valid only for another kind is unsupported, not invalid."""
    (tmp_path / "aodev.toml").write_text(
        _BACKEND + 'api_key = "direct"\nn_ctx = 4096\n', encoding="utf-8"
    )
    resolved = resolve_configuration(data_dir=tmp_path, environ={})
    assert "hosted" not in {entry["id"] for entry in resolved.get("backends")}
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["hosted"]["n_ctx"] == 4096
    assert resolved.unsupported == (
        UnsupportedDiagnostic(str(tmp_path / "aodev.toml"), "hosted", "n_ctx", False),
    )


def test_opencode_toml_layers_merge_by_id(tmp_path):
    early = tmp_path / "early.toml"
    late = tmp_path / "late.toml"
    early.write_text(
        '[[backends]]\nid = "hosted"\nkind = "opencode"\napi_key = "direct"\n'
        'base_url = "https://example.test/root"\nmodel = "model-one"\n',
        encoding="utf-8",
    )
    late.write_text(
        '[[backends]]\nid = "hosted"\nkind = "opencode"\nmodel = "model-two"\n',
        encoding="utf-8",
    )
    resolved = resolve_configuration(data_dir=tmp_path, config_paths=[early, late], environ={})
    entry = {entry["id"]: entry for entry in resolved.get("backends")}["hosted"]
    assert entry["kind"] == "opencode"
    assert entry["api_key"] == "direct"
    assert entry["base_url"] == "https://example.test/root"
    assert entry["model"] == "model-two"


def test_opencode_factory_credential_precedence_and_defaults(monkeypatch):
    monkeypatch.setenv(_ENV_KEY, "environment-secret")
    registry = default_registry()
    direct = registry.build(
        BackendConfig(
            id="direct",
            kind="opencode",
            params={"api_key": "direct-secret", "api_key_env": _ENV_KEY},
        )
    )
    assert isinstance(direct, OpenCodeBackend)
    assert direct._api_key == "direct-secret"
    assert direct._base_url == "https://opencode.ai/inference/"
    from_env = registry.build(
        BackendConfig(id="env", kind="opencode", params={"api_key_env": _ENV_KEY})
    )
    assert from_env._api_key == "environment-secret"


@pytest.mark.parametrize(
    ("params", "environment", "diagnostic"),
    [
        ({}, {}, "'api_key' or 'api_key_env'"),
        ({"api_key": "  "}, {}, "non-blank string"),
        ({"api_key_env": "   "}, {}, "not set or blank"),
        ({"api_key_env": _ENV_KEY}, {}, "not set or blank"),
        ({"api_key_env": _ENV_KEY}, {_ENV_KEY: "\t "}, "not set or blank"),
    ],
)
def test_opencode_factory_rejects_missing_credentials(monkeypatch, params, environment, diagnostic):
    monkeypatch.delenv(_ENV_KEY, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=diagnostic):
        default_registry().build(BackendConfig(id="hosted", kind="opencode", params=params))


def test_opencode_server_stages_and_masks_key_and_skips_disabled_factory(tmp_path, monkeypatch):
    apps = []

    class Server:
        started = False

        def __init__(self, config):
            apps.append(config.app)

        async def serve(self):
            self.started = True

    built = []
    original_init = OpenCodeBackend.__init__

    def track_init(self, **kwargs):
        built.append(kwargs["backend_id"])
        original_init(self, **kwargs)

    async def unexpected_request(*_args, **_kwargs):
        pytest.fail("OpenCode startup and disabled probes must make no network request")

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.setattr(OpenCodeBackend, "__init__", track_init)
    monkeypatch.setattr(httpx.AsyncClient, "send", unexpected_request)
    monkeypatch.setenv("AODEV_TOKEN", "disposable-test-token")
    monkeypatch.setenv(_ENV_KEY, "\t ")
    monkeypatch.delenv("UNSET_FIXTURE_KEY", raising=False)
    auth = {"Authorization": "Bearer disposable-test-token"}
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        _BACKEND + 'enabled = false\napi_key_env = "UNSET_FIXTURE_KEY"\n',
        encoding="utf-8",
    )
    log_file = tmp_path / "server.log"
    config = "/v1/system/config"
    direct_key = "fixture-managed-secret"

    def start() -> TestClient:
        result = CliRunner().invoke(
            cli.app, ["serve", "--data-dir", str(tmp_path), "--log-file", str(log_file)]
        )
        assert result.exit_code == 0, result.output
        return TestClient(apps[-1], base_url="http://127.0.0.1", headers=auth)

    with start() as client:
        assert built == []
        assert "opencode-backend" in client.get("/v1/info").json()["capabilities"]
        backend = client.get("/v1/backends/hosted").json()
        assert backend["kind"] == "opencode" and backend["supports_model_catalog"]
        assert client.post("/v1/backends/hosted/check").json()["ok"] is False
        catalog = client.get("/v1/backends/hosted/models")
        assert catalog.status_code == 503
        assert catalog.json()["code"] == "backend_model_catalog_unavailable"
        revision = client.get(config).headers["ETag"]
        entry = {"id": "future", "kind": "opencode", "api_key_env": _ENV_KEY}
        invalid = client.patch(config, json={"backends": [entry]}, headers={"If-Match": revision})
        assert invalid.status_code == 400
        assert invalid.json()["errors"] == ["backends.future.api_key_env"]
        assert client.get(config).headers["ETag"] == revision
        assert 'id = "future"' not in managed.read_text(encoding="utf-8")

        entry["api_key"] = direct_key
        staged = client.patch(config, json={"backends": [entry]}, headers={"If-Match": revision})
        assert staged.status_code == 200
        options = client.get(config)
        pending = next(
            row
            for row in options.json()["options"]
            if row.get("backend_id") == "future" and row["key"] == ["api_key"]
        )
        assert pending["pending_value"] == "[redacted]"
        assert direct_key not in staged.text + options.text

    with start() as client:
        assert built == ["future"]
        assert client.get("/v1/backends/future").json()["kind"] == "opencode"
        inventory = client.get("/v1/inventory")
        assert inventory.status_code == 200
        config_read = client.get(config)
        options = {
            tuple(row["key"]): row["value"]
            for row in config_read.json()["options"]
            if row.get("backend_id") == "future"
        }
        assert options[("api_key",)] == "[redacted]"
        assert options[("api_key_env",)] == _ENV_KEY
        log_text = log_file.read_text(encoding="utf-8")
        assert "backends.future.api_key" in log_text
        assert direct_key not in inventory.text + config_read.text + log_text
