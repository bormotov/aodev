"""Black-box contract checks for typed parts and reasoning."""

import json
from pathlib import Path

import httpx
import jsonschema
import pytest
from conftest import auth_headers

SCHEMA = json.loads((Path(__file__).parents[2] / "schemas/message.json").read_text())


def _request(method, url, **kwargs):
    return httpx.request(method, url, headers=auth_headers(), timeout=10, **kwargs)


def test_reasoning_and_typed_input(base_url):
    backends = _request("GET", f"{base_url}/backends").json()["backends"]
    if not any(backend["id"] == "conformance" for backend in backends):
        pytest.skip("requires deterministic conformance backend")
    response = _request(
        "POST", f"{base_url}/sessions", json={"system_prompt": "", "backend_id": "conformance"}
    )
    assert response.status_code == 201
    session = response.json()["id"]
    path = f"{base_url}/sessions/{session}/turns"
    invalid = _request("POST", path, json={"content": [{"type": "reasoning", "text": "bad"}]})
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "validation_error"
    response = _request(
        "POST", path, json={"content": [{"type": "text", "text": "/think private"}]}
    )
    assert response.status_code == 202
    turn = response.json()["id"]
    stream = _request("GET", f"{path}/{turn}/events")
    assert stream.status_code == 200
    events = [
        json.loads(line[5:].strip())
        for line in stream.text.splitlines()
        if line.startswith("data:")
    ]
    assert any(
        event.get("part") == "reasoning" and "private" in event.get("text", "") for event in events
    )
    messages = _request("GET", f"{base_url}/sessions/{session}/messages").json()["items"]
    for message in messages:
        jsonschema.validate(message, SCHEMA)
    assistant = next(message for message in messages if message["role"] == "assistant")
    assert assistant["generation"]["backend_id"] == "conformance"
    assert any(
        part["type"] == "reasoning" and "private" in part["text"] for part in assistant["content"]
    )
    responded = next(event for event in events if event["type"] == "model.responded")
    assert responded["message"]["role"] == "assistant"
    response = _request("POST", path, json={"text": "/tool echo hello"})
    assert response.status_code == 202
    stream = _request("GET", f"{path}/{response.json()['id']}/events")
    events = [
        json.loads(line[5:].strip())
        for line in stream.text.splitlines()
        if line.startswith("data:")
    ]
    returned = next(event for event in events if event["type"] == "tool.returned")
    assert returned["message"]["role"] == "tool"
    jsonschema.validate(returned["message"], SCHEMA)
