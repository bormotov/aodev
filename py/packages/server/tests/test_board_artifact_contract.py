"""Validate the artifact review lifecycle against the API schemas."""

import json

import pytest
from jsonschema import Draft202012Validator, ValidationError
from referencing import Registry, Resource
from test_http_skills import SCHEMAS


@pytest.fixture
def schema():
    resources = {path.stem: json.loads(path.read_text()) for path in SCHEMAS.glob("*.json")}
    registry = Registry().with_resources(
        (document["$id"], Resource.from_contents(document)) for document in resources.values()
    )

    def validator(name):
        return Draft202012Validator(resources[name], registry=registry)

    return validator


def example(name):
    return json.loads((SCHEMAS.parent / "examples" / f"{name}.example.json").read_text())


def test_artifact_approval_preview_recovery_and_exclusivity(schema):
    relation = example("tool_approval_request")
    generic = {key: value for key, value in relation.items() if key != "relation_preview"}
    artifact = example("board_artifact_preview")
    request = generic | {
        "tool_id": "project_board_detach",
        "tool_name": "project_board_detach",
        "artifact_preview": artifact,
    }
    validator = schema("tool_approval_request")
    validator.validate(generic | {"eligible_for_reuse": True})
    validator.validate(relation)
    validator.validate(request)
    schema("tool_approval_request_page").validate({"items": [request]})
    for invalid in (
        request | {"eligible_for_reuse": True},
        relation | {"artifact_preview": artifact},
        request | {"preview": {}},
    ):
        with pytest.raises(ValidationError):
            validator.validate(invalid)

    requested = {"type": "tool_approval.requested", "approval_request": request}
    schema("event").validate(requested)
    resolved = requested | {
        "type": "tool_approval.resolved",
        "approval_outcome": "allow_once",
        "artifact_outcome": "applied",
    }
    schema("event").validate(resolved)
    for invalid in (
        requested | {"artifact_outcome": "applied"},
        resolved | {"relation_outcome": "applied"},
        resolved | {"edit_outcome": "applied"},
        resolved | {"approval_request": generic},
        {key: value for key, value in resolved.items() if key != "artifact_outcome"},
    ):
        with pytest.raises(ValidationError):
            schema("event").validate(invalid)


def test_artifact_resolution_and_strict_request_shapes(schema):
    relation = example("tool_approval_resolution")
    resolution = {
        "request_id": relation["request_id"],
        "turn_id": relation["turn_id"],
        "outcome": "allow_once",
        "artifact_preview": example("board_artifact_preview"),
        "artifact_outcome": "applied",
    }
    validator = schema("tool_approval_resolution")
    validator.validate(relation)
    validator.validate(resolution)
    validator.validate(resolution | {"outcome": "denied", "artifact_outcome": "denied"})
    for invalid in (
        resolution
        | {"relation_outcome": "applied", "relation_preview": relation["relation_preview"]},
        resolution | {"outcome": "allow_in_session", "approval_id": "grant"},
        resolution | {"edit_outcome": "applied"},
        resolution | {"outcome": "denied"},
        {key: value for key, value in resolution.items() if key != "artifact_preview"},
    ):
        with pytest.raises(ValidationError):
            validator.validate(invalid)

    answer = {"decision": "allow_once", "preview_id": "preview-1"}
    schema("tool_approval_answer").validate(answer)
    for name, body, extra in (
        ("tool_approval_answer", answer, {"artifact_preview": resolution["artifact_preview"]}),
        ("project_board_card_create", {"creation_id": "c1", "title": "Card"}, {"artifacts": []}),
        (
            "project_board_finish_input",
            {"request_id": "f1", "worker_id": "w1", "summary": "Done"},
            {"artifacts": []},
        ),
    ):
        schema(name).validate(body)
        with pytest.raises(ValidationError):
            schema(name).validate(body | extra)
