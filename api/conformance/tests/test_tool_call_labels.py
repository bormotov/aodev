"""Black-box coverage for the optional tool-call-labels capability.

Run against a started conformance server, for example::

    CONFORMANCE_BASE_URL=http://127.0.0.1:8000/v1 \
        uv run --package aodev-conformance pytest \
        api/conformance/tests/test_tool_call_labels.py
"""

from __future__ import annotations

import json

import httpx
import jsonschema
import pytest
from conftest import auth_headers
from test_messages import MESSAGE_SCHEMA


def _request(
    method: str, url: str, *, headers: dict[str, str] | None = None, **kwargs: object
) -> httpx.Response:
    response = httpx.request(
        method, url, headers={**auth_headers(), **(headers or {})}, timeout=10.0, **kwargs
    )
    assert response.is_success, response.text
    return response


def _stream(url: str) -> list[dict]:
    response = _request("GET", url)
    return [
        json.loads(
            next(line[5:].strip() for line in frame.splitlines() if line.startswith("data:"))
        )
        for frame in response.text.replace("\r\n", "\n").split("\n\n")
        if any(line.startswith("data:") for line in frame.splitlines())
    ]


def test_labeled_tool_call_streams_and_persists(base_url: str) -> None:
    info = _request("GET", f"{base_url}/info").json()
    if "tool-call-labels" not in info["capabilities"]:
        pytest.skip("implementation does not advertise tool-call-labels")

    session = _request("POST", f"{base_url}/sessions", json={"backend_id": "conformance"}).json()
    session_url = f"{base_url}/sessions/{session['id']}"
    turn = _request("POST", f"{session_url}/turns", json={"text": "/tool echo hello"}).json()
    events = _stream(f"{session_url}/turns/{turn['id']}/events")

    called = next(event for event in events if event["type"] == "tool.called")
    assert called["tool_call"]["name"] == "echo"
    assert called["tool_call"]["arguments"] == {"raw": "hello"}
    assert called["tool_call"]["label"] == "hello"

    responded = next(event for event in events if event["type"] == "model.responded")
    assistant = responded["message"]
    jsonschema.validate(assistant, MESSAGE_SCHEMA)
    assert assistant["tool_calls"][0]["id"] == called["tool_call"]["id"]
    assert assistant["tool_calls"][0]["label"] == "hello"
    assert assistant["tool_calls"][0]["arguments"] == {"raw": "hello"}

    history = _request("GET", f"{session_url}/messages").json()
    for message in history["items"]:
        jsonschema.validate(message, MESSAGE_SCHEMA)
    stored = next(
        message
        for message in history["items"]
        if message["role"] == "assistant" and message.get("tool_calls")
    )
    assert stored["tool_calls"][0]["label"] == "hello"
