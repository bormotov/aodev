"""Conformance tests for the optional ``system-configuration`` capability.

These tests are capability-gated: when the server does not advertise
``system-configuration`` in ``/info`` capabilities they are skipped, keeping
older implementations compatible. They are implementation-agnostic and
exercise only the contract surface (OpenAPI + schemas).
"""

from __future__ import annotations

import json
import os
import pathlib

import jsonschema
import pytest
from conftest import auth_headers

CONFIGURATION_CAPABILITY = "system-configuration"


def _get(base_url: str, path: str, headers: dict | None = None, *, auth: bool = True) -> object:
    import httpx

    request_headers = auth_headers() if auth else {}
    if headers:
        request_headers.update(headers)
    response = httpx.get(f"{base_url}{path}", headers=request_headers, timeout=10.0)
    return response


def _load_schema(name: str) -> dict:
    if not name.endswith(".json"):
        name = f"{name}.json"
    path = pathlib.Path(__file__).parent.parent.parent / "schemas" / name
    with open(path) as fh:
        return json.load(fh)


def _build_registry():
    from referencing import Registry, Resource

    schemas_dir = pathlib.Path(__file__).parent.parent.parent / "schemas"
    registry = Registry()
    for schema_path in sorted(schemas_dir.glob("*.json")):
        with open(schema_path) as fh:
            schema = json.load(fh)
        if "$id" in schema:
            registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    return registry


SCHEMA_REGISTRY = _build_registry()
CONFIG_SCHEMA = _load_schema("system_config.json")
SOURCES_SCHEMA = _load_schema("system_config_sources.json")


def _info(base_url: str) -> dict:
    import httpx

    response = httpx.get(f"{base_url}/info", timeout=10.0)
    assert response.status_code == 200, response.text
    return response.json()


def _supports_configuration(body: dict) -> bool:
    return CONFIGURATION_CAPABILITY in body.get("capabilities", [])


VALID_SOURCES = {"defaults", "managed", "config", "env", "cli"}
VALID_OPTION_SOURCES = {"default", "managed", "env", "cli"}


def test_system_configuration_skipped_when_capability_absent(base_url: str) -> None:
    """If the server does not advertise system-configuration, it is not applicable."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")


def test_system_config_requires_authentication(base_url: str) -> None:
    """Without credentials the protected config endpoint returns 401 when auth is enabled."""
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("authentication is not enabled; cannot assert 401")
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config", auth=False)
    assert response.status_code == 401, response.text
    assert "WWW-Authenticate" in response.headers, response.headers
    assert response.headers["WWW-Authenticate"].startswith("Bearer"), response.headers[
        "WWW-Authenticate"
    ]
    problem = response.json()
    assert "code" in problem, problem


def test_system_config_sources_requires_authentication(base_url: str) -> None:
    """Without credentials the protected sources endpoint returns 401 when auth is enabled."""
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("authentication is not enabled; cannot assert 401")
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources", auth=False)
    assert response.status_code == 401, response.text
    assert "WWW-Authenticate" in response.headers, response.headers
    assert response.headers["WWW-Authenticate"].startswith("Bearer"), response.headers[
        "WWW-Authenticate"
    ]
    problem = response.json()
    assert "code" in problem, problem


def test_system_config_returns_managed_path_and_options(base_url: str) -> None:
    """GET /v1/system/config returns managed_path and options with provenance."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert "managed_path" in payload, "missing managed_path"
    assert isinstance(payload["options"], list), "options must be a list"
    for option in payload["options"]:
        assert "key" in option, f"missing key in option {option!r}"
        assert isinstance(option["key"], list), f"key must be a list: {option!r}"
        assert "value" in option, f"missing value in option {option!r}"
        assert "source" in option, f"missing source in option {option!r}"


def test_system_config_response_validates_against_schema(base_url: str) -> None:
    """The /system/config response validates against the system-config schema."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    jsonschema.validate(response.json(), CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)


def test_system_config_lists_supported_options_even_when_unset(base_url: str) -> None:
    if not _supports_configuration(_info(base_url)):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    sections: dict[str, set[str]] = {}
    backends: dict[str, dict] = {}
    for option in response.json()["options"]:
        key = option["key"]
        backend_id = option.get("backend_id")
        if backend_id is None and len(key) == 2:
            sections.setdefault(key[0], set()).add(key[1])
        elif backend_id is not None and len(key) == 1:
            backends.setdefault(backend_id, {})[key[0]] = option["value"]

    patch_sections = _load_schema("system_config_patch")["properties"]
    for section in sections.keys() & (patch_sections.keys() - {"backends"}):
        expected = patch_sections[section]["properties"].keys()
        assert expected <= sections[section], (section, expected - sections[section])

    fields_by_kind = {
        "stub": {"name"},
        "ollama": {
            "api_key_env",
            "base_url",
            "connect_timeout",
            "keep_alive",
            "model",
            "options",
            "read_timeout",
            "think",
        },
        "llamacpp": {
            "chat_format",
            "model",
            "model_path",
            "n_batch",
            "n_ctx",
            "n_gpu_layers",
            "n_threads",
            "seed",
            "supports_tools",
            "verbose",
        },
        "apple-fm": {"max_sessions", "model"},
    }
    for backend_id, fields in backends.items():
        assert "kind" in fields, backend_id
        expected = fields_by_kind.get(fields["kind"], set())
        assert expected <= fields.keys(), (backend_id, expected - fields.keys())


def test_system_config_option_provenance(base_url: str) -> None:
    """Each option reports a known winning source layer."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    payload = response.json()
    for option in payload["options"]:
        source = option["source"]
        assert source in VALID_OPTION_SOURCES or source.startswith("config:"), (
            f"unexpected source {source!r} for option {option.get('key')!r}"
        )


def test_system_config_sources_returns_ordered_layers(base_url: str) -> None:
    """GET /v1/system/config/sources returns layers lowest-to-highest priority."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload["sources"], list), "sources must be a list"
    assert payload["sources"], "sources must be non-empty"
    kinds = [entry["kind"] for entry in payload["sources"]]
    assert kinds[0] == "defaults", f"first source must be defaults, got {kinds[0]!r}"
    assert kinds[-1] == "cli", f"last source must be cli, got {kinds[-1]!r}"


def test_system_config_sources_response_validates_against_schema(base_url: str) -> None:
    """The /system/config/sources response validates against the system-config-sources schema."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources")
    assert response.status_code == 200, response.text
    jsonschema.validate(response.json(), SOURCES_SCHEMA, registry=SCHEMA_REGISTRY)


def test_system_config_source_kinds(base_url: str) -> None:
    """Each source entry reports a known layer kind."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config/sources")
    assert response.status_code == 200, response.text
    payload = response.json()
    for entry in payload["sources"]:
        assert entry["kind"] in VALID_SOURCES, f"unknown source kind {entry['kind']!r}"
        assert "used" in entry, f"missing used flag in source {entry!r}"
        assert isinstance(entry["used"], bool), f"used must be boolean: {entry!r}"


def test_system_config_managed_path_agreement(base_url: str) -> None:
    """The managed path in /system/config agrees with the managed source entry."""
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    config_response = _get(base_url, "/system/config")
    assert config_response.status_code == 200, config_response.text
    config_payload = config_response.json()
    sources_response = _get(base_url, "/system/config/sources")
    assert sources_response.status_code == 200, sources_response.text
    sources_payload = sources_response.json()
    managed_path = config_payload.get("managed_path")
    managed_entries = [entry for entry in sources_payload["sources"] if entry["kind"] == "managed"]
    if managed_path is not None:
        assert managed_entries, "managed source entry expected when managed_path is set"
        entry_location = managed_entries[0].get("location")
        assert entry_location == managed_path, (
            f"managed location {entry_location!r} != managed_path {managed_path!r}"
        )
    else:
        assert not managed_entries or not managed_entries[0]["used"], (
            "managed source should be unused when no managed path"
        )


def test_info_advertises_system_configuration(base_url: str) -> None:
    """When both configuration routes are available, info advertises system-configuration."""
    body = _info(base_url)
    if CONFIGURATION_CAPABILITY in body.get("capabilities", []):
        config_response = _get(base_url, "/system/config")
        sources_response = _get(base_url, "/system/config/sources")
        assert config_response.status_code == 200, config_response.text
        assert sources_response.status_code == 200, sources_response.text


@pytest.fixture
def writable_config(base_url: str):
    import httpx

    body = _info(base_url)
    if "system-configuration-write" not in body.get("capabilities", []):
        pytest.skip("server does not advertise system-configuration-write")
    assert _supports_configuration(body)
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10.0) as client:
        yield client


def test_patch_system_config_requires_bearer(writable_config) -> None:
    if not os.environ.get("CONFORMANCE_TOKEN"):
        pytest.skip("authentication is not enabled; cannot assert 401")
    response = writable_config.patch("system/config", json={}, headers={"Authorization": ""})
    assert response.status_code == 401, response.text
    assert response.json()["code"] == "unauthorized"
    assert response.headers["WWW-Authenticate"].startswith("Bearer")


def test_patch_system_config_preconditions(writable_config) -> None:
    current = writable_config.get("system/config")
    assert current.status_code == 200, current.text
    tag = current.headers["ETag"]
    assert tag.startswith('"') and tag.endswith('"')
    for supplied, status, code in (
        (None, 428, "config_precondition_required"),
        ('"wrong"', 412, "config_conflict"),
        ("*", 412, "config_conflict"),
        ("W/" + tag, 412, "config_conflict"),
    ):
        response = writable_config.patch(
            "system/config", json={}, headers={} if supplied is None else {"If-Match": supplied}
        )
        assert response.status_code == status, response.text
        assert response.json()["code"] == code
    assert writable_config.get("system/config").headers["ETag"] == tag


def test_patch_system_config_stages_disposable_changes(writable_config) -> None:
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")
    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    sources = writable_config.get("system/config/sources").json()
    port = next(row for row in baseline.json()["options"] if row["key"] == ["server", "port"])
    palette = next(
        row for row in baseline.json()["options"] if row["key"] == ["server", "web_palette"]
    )
    staged_port = 12345 if port["value"] != 12345 else 12346
    credential = "config-conformance-private"
    secret_url = f"http://test:{credential}@localhost:11434"
    for invalid in (
        {"server": {"port": -7}, "backends": [{"id": "ollama-local", "base_url": secret_url}]},
        {"server": {"port": staged_port, "unknown": credential}},
    ):
        response = writable_config.patch("system/config", json=invalid, headers={"If-Match": tag})
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
        assert response.json()["errors"]
        assert credential not in response.text
        assert writable_config.get("system/config").headers["ETag"] == tag

    edits = {
        "server": {"port": staged_port, "web_palette": None},
        "backends": [{"id": "ollama-local", "base_url": secret_url}],
    }
    response = writable_config.patch("system/config", json=edits, headers={"If-Match": tag})
    assert response.status_code == 200, response.text
    assert credential not in response.text
    new_tag = response.headers["ETag"]
    assert new_tag != tag
    result = response.json()
    jsonschema.validate(
        result, _load_schema("system_config_patch_result"), registry=SCHEMA_REGISTRY
    )
    changes = {tuple(row["key"]): row for row in result["changes"]}
    staged = changes["server", "port"]
    assert staged["stored_value"] == staged_port
    assert staged["effective_value"] == port["value"]
    assert staged["restart_required"] is True
    if port["source"] in {"env", "cli"} or port["source"].startswith("config:"):
        assert staged["overridden_by"] == port["source"]
    assert changes["server", "web_palette"]["stored_value"] is None
    assert changes[("base_url",)]["backend_id"] == "ollama-local"
    assert changes[("base_url",)]["stored_value"] != secret_url

    current = writable_config.get("system/config")
    assert current.headers["ETag"] == new_tag
    assert credential not in current.text
    options = {tuple(row["key"]): row for row in current.json()["options"]}
    assert options["server", "port"] == {**port, "pending_value": staged_port}
    if palette["value"] != "blue":
        assert options["server", "web_palette"]["pending_value"] is None
    assert writable_config.get("system/config/sources").json() == sources

    stale = writable_config.patch("system/config", json=edits, headers={"If-Match": tag})
    assert stale.status_code == 412, stale.text
    assert stale.json()["code"] == "config_conflict"
    noop = writable_config.patch("system/config", json=edits, headers={"If-Match": new_tag})
    assert noop.status_code == 200, noop.text
    assert noop.headers["ETag"] == new_tag
    assert noop.json() == {"changes": []}


def test_patch_system_config_backend_enabled_is_revision_checked(writable_config) -> None:
    """Backend enablement is a strict boolean option staged by ID."""
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    current = writable_config.get("system/config")
    assert current.status_code == 200, current.text
    options = current.json()["options"]
    enabled_rows = [row for row in options if row["key"] == ["enabled"] and row.get("backend_id")]
    assert enabled_rows, "regular server must expose enabled for configured backends"
    # Pick an enabled backend: a disabled row (for example a startup seed)
    # already stores false, so staging false would be a no-op.
    row = next(candidate for candidate in enabled_rows if candidate["value"] is True)
    backend_id = row["backend_id"]
    assert isinstance(row["value"], bool), row

    for invalid in ("false", 0):
        before = writable_config.get("system/config")
        response = writable_config.patch(
            "system/config",
            json={"backends": [{"id": backend_id, "enabled": invalid}]},
            headers={"If-Match": before.headers["ETag"]},
        )
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
        assert "enabled" in " ".join(response.json()["errors"])
        after = writable_config.get("system/config")
        assert after.headers["ETag"] == before.headers["ETag"]
        assert after.json() == before.json()

    for value in (False, True):
        before = writable_config.get("system/config")
        response = writable_config.patch(
            "system/config",
            json={"backends": [{"id": backend_id, "enabled": value}]},
            headers={"If-Match": before.headers["ETag"]},
        )
        assert response.status_code == 200, response.text
        assert response.headers["ETag"] != before.headers["ETag"]
        changes = response.json()["changes"]
        assert len(changes) == 1, changes
        assert changes[0]["key"] == ["enabled"]
        assert changes[0]["backend_id"] == backend_id
        assert changes[0]["stored_value"] is value
        assert changes[0]["restart_required"] is True

        staged = writable_config.get("system/config")
        enabled = next(
            item
            for item in staged.json()["options"]
            if item["key"] == ["enabled"] and item.get("backend_id") == backend_id
        )
        assert enabled["value"] is row["value"]
        if value is row["value"]:
            assert "pending_value" not in enabled
        else:
            assert enabled["pending_value"] is value

    before_reset = writable_config.get("system/config")
    reset = writable_config.patch(
        "system/config",
        json={"backends": [{"id": backend_id, "enabled": None}]},
        headers={"If-Match": before_reset.headers["ETag"]},
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["changes"] == [
        {
            "key": ["enabled"],
            "backend_id": backend_id,
            "stored_value": None,
            "effective_value": row["value"],
            "restart_required": True,
        }
    ]
    after_reset = writable_config.get("system/config")
    reset_row = next(
        item
        for item in after_reset.json()["options"]
        if item["key"] == ["enabled"] and item.get("backend_id") == backend_id
    )
    assert "pending_value" not in reset_row


def test_patch_system_config_stages_memory_digest_budget(writable_config) -> None:
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    key = ["memory", "digest_budget_bytes"]
    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    for invalid in (-1, 0.5, True, "2048"):
        response = writable_config.patch(
            "system/config",
            json={"memory": {"digest_budget_bytes": invalid}},
            headers={"If-Match": tag},
        )
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
        assert "digest_budget_bytes" in " ".join(response.json()["errors"])
        unchanged = writable_config.get("system/config")
        assert unchanged.headers["ETag"] == tag
        assert unchanged.json() == baseline.json()

    options = {tuple(row["key"]): row for row in baseline.json()["options"]}
    running = options[tuple(key)]
    assert type(running["value"]) is int and running["value"] >= 0, running
    current_values = (running["value"], running.get("pending_value"))
    budget = next(value for value in (0, 1, 2) if value not in current_values)
    edits = {"memory": {"digest_budget_bytes": budget}}
    response = writable_config.patch("system/config", json=edits, headers={"If-Match": tag})
    assert response.status_code == 200, response.text
    new_tag = response.headers["ETag"]
    assert new_tag != tag
    result = response.json()
    jsonschema.validate(
        result, _load_schema("system_config_patch_result"), registry=SCHEMA_REGISTRY
    )
    expected = {
        "key": key,
        "stored_value": budget,
        "effective_value": running["value"],
        "restart_required": True,
    }
    source = running["source"]
    if source in {"env", "cli"} or source.startswith("config:"):
        expected["overridden_by"] = source
    assert result["changes"] == [expected]

    current = writable_config.get("system/config")
    assert current.headers["ETag"] == new_tag
    current_options = {tuple(row["key"]): row for row in current.json()["options"]}
    assert current_options[tuple(key)] == {**running, "pending_value": budget}

    response = writable_config.patch(
        "system/config",
        json={"memory": {"digest_budget_bytes": None}},
        headers={"If-Match": new_tag},
    )
    assert response.status_code == 200, response.text
    assert response.json()["changes"] == [{**expected, "stored_value": None}]


def test_system_config_memory_save_default_is_enabled_when_unconfigured(base_url: str) -> None:
    if not _supports_configuration(_info(base_url)):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    rows = {
        tuple(option["key"]): option
        for option in response.json()["options"]
        if option.get("backend_id") is None
    }
    running = rows.get(("memory", "save_on_events"))
    if running is None:
        pytest.skip("server does not expose memory.save_on_events")
    assert type(running["value"]) is bool
    if running["source"] == "default":
        assert running["value"] is True


def test_patch_system_config_stages_memory_save_default(writable_config) -> None:
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")
    info = writable_config.get("info").json()
    if "agent-memory-save-events" not in info["capabilities"]:
        pytest.skip("server does not advertise agent-memory-save-events")

    path = "system/config"
    key = ["memory", "save_on_events"]
    baseline = writable_config.get(path)
    assert baseline.status_code == 200, baseline.text
    running = next(row for row in baseline.json()["options"] if row["key"] == key)
    assert type(running["value"]) is bool
    if running["source"] == "default":
        assert running["value"] is True
    tag = baseline.headers["ETag"]
    for invalid in (1, "true"):
        response = writable_config.patch(
            path, json={"memory": {"save_on_events": invalid}}, headers={"If-Match": tag}
        )
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
        assert writable_config.get(path).headers["ETag"] == tag

    value = not running["value"]
    response = writable_config.patch(
        path, json={"memory": {"save_on_events": value}}, headers={"If-Match": tag}
    )
    assert response.status_code == 200, response.text
    change = response.json()["changes"][0]
    assert change["key"] == key
    assert change["stored_value"] is value
    assert change["effective_value"] is running["value"]
    assert change["restart_required"] is True
    current = writable_config.get(path)
    current_row = next(row for row in current.json()["options"] if row["key"] == key)
    assert current_row == {**running, "pending_value": value}
    response = writable_config.patch(
        path,
        json={"memory": {"save_on_events": None}},
        headers={"If-Match": current.headers["ETag"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["changes"][0]["stored_value"] is None


# Removal-as-unit tests submit the kind plus the option keys the snapshot
# reports for the entry; the helper below fetches those rows over HTTP.


def _null_all_backend_options(client, backend_id: str) -> dict:
    """Null kind plus every option the snapshot reports for that entry.

    Only keys the entry's kind accepts are submitted: writes are strict per
    kind, so nulling cross-kind request keys would be rejected instead of
    dropping the managed contribution as a unit. The reported keys are
    kind-compatible by construction.
    """
    payload = client.get("system/config")
    assert payload.status_code == 200, payload.text
    keys = ["kind"] + sorted(
        {
            row["key"][-1]
            for row in payload.json()["options"]
            if row.get("backend_id") == backend_id and row["key"]
        }
    )
    return {"backends": [{"id": backend_id, **{key: None for key in keys}}]}


def _configured_backend_ids(client) -> set[str]:
    config = client.get("system/config")
    assert config.status_code == 200, config.text
    ids = {row["backend_id"] for row in config.json()["options"] if row.get("backend_id")}
    running = client.get("backends")
    if running.status_code == 200:
        ids |= {entry["id"] for entry in running.json().get("backends", [])}
    return ids


def _fresh_backend_id(client, prefix: str) -> str:
    ids = _configured_backend_ids(client)
    candidate = prefix
    suffix = 1
    while candidate in ids:
        suffix += 1
        candidate = f"{prefix}-{suffix}"
    return candidate


def _unused_backend_id(client) -> str:
    return _fresh_backend_id(client, "conformance-created")


def _backend_rows(payload: dict, backend_id: str) -> list[dict]:
    return [row for row in payload["options"] if row.get("backend_id") == backend_id]


def _backend_without_managed_contribution(payload: dict) -> str | None:
    """A configured backend whose options no managed value or pending change touches."""
    by_backend: dict[str, list[dict]] = {}
    for row in payload["options"]:
        backend_id = row.get("backend_id")
        if backend_id is not None:
            by_backend.setdefault(backend_id, []).append(row)
    for backend_id, rows in sorted(by_backend.items()):
        if any("pending_value" in row or row["source"] == "managed" for row in rows):
            continue
        return backend_id
    return None


def test_patch_system_config_creates_a_backend_entry(writable_config) -> None:
    """A patch with an unused id and a kind creates a managed entry staged for restart."""
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    backend_id = _unused_backend_id(writable_config)

    # A new id that carries settings but no kind is rejected and changes nothing.
    missing_kind = writable_config.patch(
        "system/config",
        json={"backends": [{"id": backend_id, "model": "rejected"}]},
        headers={"If-Match": tag},
    )
    assert missing_kind.status_code == 400, missing_kind.text
    assert missing_kind.json()["code"] == "validation_error"
    assert "kind" in json.dumps(missing_kind.json()["errors"])
    assert writable_config.get("system/config").headers["ETag"] == tag

    response = writable_config.patch(
        "system/config",
        json={"backends": [{"id": backend_id, "kind": "ollama"}]},
        headers={"If-Match": tag},
    )
    assert response.status_code == 200, response.text
    new_tag = response.headers["ETag"]
    assert new_tag != tag
    result = response.json()
    jsonschema.validate(
        result, _load_schema("system_config_patch_result"), registry=SCHEMA_REGISTRY
    )
    changes = result["changes"]
    assert changes, "creating a backend must report the staged options"
    for change in changes:
        assert change["backend_id"] == backend_id, change
        assert change["restart_required"] is True, change
    kind_change = next((change for change in changes if change["key"] == ["kind"]), None)
    assert kind_change is not None, changes
    assert kind_change["stored_value"] == "ollama"

    staged = writable_config.get("system/config")
    assert staged.headers["ETag"] == new_tag
    rows = _backend_rows(staged.json(), backend_id)
    assert rows, "the created backend must appear in the snapshot"
    kind_row = next(row for row in rows if row["key"] == ["kind"])
    assert kind_row["pending_value"] == "ollama"

    # Cleanup: the managed entry is removed again as a unit.
    removal = writable_config.patch(
        "system/config",
        json=_null_all_backend_options(writable_config, backend_id),
        headers={"If-Match": new_tag},
    )
    assert removal.status_code == 200, removal.text
    after = writable_config.get("system/config")
    assert not _backend_rows(after.json(), backend_id)


def test_patch_system_config_removes_a_managed_only_backend_entry(writable_config) -> None:
    """Nulling every option of an entry only the managed layer supplies removes it."""
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    backend_id = _unused_backend_id(writable_config)

    created = writable_config.patch(
        "system/config",
        json={"backends": [{"id": backend_id, "kind": "llamacpp"}]},
        headers={"If-Match": tag},
    )
    assert created.status_code == 200, created.text
    created_tag = created.headers["ETag"]

    staged = writable_config.get("system/config")
    rows = _backend_rows(staged.json(), backend_id)
    assert rows, "the created backend must appear in the snapshot"
    for row in rows:
        assert row["value"] is None, row
        assert "pending_value" in row, row

    removal = writable_config.patch(
        "system/config",
        json=_null_all_backend_options(writable_config, backend_id),
        headers={"If-Match": created_tag},
    )
    assert removal.status_code == 200, removal.text
    assert removal.headers["ETag"] != created_tag
    result = removal.json()
    jsonschema.validate(
        result, _load_schema("system_config_patch_result"), registry=SCHEMA_REGISTRY
    )
    changes = result["changes"]
    assert changes, "removing the entry must report the staged removals"
    for change in changes:
        assert change["backend_id"] == backend_id, change
        assert change["stored_value"] is None, change
        assert change["restart_required"] is True, change

    after = writable_config.get("system/config")
    assert not _backend_rows(after.json(), backend_id), (
        "the entry must be gone from the managed layer"
    )


def test_patch_system_config_backend_removal_falls_back_to_other_sources(
    writable_config,
) -> None:
    """Removing managed options of a defaults-supplied backend keeps it configured."""
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    backend_id = _backend_without_managed_contribution(baseline.json())
    assert backend_id is not None, "a backend without managed contribution is required"
    rows_before = _backend_rows(baseline.json(), backend_id)
    assert rows_before, backend_id

    # Stage a managed value so the entry has a managed contribution to remove.
    staged = writable_config.patch(
        "system/config",
        json={"backends": [{"id": backend_id, "enabled": False}]},
        headers={"If-Match": tag},
    )
    assert staged.status_code == 200, staged.text
    staged_tag = staged.headers["ETag"]
    assert staged_tag != tag
    assert any(change.get("backend_id") == backend_id for change in staged.json()["changes"]), (
        staged.json()
    )
    staged_rows = _backend_rows(writable_config.get("system/config").json(), backend_id)
    enabled_row = next(row for row in staged_rows if row["key"] == ["enabled"])
    assert enabled_row["pending_value"] is False, enabled_row

    # Nulling every option key removes the managed contribution as a unit.
    removal = writable_config.patch(
        "system/config",
        json=_null_all_backend_options(writable_config, backend_id),
        headers={"If-Match": staged_tag},
    )
    assert removal.status_code == 200, removal.text
    assert removal.headers["ETag"] != staged_tag
    changes = removal.json()["changes"]
    assert changes, "the staged managed value must be removed"
    assert any(
        change.get("backend_id") == backend_id
        and change["key"] == ["enabled"]
        and change["stored_value"] is None
        for change in changes
    ), changes

    after = writable_config.get("system/config")
    rows_after = _backend_rows(after.json(), backend_id)
    assert rows_after, "the backend must remain configured from the other sources"
    assert rows_after == rows_before, (
        f"only managed settings should be removed: {rows_after!r} != {rows_before!r}"
    )


def test_patch_system_config_removing_nothing_is_a_noop(writable_config) -> None:
    """Nulling options of an id with no managed contribution changes nothing."""
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    # A fresh id is supplied by nothing: no running backend, no configuration
    # option and therefore no managed contribution to remove.
    backend_id = _fresh_backend_id(writable_config, "conformance-noop")
    assert backend_id not in _configured_backend_ids(writable_config)

    response = writable_config.patch(
        "system/config",
        json=_null_all_backend_options(writable_config, backend_id),
        headers={"If-Match": tag},
    )
    assert response.status_code == 200, response.text
    assert response.headers["ETag"] == tag, "a no-op must keep the revision"
    assert response.json() == {"changes": []}, response.json()

    after = writable_config.get("system/config")
    assert after.headers["ETag"] == tag
    assert after.json() == baseline.json()


# ---------------------------------------------------------------------------
# Disposable regular-server fixture: tolerated backend configuration and seeds.
#
# The documented, opt-in launcher starts a regular server whose managed file
# carries a missing supported kind and opaque entries, runs these checks, then
# restarts the server against the same data directory and runs them again:
#
#     AODEV_CONFORMANCE_CONFIG_SEED=1 uv run python scripts/conformance_py.py
#
# Startup and restart are orchestrated by the launcher, outside these HTTP-only
# tests. Raw preservation of the opaque fixture values on disk is verified in
# the Python server tests; these checks observe only the HTTP projection.
# ---------------------------------------------------------------------------

SEED_FIXTURE_PHASE = "CONFORMANCE_CONFIG_SEED_PHASE"
SEED_FIXTURE_WRITE_SKIP = "set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server"
# Fixture entries that must stay inert: one with an unregistered kind and one
# known-kind entry carrying an unrecognized option. Neither is ever projected
# or editable through PATCH.
OPAQUE_BACKEND_IDS = ("quantum-future", "ollama-future")
# Unknown fixture configuration outside the backend array.
OPAQUE_KEY_PATHS = (("future_section", "opaque_key"), ("server", "future_option"))
# The fixture represents every registered kind but this one, so regular serve
# with saving enabled seeds exactly one disabled entry for it.
SEEDED_BACKEND_ID = "openrouter"


def _seed_fixture_phase() -> str:
    phase = os.environ.get(SEED_FIXTURE_PHASE)
    if phase not in {"started", "restarted"}:
        pytest.skip("requires the documented config-seed fixture launcher")
    return phase


def _assert_opaque_rows_absent(payload: dict) -> None:
    for option in payload["options"]:
        assert option.get("backend_id") not in OPAQUE_BACKEND_IDS, option
        assert tuple(option["key"]) not in OPAQUE_KEY_PATHS, option
        assert option["key"][:1] != ["future_section"], option


def test_system_config_fixture_opaque_configuration_is_not_projected(base_url: str) -> None:
    """Unknown sections, keys and inert entries never create option rows."""
    _seed_fixture_phase()
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    payload = response.json()
    jsonschema.validate(payload, CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)
    _assert_opaque_rows_absent(payload)
    # Supported options stay visible alongside the omitted opaque content.
    keys = {tuple(row["key"]) for row in payload["options"] if row.get("backend_id") is None}
    assert ("server", "port") in keys
    listed = _get(base_url, "/backends")
    assert listed.status_code == 200, listed.text
    listed_ids = {entry["id"] for entry in listed.json()["backends"]}
    assert listed_ids.isdisjoint(OPAQUE_BACKEND_IDS), listed_ids


def test_system_config_fixture_unrelated_patch_succeeds(writable_config) -> None:
    """An unrelated supported edit succeeds while opaque rows stay absent."""
    _seed_fixture_phase()
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip(SEED_FIXTURE_WRITE_SKIP)
    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    palette = next(
        row for row in baseline.json()["options"] if row["key"] == ["server", "web_palette"]
    )
    staged = next(value for value in ("blue", "brown", "sand") if value != palette["value"])
    response = writable_config.patch(
        "system/config", json={"server": {"web_palette": staged}}, headers={"If-Match": tag}
    )
    assert response.status_code == 200, response.text
    assert response.headers["ETag"] != tag
    current = writable_config.get("system/config")
    assert current.status_code == 200, current.text
    jsonschema.validate(current.json(), CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)
    _assert_opaque_rows_absent(current.json())


def test_system_config_fixture_unsupported_patch_is_rejected(writable_config) -> None:
    """Edits targeting an inert entry or unsupported fields fail without a write."""
    _seed_fixture_phase()
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip(SEED_FIXTURE_WRITE_SKIP)
    baseline = writable_config.get("system/config")
    assert baseline.status_code == 200, baseline.text
    tag = baseline.headers["ETag"]
    for edits in (
        # Replace, enable, update or remove an unsupported entry.
        {"backends": [{"id": "quantum-future", "enabled": False}]},
        {"backends": [{"id": "ollama-future", "enabled": None}]},
        # Unknown kinds and unknown options, including one submitted as null.
        {"backends": [{"id": "stub", "kind": "quantum"}]},
        {"backends": [{"id": "stub", "future_knob": None}]},
    ):
        response = writable_config.patch("system/config", json=edits, headers={"If-Match": tag})
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
    after = writable_config.get("system/config")
    assert after.headers["ETag"] == tag, "a rejected patch must keep the revision"
    assert after.json() == baseline.json(), "a rejected patch must change nothing"


def test_system_config_fixture_seeded_entry_is_disabled(base_url: str) -> None:
    """The seed for the missing kind is disabled; after restart it is managed."""
    phase = _seed_fixture_phase()
    body = _info(base_url)
    if not _supports_configuration(body):
        pytest.skip("server does not advertise system-configuration capability")
    response = _get(base_url, "/system/config")
    assert response.status_code == 200, response.text
    payload = response.json()
    jsonschema.validate(payload, CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)
    rows = [row for row in payload["options"] if row.get("backend_id") == SEEDED_BACKEND_ID]
    assert rows, "startup must seed an entry for the missing kind"
    kind = next(row for row in rows if row["key"] == ["kind"])
    assert kind["value"] == SEEDED_BACKEND_ID, kind
    enabled = next(row for row in rows if row["key"] == ["enabled"])
    assert enabled["value"] is False, enabled
    components = payload.get("components") or []
    assert any(
        entry["backend_id"] == SEEDED_BACKEND_ID and entry["state"] == "disabled"
        for entry in components
    ), components
    if phase == "restarted":
        # A later restart reads the saved seed from the managed file.
        assert kind["source"] == "managed", kind
        assert enabled["source"] == "managed", enabled
    # A kind the fixture already represents receives no additional seed.
    assert all(row.get("backend_id") != "reflection" for row in payload["options"])
