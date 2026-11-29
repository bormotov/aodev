"""Startup and managed configuration coverage for the OpenRouter backend."""

from __future__ import annotations

import httpx
import pytest
from aodev_inference.openrouter import OpenRouterBackend
from aodev_server import cli
from aodev_server.config import ConfigError
from aodev_server.config_validation import UnsupportedDiagnostic
from aodev_server.managed_config import resolve_configuration
from starlette.testclient import TestClient
from typer.testing import CliRunner

_BACKEND = '[[backends]]\nid = "hosted"\nkind = "openrouter"\n'
_ENV_KEY = "OPENROUTER_API_KEY"


@pytest.mark.parametrize(
    ("options", "environment", "diagnostic"),
    [
        ("", {}, "api_key"),
        ('api_key = "  "\n', {}, "api_key"),
        ('api_key_env = "   "\n', {}, "api_key_env"),
        ('api_key_env = "OPENROUTER_API_KEY"\n', {}, "is not set"),
        ('api_key_env = "OPENROUTER_API_KEY"\n', {_ENV_KEY: "\t "}, "is blank"),
        ('api_key = "direct"\nconnect_timeout = 0\n', {}, "connect_timeout"),
        ('api_key = "direct"\nread_timeout = -1\n', {}, "read_timeout"),
        ('api_key = "direct"\nread_timeout = inf\n', {}, "read_timeout"),
    ],
)
def test_invalid_openrouter_startup_options(tmp_path, options, environment, diagnostic):
    (tmp_path / "aodev.toml").write_text(_BACKEND + options, encoding="utf-8")
    with pytest.raises(ConfigError, match=diagnostic):
        resolve_configuration(data_dir=tmp_path, environ=environment)


def test_openrouter_wrong_kind_option_makes_entry_inert(tmp_path):
    """An option valid only for another kind is unsupported, not invalid."""
    (tmp_path / "aodev.toml").write_text(
        _BACKEND + 'api_key = "direct"\nbase_url = "https://example.com"\n', encoding="utf-8"
    )
    resolved = resolve_configuration(data_dir=tmp_path, environ={})
    assert "hosted" not in {entry["id"] for entry in resolved.get("backends")}
    raw = {entry["id"]: entry for entry in resolved.file_values["backends"]}
    assert raw["hosted"]["base_url"] == "https://example.com"
    assert resolved.unsupported == (
        UnsupportedDiagnostic(str(tmp_path / "aodev.toml"), "hosted", "base_url", False),
    )


def test_openrouter_server_stages_and_masks_key_and_skips_disabled_factory(tmp_path, monkeypatch):
    apps = []

    class Server:
        started = False

        def __init__(self, config):
            apps.append(config.app)

        async def serve(self):
            self.started = True

    built = []
    original_init = OpenRouterBackend.__init__

    def track_init(self, **kwargs):
        built.append(kwargs["backend_id"])
        original_init(self, **kwargs)

    async def unexpected_request(*_args, **_kwargs):
        pytest.fail("OpenRouter startup and disabled probes must make no network request")

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.setattr(OpenRouterBackend, "__init__", track_init)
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
        backend = client.get("/v1/backends/hosted").json()
        assert backend["kind"] == "openrouter" and backend["supports_model_catalog"]
        assert client.post("/v1/backends/hosted/check").json()["ok"] is False
        catalog = client.get("/v1/backends/hosted/models")
        assert catalog.status_code == 503
        assert catalog.json()["code"] == "backend_model_catalog_unavailable"
        revision = client.get(config).headers["ETag"]
        entry = {"id": "future", "kind": "openrouter", "api_key_env": _ENV_KEY}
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
        assert client.get("/v1/backends/future").json()["kind"] == "openrouter"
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
        assert direct_key not in inventory.text + config_read.text + log_file.read_text(
            encoding="utf-8"
        )
