"""HTTP conformance for the opt-in ``reflection`` backend kind.

Every check is capability-gated and runs only when a deterministic Reflection
fixture is available. The fixture profile must set
``CONFORMANCE_REFLECTION_FIXTURE_URL`` to the fixture's base URL (the
equivalent of ``https://api.reflection.ai/openai/v1``), expose a configured
``reflection`` backend on the server against that fixture, and provide
``REFLECTION_API_KEY`` in the server's environment. The managed-configuration
staging check additionally requires ``CONFORMANCE_CONFIG_WRITE=1`` (a
disposable regular server), matching the other configuration write checks.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import httpx
import jsonschema
import pytest
from conftest import auth_headers, settings_write_url
from test_agents import assert_json, assert_problem, create_agent, create_session
from test_system_configuration import CONFIG_SCHEMA, SCHEMA_REGISTRY

FIXTURE_URL_ENV = "CONFORMANCE_REFLECTION_FIXTURE_URL"
CREDENTIAL_ENV = "REFLECTION_API_KEY"
STAGED_BACKEND_ID = "reflection-staged"
MERGE_PATCH = {"Content-Type": "application/merge-patch+json"}

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
TURN_SCHEMA = json.loads((SCHEMAS / "turn.json").read_text())
EVENT_SCHEMA = json.loads((SCHEMAS / "event.json").read_text())

# Deterministic expectations of the fixture served by scripts/conformance_py.py.
TOOL_NAME = "reflection_lookup"
CALL_ID = "call_fixture_1"
REASONING_TEXT = "Considering the request."
FIRST_TEXT = "Looking that up."
FINAL_TEXT = "The lookup completed."


@pytest.fixture
def reflection_client(base_url: str) -> Iterator[httpx.Client]:
    if not os.environ.get(FIXTURE_URL_ENV):
        pytest.skip("requires a deterministic Reflection fixture")
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        yield client


def _capabilities(client: httpx.Client) -> set[str]:
    info = assert_json(client.get("/info"), 200, "info")
    return set(info["capabilities"])


def _reflection_backends(client: httpx.Client) -> list[dict]:
    response = client.get("/backends")
    assert response.status_code == 200, response.text
    return [
        backend for backend in response.json()["backends"] if backend.get("kind") == "reflection"
    ]


def test_stage_reflection_backend_by_revision(reflection_client: httpx.Client) -> None:
    """A named Reflection backend stages by revision and reads back as an env reference."""
    if "system-configuration-write" not in _capabilities(reflection_client):
        pytest.skip("server does not advertise system-configuration-write")
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") != "1":
        pytest.skip("set CONFORMANCE_CONFIG_WRITE=1 for a disposable regular server")

    secret = os.environ.get(CREDENTIAL_ENV)
    direct_secret = f"reflection-conformance-{uuid4().hex}"
    entry = {
        "id": STAGED_BACKEND_ID,
        "kind": "reflection",
        "api_key": direct_secret,
        "api_key_env": CREDENTIAL_ENV,
    }

    baseline = reflection_client.get("system/config")
    assert baseline.status_code == 200, baseline.text
    jsonschema.validate(baseline.json(), CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)
    tag = baseline.headers["ETag"]
    assert tag.startswith('"') and tag.endswith('"')

    # Kind-specific validation rejects a wrong option and an unset credential
    # reference without changing the managed revision.
    for invalid in (
        {"id": STAGED_BACKEND_ID, "kind": "reflection", "n_ctx": 4096},
        {"id": STAGED_BACKEND_ID, "kind": "reflection", "api_key_env": f"UNSET_{uuid4().hex}"},
    ):
        response = reflection_client.patch(
            "system/config", json={"backends": [invalid]}, headers={"If-Match": tag}
        )
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "validation_error"
        assert response.json()["errors"]
        assert direct_secret not in response.text
        if secret:
            assert secret not in response.text
        assert reflection_client.get("system/config").headers["ETag"] == tag

    response = reflection_client.patch(
        "system/config", json={"backends": [entry]}, headers={"If-Match": tag}
    )
    assert response.status_code == 200, response.text
    assert direct_secret not in response.text
    if secret:
        assert secret not in response.text
    new_tag = response.headers["ETag"]
    assert new_tag != tag
    changes = {
        (tuple(row["key"]), row.get("backend_id")): row for row in response.json()["changes"]
    }
    kind = changes[("kind",), STAGED_BACKEND_ID]
    assert kind["stored_value"] == "reflection"
    assert kind["restart_required"] is True
    credential = changes[("api_key_env",), STAGED_BACKEND_ID]
    assert credential["stored_value"] == CREDENTIAL_ENV
    assert credential["restart_required"] is True
    direct = changes[("api_key",), STAGED_BACKEND_ID]
    assert direct["stored_value"] == "[redacted]"
    assert direct["restart_required"] is True

    current = reflection_client.get("system/config")
    assert current.status_code == 200, current.text
    jsonschema.validate(current.json(), CONFIG_SCHEMA, registry=SCHEMA_REGISTRY)
    assert direct_secret not in current.text
    if secret:
        assert secret not in current.text
    options = {
        tuple(option["key"]): option
        for option in current.json()["options"]
        if option.get("backend_id") == STAGED_BACKEND_ID
    }
    # Reads expose the environment variable name, never the resolved secret.
    assert options[("api_key_env",)]["pending_value"] == CREDENTIAL_ENV
    assert options[("api_key",)]["pending_value"] == "[redacted]"
    assert options[("kind",)]["pending_value"] == "reflection"

    # Omitting api_key during an unrelated update preserves the staged secret.
    preserve = reflection_client.patch(
        "system/config",
        json={"backends": [{"id": STAGED_BACKEND_ID, "model": "fixture-model"}]},
        headers={"If-Match": new_tag},
    )
    assert preserve.status_code == 200, preserve.text
    assert direct_secret not in preserve.text
    new_tag = preserve.headers["ETag"]
    preserved = reflection_client.get("system/config")
    assert preserved.status_code == 200, preserved.text
    assert direct_secret not in preserved.text
    preserved_options = {
        tuple(option["key"]): option
        for option in preserved.json()["options"]
        if option.get("backend_id") == STAGED_BACKEND_ID
    }
    assert preserved_options[("api_key",)]["pending_value"] == "[redacted]"

    # An explicit null clears the direct secret and exposes only its unset state.
    clear = reflection_client.patch(
        "system/config",
        json={"backends": [{"id": STAGED_BACKEND_ID, "api_key": None}]},
        headers={"If-Match": new_tag},
    )
    assert clear.status_code == 200, clear.text
    assert direct_secret not in clear.text
    clear_tag = clear.headers["ETag"]
    cleared = reflection_client.get("system/config")
    assert cleared.status_code == 200, cleared.text
    assert direct_secret not in cleared.text
    cleared_options = {
        tuple(option["key"]): option
        for option in cleared.json()["options"]
        if option.get("backend_id") == STAGED_BACKEND_ID
    }
    assert cleared_options.get(("api_key",), {}).get("pending_value") is None
    clear_change = next(
        row
        for row in clear.json()["changes"]
        if tuple(row["key"]) == ("api_key",) and row.get("backend_id") == STAGED_BACKEND_ID
    )
    assert clear_change["stored_value"] is None

    stale = reflection_client.patch(
        "system/config", json={"backends": [entry]}, headers={"If-Match": tag}
    )
    assert_problem(stale, 412, "config_conflict")
    assert reflection_client.get("system/config").headers["ETag"] == clear_tag


def test_reflection_catalog_binds_agent_model(reflection_client: httpx.Client) -> None:
    """A model from the live Reflection catalog binds to an Agent over existing routes."""
    capabilities = _capabilities(reflection_client)
    for capability in ("backend-model-catalog", "agents"):
        if capability not in capabilities:
            pytest.skip(f"server does not advertise {capability}")

    backends = _reflection_backends(reflection_client)
    assert backends, "fixture profile must expose a configured reflection backend"
    backend = backends[0]
    assert backend.get("supports_model_catalog") is True, backend

    catalog = assert_json(
        reflection_client.get(f"/backends/{backend['id']}/models"),
        200,
        "backend_model_catalog",
    )
    model_ids = [model["id"] for model in catalog["models"]]
    assert model_ids == sorted(set(model_ids))
    if not model_ids:
        pytest.fail("Reflection fixture must provide at least one catalog model")

    # Exact provider IDs survive the round trip through the catalog untouched.
    # The fixture answers the provider's GET /models shape (OpenAI-style data).
    fixture_url = os.environ[FIXTURE_URL_ENV].rstrip("/")
    with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
        provider = fixture.get("/models")
        assert provider.status_code == 200, provider.text
        expected = sorted({model["id"] for model in provider.json()["data"]})
    assert model_ids == expected

    selected = model_ids[0]
    agent = create_agent(reflection_client, backend["id"], model=selected)
    assert agent["model"] == selected
    session = create_session(reflection_client, agent_id=agent["id"])
    assert session["agent"]["model"] == selected

    rebound = create_agent(reflection_client, backend["id"])
    patched = assert_json(
        reflection_client.patch(
            settings_write_url(reflection_client, f"/agents/{rebound['id']}"),
            json={"model": selected},
            headers=MERGE_PATCH,
        ),
        200,
        "agent",
    )
    assert patched["model"] == selected

    missing = reflection_client.post(
        settings_write_url(reflection_client, "/agents"),
        json={
            "name": f"Missing {uuid4().hex}",
            "backend_id": backend["id"],
            "model": uuid4().hex,
        },
    )
    assert_problem(missing, 400, "validation_error")
    assert "model" in missing.json()["errors"]

    assert reflection_client.post(f"/agents/{agent['id']}/archive").status_code == 200
    assert reflection_client.post(f"/agents/{rebound['id']}/archive").status_code == 200


def _run_turn(client: httpx.Client, session_id: str, text: str) -> tuple[dict, list[dict]]:
    """Start a turn, replay its full event stream and return it with the events."""
    response = client.post(f"/sessions/{session_id}/turns", json={"text": text})
    assert response.status_code == 202, response.text
    started = response.json()
    jsonschema.validate(started, TURN_SCHEMA, registry=SCHEMA_REGISTRY)
    assert started["status"] == "running"

    streamed = client.get(f"/sessions/{session_id}/turns/{started['id']}/events", timeout=30.0)
    assert streamed.status_code == 200, streamed.text
    events = [
        json.loads(line[5:]) for line in streamed.text.splitlines() if line.startswith("data:")
    ]
    for event in events:
        jsonschema.validate(event, EVENT_SCHEMA, registry=SCHEMA_REGISTRY)

    fetched = client.get(f"/sessions/{session_id}/turns/{started['id']}")
    assert fetched.status_code == 200, fetched.text
    turn = fetched.json()
    jsonschema.validate(turn, TURN_SCHEMA, registry=SCHEMA_REGISTRY)
    assert turn["status"] == "finished", streamed.text
    assert any(event["type"] == "turn.finished" for event in events), streamed.text
    assert not any(event["type"] in {"turn.failed", "turn.cancelled"} for event in events), (
        streamed.text
    )
    return turn, events


def _parts_text(message: dict, part_type: str) -> list[str]:
    return [part["text"] for part in message["content"] if part.get("type") == part_type]


def test_reflection_turn_tool_round_trip_and_follow_up(
    reflection_client: httpx.Client,
) -> None:
    """A turn streams reasoning and text, runs a tool, and a follow-up reloads history."""
    capabilities = _capabilities(reflection_client)
    for capability in ("backend-model-catalog", "agents"):
        if capability not in capabilities:
            pytest.skip(f"server does not advertise {capability}")

    backends = _reflection_backends(reflection_client)
    assert backends, "fixture profile must expose a configured reflection backend"
    backend = backends[0]

    catalog = assert_json(
        reflection_client.get(f"/backends/{backend['id']}/models"),
        200,
        "backend_model_catalog",
    )
    model_ids = [model["id"] for model in catalog["models"]]
    if not model_ids:
        pytest.fail("Reflection fixture must provide at least one catalog model")
    selected = model_ids[0]
    # The turn must prove catalog selection, not fall back to the default model.
    assert selected != backend.get("model"), backend

    agent = create_agent(reflection_client, backend["id"], model=selected)
    session = create_session(reflection_client, agent_id=agent["id"])
    session_id = session["id"]

    fixture_url = os.environ[FIXTURE_URL_ENV].rstrip("/")
    credential = os.environ.get(CREDENTIAL_ENV)
    expected_auth = f"Bearer {credential}" if credential else None
    message_schema = json.loads((SCHEMAS / "message.json").read_text())

    with httpx.Client(base_url=fixture_url, timeout=10) as fixture:
        marker = len(fixture.get("/requests").json()["requests"])

        turn, events = _run_turn(reflection_client, session_id, "list the fixture")

        deltas = [event for event in events if event["type"] == "model.delta"]
        assert any(
            delta.get("part") == "reasoning" and REASONING_TEXT in delta.get("text", "")
            for delta in deltas
        ), events
        assert any(
            delta.get("part") == "text" and FIRST_TEXT in delta.get("text", "") for delta in deltas
        ), events
        assert any(
            delta.get("part") == "text" and FINAL_TEXT in delta.get("text", "") for delta in deltas
        ), events

        kinds = [event["type"] for event in events]
        assert (
            kinds.index("tool.called") < kinds.index("tool.returned") < kinds.index("turn.finished")
        ), kinds
        called = events[kinds.index("tool.called")]
        assert called["tool_call"] == {
            "id": CALL_ID,
            "name": TOOL_NAME,
            "arguments": {"query": "fixture"},
        }
        assert events[kinds.index("tool.returned")]["tool_call_id"] == CALL_ID

        listing = reflection_client.get(f"/sessions/{session_id}/messages")
        assert listing.status_code == 200, listing.text
        messages = listing.json()["items"]
        for message in messages:
            jsonschema.validate(message, message_schema, registry=SCHEMA_REGISTRY)
        roles = [message["role"] for message in messages if message["role"] != "system"]
        assert roles == ["user", "assistant", "tool", "assistant"], roles
        assistants = [message for message in messages if message["role"] == "assistant"]
        call = assistants[0]
        answer = assistants[-1]
        result = next(message for message in messages if message["role"] == "tool")
        assert call["tool_calls"] == [
            {"id": CALL_ID, "name": TOOL_NAME, "arguments": {"query": "fixture"}}
        ]
        assert result["tool_call_id"] == CALL_ID
        assert TOOL_NAME in "".join(_parts_text(result, "text"))
        assert REASONING_TEXT in "".join(_parts_text(answer, "reasoning"))
        assert FINAL_TEXT in "".join(_parts_text(answer, "text"))
        assert answer["generation"]["model"] == selected
        assert answer["generation"]["finish_reason"] == "stop"
        assert answer["generation"]["usage"]["prompt_tokens"] == 12
        assert answer["generation"]["usage"]["completion_tokens"] == 6

        recorded = fixture.get("/requests").json()["requests"][marker:]
        assert len(recorded) == 2, recorded
        kickoff, answered = recorded
        # The first request uses the agent's model and asks for the tool.
        assert kickoff["model"] == selected
        assert kickoff["authorization"] == expected_auth
        assert kickoff["missing_reasoning_strategy"] is None
        assert kickoff["messages"][-1]["role"] == "user"
        # The result request keeps the call ID, its arguments and the model.
        assert answered["model"] == selected
        assert answered["authorization"] == expected_auth
        assert answered["missing_reasoning_strategy"] == "auto"
        assert answered["messages"][-1]["role"] == "tool"
        tool_message = answered["messages"][-1]
        assert tool_message["tool_call_id"] == CALL_ID
        assert TOOL_NAME in tool_message["content"]
        replayed = next(message for message in answered["messages"] if "tool_calls" in message)
        replayed_call = replayed["tool_calls"][0]
        assert replayed_call["id"] == CALL_ID
        assert replayed_call["function"]["name"] == TOOL_NAME
        assert json.loads(replayed_call["function"]["arguments"]) == {"query": "fixture"}

        # A follow-up turn reloads the whole conversation, tool result included.
        follow_up, follow_events = _run_turn(reflection_client, session_id, "and then?")
        assert any(
            FINAL_TEXT in delta.get("text", "")
            for delta in follow_events
            if delta["type"] == "model.delta" and delta.get("part") == "text"
        ), follow_events

        resumed = fixture.get("/requests").json()["requests"][marker:]
        assert len(resumed) == 3, resumed
        resume = resumed[-1]
        assert resume["model"] == selected
        assert resume["authorization"] == expected_auth
        assert resume["missing_reasoning_strategy"] == "auto"
        resume_roles = [message.get("role") for message in resume["messages"]]
        assert resume_roles.count("user") == 2, resume_roles
        assert "assistant" in resume_roles and "tool" in resume_roles, resume_roles
        assert resume_roles[-1] == "user", resume_roles

        final_listing = reflection_client.get(f"/sessions/{session_id}/messages")
        assert final_listing.status_code == 200, final_listing.text
        final_messages = final_listing.json()["items"]
        final_roles = [message["role"] for message in final_messages if message["role"] != "system"]
        assert final_roles == ["user", "assistant", "tool", "assistant", "user", "assistant"], (
            final_roles
        )
        assert final_messages[-1]["generation"]["model"] == selected
        assert follow_up["status"] == "finished"

    assert reflection_client.post(f"/agents/{agent['id']}/archive").status_code == 200
