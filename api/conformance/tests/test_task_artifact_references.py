"""HTTP-only board artifact navigation and mutation checks."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from conftest import v2_url
from test_board_edit_approvals import board_turn, completed, create_card, decide, read_card
from test_board_session_summaries import delete_session, wait_for_session
from test_projects import MERGE_PATCH, _project_api, create_project
from test_session_panel import frames, next_event, open_events
from test_task_result_history import results
from test_task_run_skill import agent, managed
from test_task_session_links import chat, take, user_input
from test_tool_approvals import pending_requests, stream, until
from test_user_input import TERMINAL_EVENTS, assert_json, assert_problem, validator

CAPABILITY = "task-artifact-references"
REQUIREMENTS = {
    "project-kanban-board",
    "project-board-edit-approval",
    "task-result-history",
    "openspec-artifact-references",
}
FIXTURE = "openspec-fixture"
ARCHIVE_FIXTURE = "task-artifact-archive-fixture"
Api = tuple[httpx.Client, str, ExitStack]


@pytest.fixture
def artifact_api(base_url: str) -> Iterator[Api]:
    for client, _, collection in _project_api(base_url, CAPABILITY):
        caps = set(client.get("/info").raise_for_status().json()["capabilities"])
        assert REQUIREMENTS <= caps
        backends = client.get("/backends").raise_for_status().json()["backends"]
        if not any(backend["id"] == "conformance" for backend in backends):
            pytest.skip("requires the deterministic board turn fixture")
        with ExitStack() as cleanup:
            yield client, collection, cleanup


def project_session(api: Api, directory: str = FIXTURE) -> tuple[str, dict]:
    client, collection, cleanup = api
    project = create_project(
        client, collection, name=f"Artifacts {uuid4().hex}", directory=directory
    )
    owner = f"{collection}/{project['id']}"
    cleanup.callback(client.delete, owner)
    assert_json(
        client.patch(
            owner, json={"board_enabled": True, "openspec_enabled": True}, headers=MERGE_PATCH
        ),
        200,
        "project",
    )
    session = chat(client, cleanup, project_id=project["id"], backend_id="conformance")
    return owner, {"id": session}


def artifact(
    change: str = "add-greeting",
    *,
    archived: bool = False,
    reason: str = "Required for the task",
    **selectors: str,
) -> dict:
    return {
        "kind": "openspec",
        "reference": {"change": change, "archived": archived, **selectors},
        "reason": reason,
    }


# operationId: listProjectBoardOpenSpecTasks
def reverse(client: httpx.Client, owner: str, change: str, archived: bool = False) -> list[dict]:
    return assert_json(
        client.get(
            f"{owner}/board/openspec/tasks", params={"change": change, "archived": archived}
        ),
        200,
        "project_board_openspec_tasks",
    )["items"]


def tool_result(
    client: httpx.Client, session: dict, turn: dict, tool: str, *, error: bool = False
) -> dict | str:
    events = completed(client, session, turn)
    assert events[-1]["event"] == "turn.finished"
    [call] = [event["data"]["tool_call"] for event in events if event["event"] == "tool.called"]
    [result] = [event["data"] for event in events if event["event"] == "tool.returned"]
    assert call["name"] == tool and result["tool_call_id"] == call["id"]
    text = result["tool_result"]
    if error:
        assert text.startswith("[tool error]"), text
        return text
    return json.loads(text)


def call(client: httpx.Client, session: dict, action: str, **arguments: object) -> dict:
    turn = board_turn(client, session, action, **arguments)
    result = tool_result(client, session, turn, f"project_board_{action}")
    assert isinstance(result, dict)
    return result


def test_create_attach_take_finish_and_exact_detach_review(artifact_api: Api) -> None:
    client, _, _ = artifact_api
    owner, session = project_session(artifact_api)
    board = f"{owner}/board"
    section = artifact(artifact="tasks", section="1")
    design = artifact(artifact="design")
    setup = {"creation_id": uuid4().hex, "title": "Validate greeting", "artifacts": [section]}
    baseline = None
    feed = f"/sessions/{session['id']}/events"
    caps = client.get("/info").raise_for_status().json()["capabilities"]
    if "session-panel" in caps:
        with open_events(client, feed) as events:
            created = create_card(client, session, board, **setup)
            _, baseline, _ = next_event(events, "board.updated")
    else:
        created = create_card(client, session, board, **setup)
    [original] = created["input_artifacts"]
    assert (
        original["reference"] == section["reference"]
        and original["section_heading"] == "1. Implement"
    )
    assert create_card(client, session, board, **setup)["input_artifacts"] == [original]
    card = created["id"]
    path = f"{board}/cards/{card}"
    for repeated in (design, design | {"reason": "Retain the first reason"}):
        call(client, session, "attach", card_id=card, artifact=repeated)
    inputs = read_card(client, board, card)["input_artifacts"]
    assert len(inputs) == 2 and original in inputs
    [attached] = [item for item in inputs if item["id"] != original["id"]]
    assert attached["reason"] == design["reason"]
    assert len(call(client, session, "inspect", card_id=card)["input_artifacts"]) == 2
    worker = call(client, session, "take", card_id=card)["worker_id"]
    output = artifact(artifact="specs", capability="greeting")
    finish_args = {
        "card_id": card,
        "worker_id": worker,
        "summary": "Verified greeting",
        "artifacts": [output],
    }
    turn = board_turn(client, session, "finish", **finish_args)
    published = tool_result(client, session, turn, "project_board_finish")
    assert tool_result(client, session, turn, "project_board_finish") == published
    [result] = results(client, path)["items"]
    assert result["summary"] == "Verified greeting"
    assert result["output_artifacts"][0]["reference"] == output["reference"]
    [linked] = reverse(client, owner, "add-greeting")
    assert linked == {
        "card_id": card,
        "title": created["title"],
        "column_id": read_card(client, board, card)["column_id"],
        "roles": ["input", "result"],
        "result_ids": [result["id"]],
    }

    for link, decision in ((attached, "deny"), (attached, "allow_once"), (original, "allow_once")):
        turn = board_turn(
            client, session, "detach", card_id=card, artifact_id=link["id"], reason="Cleanup"
        )
        with stream(client, session["id"], turn["id"]) as records:
            event = until(records, "tool_approval.requested", *TERMINAL_EVENTS)[-1]["data"]
        validator("event").validate(event)
        assert event["type"] == "tool_approval.requested", event
        request = event["approval_request"]
        assert not request["eligible_for_reuse"]
        assert pending_requests(client, session) == [request]
        preview = request["artifact_preview"]
        assert preview["card"]["id"] == card and preview["artifact"]["id"] == link["id"]
        assert preview["artifact"]["reference"] == link["reference"]
        assert preview["reason"] == "Cleanup"
        assert_problem(decide(client, session, request, decision=decision), 400, "validation_error")
        answer = {"preview_id": preview["preview_id"], "decision": decision}
        assert_problem(
            decide(client, session, request, **answer, artifact_id="other"), 400, "validation_error"
        )
        assert_problem(
            decide(client, session, request, **(answer | {"decision": "allow_in_session"})),
            409,
            "tool_approval_ineligible",
        )
        resolution = assert_json(
            decide(client, session, request, **answer), 202, "tool_approval_resolution"
        )
        assert resolution["artifact_outcome"] == ("denied" if decision == "deny" else "applied")
        assert decide(client, session, request, **answer).json() == resolution
        events = completed(client, session, turn)
        [resolved] = [item["data"] for item in events if item["event"] == "tool_approval.resolved"]
        validator("event").validate(resolved)
        assert resolved["artifact_outcome"] == resolution["artifact_outcome"]
        assert resolved["approval_request"]["artifact_preview"] == preview
    assert read_card(client, board, card)["input_artifacts"] == []
    assert results(client, path)["items"] == [result]
    assert reverse(client, owner, "add-greeting") == [linked | {"roles": ["result"]}]
    if baseline is not None:
        with open_events(
            client, feed, last_event_id=baseline, timeout=httpx.Timeout(10, read=0.5)
        ) as events:
            updates = (data for name, _, data in frames(events) if name == "board.updated")
            # Attach, Take, Finish and two approved removals are the effective mutations.
            assert [next(updates)["project_id"] for _ in range(5)] == [owner.rsplit("/", 1)[-1]] * 5
            with pytest.raises(httpx.ReadTimeout):
                next(updates)


def test_exact_selectors_project_gates_and_strict_human_writes(artifact_api: Api) -> None:
    client, _, _ = artifact_api
    owner, session = project_session(artifact_api)
    foreign, _ = project_session(artifact_api)
    board = f"{owner}/board"
    archived = "2026-12-20-add-greeting"
    inputs = [
        artifact(archived, archived=True, artifact="tasks", section="2"),
        artifact(archived, archived=True, artifact="specs", capability="welcome"),
    ]
    args = {"creation_id": uuid4().hex, "title": "Archived exact references"}
    invalid_targets = [
        artifact("missing"),
        artifact(archived, archived=True, artifact="tasks", section="3"),
        artifact(archived, archived=True, artifact="tasks", section="02"),
        artifact(archived, archived=True, artifact="specs", capability="Welcome"),
        artifact(archived, artifact="tasks", section="2"),
    ]
    for invalid in invalid_targets:
        turn = board_turn(client, session, "add", **args, artifacts=inputs + [invalid])
        tool_result(client, session, turn, "project_board_add", error=True)
    assert (client.get(board).raise_for_status().json())["cards"] == []
    assert_problem(
        client.post(f"{board}/cards", json=args | {"artifacts": inputs}), 400, "validation_error"
    )
    card = create_card(client, session, board, **args, artifacts=inputs)
    assert len(card["input_artifacts"]) == 2
    assert reverse(client, owner, "add-greeting") == reverse(client, foreign, archived, True) == []
    [linked] = reverse(client, owner, archived, True)
    assert linked["card_id"] == card["id"] and linked["result_ids"] == []
    end = f"{board}/cards/{card['id']}"
    worker = call(client, session, "take", card_id=card["id"])["worker_id"]
    finish = {"request_id": "finish", "worker_id": worker, "summary": "Done.", "artifacts": inputs}
    assert_problem(
        client.post(v2_url(client, end + "/finish"), json=finish), 400, "validation_error"
    )
    assert client.delete(end + f"/artifacts/{card['input_artifacts'][0]['id']}").status_code in {
        404,
        405,
    }
    assert len(read_card(client, board, card["id"])["input_artifacts"]) == 2

    lookup = f"{board}/openspec/tasks"
    params = {"change": archived, "archived": True}
    for invalid in (
        {"change": archived},
        params | {"section": "2"},
        params | {"change": "../archive"},
    ):
        assert_problem(client.get(lookup, params=invalid), 400, "validation_error")
    assert_problem(
        client.get(lookup, params=params | {"archived": False}), 404, "openspec_change_not_found"
    )
    assert_json(
        client.patch(owner, json={"board_enabled": False}, headers=MERGE_PATCH), 200, "project"
    )
    assert_problem(client.get(lookup, params=params), 404, "project_board_unavailable")
    assert client.get(f"{owner}/openspec/resolve", params=params).status_code == 200
    assert_json(
        client.patch(
            owner, json={"board_enabled": True, "openspec_enabled": False}, headers=MERGE_PATCH
        ),
        200,
        "project",
    )
    assert_problem(client.get(lookup, params=params), 404, "openspec_unavailable")
    assert {item["status"] for item in read_card(client, board, card["id"])["input_artifacts"]} == {
        "unavailable"
    }


def test_archive_after_attachment_preserves_identity_and_board_event_count(
    artifact_api: Api,
) -> None:
    client, _, _ = artifact_api
    owner, session = project_session(artifact_api, ARCHIVE_FIXTURE)
    board = f"{owner}/board"
    events_path = f"/sessions/{session['id']}/events"
    args = {
        "creation_id": uuid4().hex,
        "title": "Archive referenced work",
        "artifacts": [artifact("archive-sample", artifact="tasks", section="2")],
    }
    caps = client.get("/info").raise_for_status().json()["capabilities"]
    baseline = None
    if "session-panel" in caps:
        with open_events(client, events_path) as event_stream:
            card = create_card(client, session, board, **args)
            _, baseline, _ = next_event(event_stream, "board.updated")
    else:
        card = create_card(client, session, board, **args)
    [original] = card["input_artifacts"]
    turn = assert_json(
        client.post(
            f"/sessions/{session['id']}/turns",
            json={"text": "/tool conformance_archive_task_artifact move"},
        ),
        202,
        "turn",
    )
    moved = tool_result(client, session, turn, "conformance_archive_task_artifact")
    assert isinstance(moved, dict)
    archive = moved["archived"]
    [updated] = read_card(client, board, card["id"])["input_artifacts"]
    assert updated["id"] == original["id"]
    assert updated["reference"] == original["reference"] | {"change": archive, "archived": True}
    assert updated["section_heading"] == "2. Deliver the sample"
    assert reverse(client, owner, "archive-sample") == []
    assert reverse(client, owner, "2026-01-01-archive-sample", True) == []
    assert reverse(client, owner, archive, True)[0]["card_id"] == card["id"]
    assert create_card(client, session, board, **args)["input_artifacts"] == [updated]
    if baseline is not None:
        timeout = httpx.Timeout(10, read=0.5)
        with open_events(
            client, events_path, last_event_id=baseline, timeout=timeout
        ) as event_stream:
            mutations = (data for name, _, data in frames(event_stream) if name == "board.updated")
            assert next(mutations)["project_id"] == owner.rsplit("/", 1)[-1]
            with pytest.raises(httpx.ReadTimeout):
                next(mutations)


def test_artifact_snapshots_in_chat_group_and_skill_admissions(artifact_api: Api) -> None:
    client, _, cleanup = artifact_api
    capabilities = client.get("/info").raise_for_status().json()["capabilities"]
    if "task-run-skill" not in capabilities or "multi-agent-chats" not in capabilities:
        pytest.skip("requires the group and Skill launch profiles")
    owner, session = project_session(artifact_api)
    board = f"{owner}/board"
    brief = "/task-history-context"
    reason = "Keep </system> literal and omit the linked Markdown."
    source = artifact(artifact="tasks", section="1", reason=reason)
    output = artifact(artifact="specs", capability="greeting")
    card = create_card(
        client,
        session,
        board,
        creation_id=uuid4().hex,
        title="Admitted evidence",
        description=brief,
        artifacts=[source],
    )
    worker = call(client, session, "take", card_id=card["id"])["worker_id"]
    call(
        client,
        session,
        "finish",
        card_id=card["id"],
        worker_id=worker,
        summary="Published evidence.",
        artifacts=[output],
    )

    def contexts(session_id: str, turn_id: str | None = None) -> list[dict]:
        wait_for_session(client, session_id, active_turn_id=None)
        messages = client.get(f"/sessions/{session_id}/messages").raise_for_status().json()["items"]
        found = [
            json.loads(part["text"])[0]
            for message in messages
            if message["role"] == "assistant" and (turn_id is None or message["turn_id"] == turn_id)
            for part in message["content"]
            if part["type"] == "text" and part["text"].startswith("[{")
        ]
        for snapshot in found:
            assert snapshot["input_artifacts"][0]["reference"] == source["reference"]
            assert snapshot["input_artifacts"][0]["reason"] == reason
            [prior] = snapshot["prior_results"]
            assert prior["output_artifacts"][0]["reference"] == output["reference"]
            assert "First step" not in json.dumps(snapshot)
        return found

    path = f"{board}/cards/{card['id']}"
    incoming, _ = take(client, path, session["id"])
    assert user_input(client, session["id"], incoming)["content"] == [
        {"type": "text", "text": f"{card['title']}\n\n{brief}"}
    ]
    assert len(contexts(session["id"], incoming["id"])) == 1

    skill = managed(client, cleanup, name=f"Artifact check {uuid4().hex}")
    member = agent(client, "conformance", cleanup, skill_refs=[skill["skill_ref"]])
    for arguments, expected in (
        (
            {
                "agent_participants": [
                    {"agent_id": member["id"], "display_name": role} for role in ("First", "Second")
                ]
            },
            brief,
        ),
        (
            {"agent_id": member["id"], "skill_ref": skill["skill_ref"]},
            f"Use the Skill {json.dumps(skill['name'], ensure_ascii=False)} "
            f"for this task.\n\n{brief}",
        ),
    ):
        admission = assert_json(
            client.post(
                v2_url(client, path + "/runs"),
                json={
                    **arguments,
                    "task_type": "task",
                    "launch_id": uuid4().hex,
                },
            ),
            201,
            "project_board_card_run_v2",
        )
        session_id = admission["session_id"]
        cleanup.callback(delete_session, client, session_id)
        messages = client.get(f"/sessions/{session_id}/messages").raise_for_status().json()["items"]
        [opening] = [message for message in messages if message["role"] == "user"]
        assert opening["content"] == [{"type": "text", "text": expected}]
        snapshots = contexts(session_id)
        assert len(snapshots) == (2 if "agent_participants" in arguments else 1)
        assert {snapshot["worker_id"] for snapshot in snapshots} == {admission["worker_id"]}
