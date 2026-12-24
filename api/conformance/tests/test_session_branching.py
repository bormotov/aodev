"""HTTP conformance for the optional session-branching capability."""

from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from test_user_input import (
    _messages,
    answer_request,
    assert_json,
    assert_problem,
    create_session,
    mixed_answer,
    open_stream,
    pending_items,
    read_until,
    read_until_terminal,
    session_detail,
)


@pytest.fixture
def branch_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "session-branching" not in info["capabilities"]:
            pytest.skip("implementation does not advertise session-branching")
        yield client


def submit(client, source, payload):
    return client.post(f"/sessions/{source['id']}/branches", json=payload)


def finish(client, session, turn):
    with open_stream(client, session, turn["id"]) as records:
        events = read_until_terminal(records)
    assert events[-1]["event"] == "turn.finished"
    assert events[-1]["data"]["turn"]["id"] == turn["id"]
    for event in events:
        data = event["data"]
        assert data["turn_id"] == turn["id"]


def _without_participant(record: dict) -> dict:
    """Drop membership references so inherited content can be compared."""
    stripped = {key: value for key, value in record.items() if key != "participant_id"}
    if stripped.get("tool_calls"):
        stripped["tool_calls"] = [
            {key: value for key, value in call.items() if key != "participant_id"}
            for call in stripped["tool_calls"]
        ]
    return stripped


def _assert_inherited_prefix(source_messages, child_messages, source, child):
    source_members = {item["kind"]: item["id"] for item in source["session_participants"]}
    child_members = {item["kind"]: item["id"] for item in child["session_participants"]}
    kind_by_source_id = {member_id: kind for kind, member_id in source_members.items()}
    assert len(child_messages) == len(source_messages)
    for original, projected in zip(source_messages, child_messages, strict=True):
        assert _without_participant(projected) == _without_participant(original)
        if "participant_id" in original:
            kind = kind_by_source_id[original["participant_id"]]
            assert projected["participant_id"] == child_members[kind]
        for original_call, projected_call in zip(
            original.get("tool_calls") or [],
            projected.get("tool_calls") or [],
            strict=True,
        ):
            assert _without_participant(projected_call) == _without_participant(original_call)
            if "participant_id" in original_call:
                kind = kind_by_source_id[original_call["participant_id"]]
                assert projected_call["participant_id"] == child_members[kind]


@pytest.mark.parametrize("history", ["inherited", "fresh"])
def test_text_branch_turn_provenance(branch_api, history):
    client = branch_api
    source = create_session(client)
    original = assert_json(
        client.post(f"/sessions/{source['id']}/turns", json={"text": "Original context"}),
        202,
        "turn",
    )
    finish(client, source, original)
    prefix = _messages(client, source)
    body = {
        "kind": "text",
        "operation_id": uuid4().hex,
        "expected_boundary": session_detail(client, source)["branch_boundary"],
        "text": "Explore B",
    }
    receipt = assert_json(submit(client, source, body), 202, "session_branch_receipt")
    child = receipt["session"]
    child_turn = receipt["turn"]
    finish(client, child, child_turn)
    child_messages = _messages(client, child)

    if history == "inherited":
        assert {message["turn_id"] for message in prefix} == {original["id"]}
        _assert_inherited_prefix(prefix, child_messages[: len(prefix)], source, child)
        inherited_turn = f"/sessions/{child['id']}/turns/{original['id']}"
        assert_problem(client.get(inherited_turn), 404, "turn_not_found")
        assert_problem(client.get(inherited_turn + "/events"), 404, "turn_not_found")
    else:
        assert child_turn["id"] != original["id"]
        assert {message["turn_id"] for message in child_messages[len(prefix) :]} == {
            child_turn["id"]
        }


def test_text_branch_retry_and_protected_deletion(branch_api):
    client = branch_api
    source = create_session(client)
    original = assert_json(
        client.post(f"/sessions/{source['id']}/turns", json={"text": "Original context"}),
        202,
        "turn",
    )
    finish(client, source, original)
    prefix = _messages(client, source)
    body = {
        "kind": "text",
        "operation_id": uuid4().hex,
        "expected_boundary": session_detail(client, source)["branch_boundary"],
        "text": "Explore B",
    }
    receipt = assert_json(submit(client, source, body), 202, "session_branch_receipt")
    child = receipt["session"]
    finish(client, child, receipt["turn"])
    assert child["lineage"]["parent_session_id"] == source["id"]
    _assert_inherited_prefix(prefix, _messages(client, child)[: len(prefix)], source, child)
    assert _messages(client, source) == prefix

    later = assert_json(
        client.post(f"/sessions/{source['id']}/turns", json={"text": "Explore A"}),
        202,
        "turn",
    )
    finish(client, source, later)
    retry = assert_json(submit(client, source, body), 202, "session_branch_receipt")
    assert retry["session"]["id"] == child["id"]
    assert retry["turn"]["id"] == receipt["turn"]["id"]
    assert_problem(
        submit(client, source, {**body, "text": "Other text"}),
        409,
        "session_branch_operation_conflict",
    )
    assert_problem(
        submit(client, source, {**body, "operation_id": uuid4().hex}), 409, "session_branch_stale"
    )

    path = f"/sessions/{source['id']}"
    assert_problem(client.delete(path), 409, "session_has_descendants")
    preview = assert_json(client.get(path + "/deletion-preview"), 200, "session_deletion_preview")
    assert preview["session_count"] == 2
    assert client.delete(path, params={"confirmation": preview["confirmation"]}).status_code == 204
    for session in (source, child):
        assert client.get(f"/sessions/{session['id']}").status_code == 404


def test_branch_preserves_answer_and_unfinished_batch(branch_api):
    client = branch_api
    source = create_session(client)
    turn = assert_json(
        client.post(f"/sessions/{source['id']}/turns", json={"text": "/ask-user-batch"}),
        202,
        "turn",
    )
    with open_stream(client, source, turn["id"]) as records:
        request = read_until(records, "user_input.requested")[-1]["data"]["request"]
    prefix = _messages(client, source)
    body = {
        "kind": "answer",
        "operation_id": uuid4().hex,
        "expected_boundary": session_detail(client, source)["branch_boundary"],
        "turn_id": turn["id"],
        "request_id": request["id"],
        "answer": mixed_answer(request),
    }
    if auth_headers():
        anonymous = client.post(
            f"/sessions/{source['id']}/branches",
            json=body,
            headers={"Authorization": ""},
        )
        assert anonymous.status_code == 401, anonymous.text
    foreign = {**body, "request_id": "foreign"}
    assert_problem(submit(client, source, foreign), 404, "user_input_not_found")
    invalid = {**body, "answer": {"answers": body["answer"]["answers"][:1]}}
    assert_problem(submit(client, source, invalid), 400, "validation_error")
    receipt = assert_json(submit(client, source, body), 202, "session_branch_receipt")
    child = receipt["session"]
    finish(client, child, receipt["turn"])
    assert pending_items(client, source) == [request]
    assert _messages(client, source) == prefix

    alternate = {
        "answers": [
            {"question_id": question["id"], "text": "Different source answer"}
            for question in request["questions"]
        ]
    }
    answer_request(client, source, request, alternate)
    finish(client, source, turn)
    assert_problem(
        submit(client, source, {**body, "operation_id": uuid4().hex}), 409, "session_branch_stale"
    )

    source_messages = _messages(client, source)
    child_messages = _messages(client, child)
    child_turn_id = receipt["turn"]["id"]
    assert child_turn_id != turn["id"]
    assert {message["turn_id"] for message in prefix} == {turn["id"]}
    assert {message["turn_id"] for message in source_messages[len(prefix) :]} == {turn["id"]}
    assert {message["turn_id"] for message in child_messages[len(prefix) :]} == {child_turn_id}
    assert source_messages[: len(prefix)] == prefix
    _assert_inherited_prefix(prefix, child_messages[: len(prefix)], source, child)
    for messages in (source_messages, child_messages):
        results = [m["tool_call_id"] for m in messages if m["role"] == "tool"]
        assert results == ["ask-batch-before", "conformance-ask-1", "ask-batch-after"]
    assert source_messages[len(prefix)]["content"] != child_messages[len(prefix)]["content"]
