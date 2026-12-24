"""Checks for role restrictions and forward-compatible content parts."""

import json
from pathlib import Path

import jsonschema
import pytest
import yaml
from referencing import Registry, Resource

SCHEMA = json.loads((Path(__file__).parents[2] / "api/schemas/message.json").read_text())
OPENAPI = yaml.safe_load((Path(__file__).parents[2] / "api/openapi.yaml").read_text())


HUMAN = {"kind": "human", "id": "local-human"}
AGENT = {"kind": "agent", "id": "agent-1"}
TOOL = {"kind": "tool", "id": "builtin_echo_0123456789abcdef"}


@pytest.mark.parametrize(
    "message",
    [
        {
            "id": "u1",
            "role": "user",
            "content": [{"type": "text", "text": "hello"}],
            "author": HUMAN,
        },
        {
            "id": "a1",
            "role": "assistant",
            "content": [{"type": "reasoning", "text": "why"}],
            "author": AGENT,
        },
        {"id": "t1", "role": "tool", "tool_call_id": "c1", "content": [], "author": TOOL},
        {
            "id": "a2",
            "role": "assistant",
            "content": [{"type": "future", "data": {"v": 1}}],
            "author": AGENT,
        },
    ],
)
@pytest.mark.parametrize("link", [{}, {"turn_id": "turn-123"}])
def test_valid_messages(message, link):
    jsonschema.validate({**message, **link}, SCHEMA)


@pytest.mark.parametrize("turn_id", [None, "", "not an id"])
def test_invalid_message_turn_id(turn_id):
    message = {"id": "u1", "role": "user", "content": [], "author": HUMAN}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**message, "turn_id": turn_id}, SCHEMA)


@pytest.mark.parametrize(
    "message",
    [
        {"id": "u1", "role": "user", "content": [{"type": "reasoning", "text": "why"}]},
        {"id": "u1", "role": "user", "content": [], "tool_calls": []},
        {"id": "t1", "role": "tool", "content": []},
        {"id": "a1", "role": "assistant", "content": [{"type": "text"}]},
    ],
)
def test_invalid_messages(message):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(message, SCHEMA)


def test_turn_input_allows_only_one_text_form():
    operation = OPENAPI["paths"]["/sessions/{session_id}/turns"]["post"]
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    validator = jsonschema.Draft202012Validator(
        {
            **OPENAPI,
            "$ref": (
                "#/paths/~1sessions~1{session_id}~1turns/post/"
                "requestBody/content/application~1json/schema"
            ),
        }
    )
    assert schema["additionalProperties"] is False
    assert validator.is_valid({"content": [{"type": "text", "text": "hi"}]})
    assert not validator.is_valid({"text": "hi", "content": []})
    assert not validator.is_valid({"text": "hi", "turn_id": "turn-123"})
    assert not validator.is_valid({"content": [{"type": "reasoning", "text": "private"}]})


def test_reasoning_fixture_and_generation_validate():
    message = {
        "id": "assistant1",
        "role": "assistant",
        "content": [{"type": "reasoning", "text": "private"}, {"type": "text", "text": "reply"}],
        "generation": {"backend_id": "conformance"},
        "author": AGENT,
    }
    jsonschema.validate(message, SCHEMA)
    event_schema = json.loads((Path(__file__).parents[2] / "api/schemas/event.json").read_text())
    jsonschema.validate(
        {"type": "model.delta", "part": "reasoning", "text": "private", "author": AGENT},
        event_schema,
        registry=Registry().with_resource(SCHEMA["$id"], Resource.from_contents(SCHEMA)),
    )
