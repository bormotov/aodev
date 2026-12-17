"""HTTP conformance for a disposable OpenCode profile.

The launcher starts a regular server with a legacy managed file, then restarts
it with the same data directory after the HTTP staging checks.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator

import httpx
import jsonschema
import pytest
from conftest import auth_headers
from test_agents import assert_json, assert_problem, create_agent, create_session
from test_system_configuration import CONFIG_SCHEMA, SCHEMA_REGISTRY, _load_schema

PHASE = "CONFORMANCE_OPENCODE_PHASE"
CAPABILITY = "opencode-backend"
BACKEND_ID = "opencode-staged"
DEFAULT_MODEL = "fixture/Default"
SELECTED_MODEL = "fixture/Alternate"
DEFAULT_BASE_URL = "https://opencode.ai/inference"
ENV_KEY = "OPENCODE_API_KEY"
DIRECT_KEY = "CONFORMANCE_OPENCODE_DIRECT_KEY"
REDACTED = "[redacted]"
CALL_ID = "call_opencode_fixture"
FIXTURE_URL_ENV = "CONFORMANCE_OPENCODE_FIXTURE_URL"
TURN_SCHEMA = _load_schema("turn")
EVENT_SCHEMA = _load_schema("event")


@pytest.fixture
def opencode_client(base_url: str) -> Iterator[httpx.Client]:
    if os.environ.get(PHASE) not in {"legacy", "restarted"}:
        pytest.skip("requires a disposable OpenCode profile")
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        yield client


def _capabilities(client: httpx.Client) -> set[str]:
    return set(assert_json(client.get("/info"), 200, "info")["capabilities"])


def _require(client: httpx.Client, *capabilities: str) -> None:
    missing = set(capabilities) - _capabilities(client)
    if missing:
        pytest.skip(f"server does not advertise {', '.join(sorted(missing))}")


def _legacy_phase() -> None:
    if os.environ[PHASE] != "legacy":
        pytest.skip("requires the first startup with a legacy managed file")


def _restarted_phase() -> None:
    if os.environ[PHASE] != "restarted":
        pytest.skip("requires the server to have restarted after staging")


def _options(response: httpx.Response) -> dict:
    assert response.status_code == 200, response.text
    document = response.json()
    jsonschema.validate(document, CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)
    return {
        tuple(option["key"]): option
        for option in document["options"]
        if option.get("backend_id") == BACKEND_ID
    }


def _assert_masked(response: httpx.Response) -> None:
    assert all(os.environ[key] not in response.text for key in (DIRECT_KEY, ENV_KEY))


def _listed_opencode_ids(client: httpx.Client) -> list[str]:
    listed = client.get("/backends")
    assert listed.status_code == 200, listed.text
    return [backend["id"] for backend in listed.json()["backends"] if backend["kind"] == "opencode"]


def test_opencode_discoverable_before_configuration(opencode_client: httpx.Client) -> None:
    _legacy_phase()
    legacy = assert_json(opencode_client.get("/backends/legacy-stub"), 200, "backend")
    assert legacy["kind"] == "stub"
    assert BACKEND_ID not in _listed_opencode_ids(opencode_client)
    capabilities = _capabilities(opencode_client)
    assert CAPABILITY in capabilities
    assert {"system-configuration", "system-configuration-write", "agents"} <= capabilities


def test_opencode_stage_backend_by_revision(opencode_client: httpx.Client) -> None:
    _legacy_phase()
    client = opencode_client
    _require(client, CAPABILITY, "system-configuration-write")
    baseline = client.get("/system/config")
    assert _options(baseline) == {}
    revision = baseline.headers["ETag"]
    assert revision.startswith('"') and revision.endswith('"')

    entry = {
        "id": BACKEND_ID,
        "kind": "opencode",
        "model": DEFAULT_MODEL,
        "base_url": DEFAULT_BASE_URL,
    }
    invalid = client.patch(
        "/system/config",
        json={"backends": [entry]},
        headers={"If-Match": revision},
    )
    assert_problem(invalid, 400, "validation_error")
    unchanged = client.get("/system/config")
    assert unchanged.headers["ETag"] == revision
    assert _options(unchanged) == {}

    entry.update(api_key=os.environ[DIRECT_KEY], api_key_env=ENV_KEY)
    staged = client.patch(
        "/system/config",
        json={"backends": [entry]},
        headers={"If-Match": revision},
    )
    _assert_masked(staged)
    assert staged.status_code == 200, staged.text
    assert staged.headers["ETag"] != revision
    changes = {
        tuple(change["key"]): change
        for change in staged.json()["changes"]
        if change.get("backend_id") == BACKEND_ID
    }
    expected = {
        ("kind",): "opencode",
        ("model",): DEFAULT_MODEL,
        ("base_url",): DEFAULT_BASE_URL,
        ("api_key",): REDACTED,
        ("api_key_env",): ENV_KEY,
    }
    pending = client.get("/system/config")
    _assert_masked(pending)
    assert pending.headers["ETag"] == staged.headers["ETag"]
    options = _options(pending)
    for key, value in expected.items():
        assert changes[key]["stored_value"] == options[key]["pending_value"] == value
        assert changes[key]["restart_required"] is True
        assert options[key]["value"] is None

    assert BACKEND_ID not in _listed_opencode_ids(client)
    assert_problem(client.get(f"/backends/{BACKEND_ID}"), 404, "backend_not_found")


def test_opencode_backend_appears_after_restart(opencode_client: httpx.Client) -> None:
    _restarted_phase()
    client = opencode_client
    _require(client, CAPABILITY, "system-configuration")
    assert BACKEND_ID in _listed_opencode_ids(client)
    backend = assert_json(client.get(f"/backends/{BACKEND_ID}"), 200, "backend")
    assert (backend["kind"], backend["model"]) == ("opencode", DEFAULT_MODEL)
    config = client.get("/system/config")
    _assert_masked(config)
    options = _options(config)
    assert options[("kind",)]["value"] == "opencode"
    assert options[("model",)]["value"] == DEFAULT_MODEL
    assert options[("base_url",)]["value"] == DEFAULT_BASE_URL
    assert options[("api_key",)]["value"] == REDACTED
    assert options[("api_key_env",)]["value"] == ENV_KEY
    assert all("pending_value" not in option for option in options.values())


@pytest.fixture
def fixture_client(opencode_client: httpx.Client) -> Iterator[httpx.Client]:
    _restarted_phase()
    _require(opencode_client, CAPABILITY, "agents")
    fixture_url = os.environ.get(FIXTURE_URL_ENV)
    if not fixture_url:
        pytest.skip("requires a deterministic OpenCode upstream")
    with httpx.Client(base_url=fixture_url, timeout=10) as client:
        yield client


def _upstream_state(client: httpx.Client) -> dict:
    response = client.get("/__fixture/requests")
    assert response.status_code == 200, response.text
    return response.json()


def _upstream_requests(client: httpx.Client) -> list[list[str]]:
    return _upstream_state(client)["requests"]


def test_opencode_catalog_and_readiness(
    opencode_client: httpx.Client, fixture_client: httpx.Client
) -> None:
    client = opencode_client
    path = f"/backends/{BACKEND_ID}"
    assert "backend-model-catalog" in _capabilities(client)
    backend = assert_json(client.get(path), 200, "backend")
    assert backend["supports_model_catalog"] is True
    catalog = assert_json(client.get(f"{path}/models"), 200, "backend_model_catalog")
    assert [model["id"] for model in catalog["models"]] == [SELECTED_MODEL, DEFAULT_MODEL]

    before = len(_upstream_requests(fixture_client))
    probe = client.post(f"{path}/check")
    _assert_masked(probe)
    assert probe.status_code == 200, probe.text
    assert probe.json()["ok"] is True
    assert sorted(_upstream_requests(fixture_client)[before:]) == [
        ["GET", "/inference/v1/models"],
    ]


def _run_fixture_turn(client: httpx.Client, text: str) -> tuple[dict, list[dict]]:
    agent = create_agent(client, BACKEND_ID, model=SELECTED_MODEL)
    session = create_session(client, agent_id=agent["id"])
    assert session["agent"]["model"] == SELECTED_MODEL
    turns = f"/sessions/{session['id']}/turns"
    started = client.post(turns, json={"text": text})
    assert started.status_code == 202, started.text
    path = f"{turns}/{started.json()['id']}"
    stream = client.get(f"{path}/events", timeout=30)
    _assert_masked(stream)
    assert stream.status_code == 200, stream.text
    events = [json.loads(line[5:]) for line in stream.text.splitlines() if line.startswith("data:")]
    for event in events:
        jsonschema.validate(event, EVENT_SCHEMA, registry=SCHEMA_REGISTRY)

    fetched = client.get(path)
    _assert_masked(fetched)
    assert fetched.status_code == 200, fetched.text
    turn = fetched.json()
    jsonschema.validate(turn, TURN_SCHEMA, registry=SCHEMA_REGISTRY)
    terminal = [
        event
        for event in events
        if event["type"] in {"turn.finished", "turn.failed", "turn.cancelled"}
    ]
    assert len(terminal) == 1
    assert terminal[0]["type"] == f"turn.{turn['status']}"
    assert terminal[0]["turn"]["id"] == turn["id"]
    return turn, events


def test_opencode_streamed_tool_round_trip(
    opencode_client: httpx.Client, fixture_client: httpx.Client
) -> None:
    state_before = _upstream_state(fixture_client)
    before = len(state_before["requests"])
    sessions_before = len(state_before["chat_sessions"])
    turn, events = _run_fixture_turn(opencode_client, "List the fixture workspace.")
    assert turn["status"] == "finished", turn
    types = [event["type"] for event in events]
    assert types.index("tool.called") < types.index("tool.returned") < types.index("turn.finished")
    called = events[types.index("tool.called")]
    assert called["tool_call"] == {"id": CALL_ID, "name": "ls", "arguments": {"path": "."}}
    assert events[types.index("tool.returned")]["tool_call_id"] == CALL_ID
    deltas = [(event["part"], event["text"]) for event in events if event["type"] == "model.delta"]
    assert ("reasoning", "Checking the workspace.") in deltas
    assert ("text", "The fixture file is present.") in deltas
    responses = [event["message"] for event in events if event["type"] == "model.responded"]
    assert len(responses) == 2
    final = responses[-1]["generation"]
    assert (final["model"], final["finish_reason"]) == (SELECTED_MODEL, "stop")
    assert final["usage"] == {"prompt_tokens": 12, "completion_tokens": 6}
    state = _upstream_state(fixture_client)
    new_requests = state["requests"][before:]
    assert [path for method, path in new_requests if method == "POST"] == [
        "/inference/openai/v1/chat/completions"
    ] * 2, new_requests
    sessions = state["chat_sessions"][sessions_before:]
    assert len(sessions) == 2
    assert sessions[0] and sessions[0] == sessions[1]


def test_opencode_terminal_stream_error(
    opencode_client: httpx.Client, fixture_client: httpx.Client
) -> None:
    before = len(_upstream_requests(fixture_client))
    turn, events = _run_fixture_turn(opencode_client, "Trigger the fixture stream error.")
    assert (turn["status"], turn["reason"], turn["error_kind"]) == (
        "failed",
        "backend_error",
        "rate_limited",
    )
    assert not any(
        event["type"] in {"tool.called", "tool.returned", "model.responded"} for event in events
    )
    assert "upstream error body must stay private" not in json.dumps([turn, events])
    assert [
        path for method, path in _upstream_requests(fixture_client)[before:] if method == "POST"
    ] == ["/inference/openai/v1/chat/completions"]
