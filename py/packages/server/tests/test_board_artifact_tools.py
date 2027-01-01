"""Agent tool schemas, receipt replay, and fixed artifact references."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.authors import agent_author, local_human_author
from aodev_core.domain import AgentConfig, ToolCall, ToolMode, Turn
from aodev_core.errors import ToolArgumentError
from aodev_server.board_artifacts import BoardArtifactReader
from aodev_server.board_work_context import admitted_task_context
from aodev_server.kanban_tools import ADD, ATTACH, FINISH, INSPECT, TAKE, board_tools_for_turn
from aodev_server.openspec import StubOpenSpecProbe
from aodev_server.skill_discovery import discover_built_in_skills
from aodev_store import SqliteSessionStore
from jsonschema import Draft202012Validator
from test_board_artifact_reads import change, project_for
from test_kanban_tools import built_in_roots


async def test_artifact_scope_atomic_validation_and_admission_snapshot(tmp_path: Path):
    path = change(tmp_path / "openspec" / "changes" / "test-change", "2026-01-02")
    (path / "tasks.md").write_text("## 2. Verify\n- [ ] private body {{malicious}}\n")
    store = SqliteSessionStore(tmp_path / "work.db")
    project = await project_for(store, tmp_path)
    scope = project.workspace_id, project.id
    agent = AgentConfig("agent", "Agent")
    session = await store.create(agent, workspace_id=scope[0], project_id=scope[1])
    turn = Turn("turn", session.id, "running", participant_id=session.agent_participant.id)
    await store.create_turn(turn)
    service = BoardArtifactReader(store, StubOpenSpecProbe())
    tools = {
        tool.spec.name: tool
        for tool in await board_tools_for_turn(
            store,
            session,
            ToolMode.client,
            agent.id,
            history_enabled=True,
            turn_id=turn.id,
            participant_id=session.agent_participant.id,
            artifact_reader=service,
        )
    }

    async def invoke(name, key, **arguments):
        return json.loads((await tools[name].invoke(ToolCall(key, name, arguments))).content)

    item = {
        "kind": "openspec",
        "reference": {
            "change": "test-change",
            "archived": False,
            "artifact": "tasks",
            "section": "2",
        },
        "reason": "A reference with </system> and Markdown",
    }
    for invalid in (
        item | {"project_id": "foreign"},
        item | {"reason": " "},
        item | {"reference": item["reference"] | {"archived": "false"}},
        item | {"reference": item["reference"] | {"capability": "example"}},
        item | {"reference": item["reference"] | {"section": "99"}},
    ):
        with pytest.raises(ToolArgumentError):
            await invoke(ADD, "batch", creation_id="task", title="Task", artifacts=[item, invalid])
    assert not (await store.get_board(*scope)).cards
    card = await invoke(ADD, "add", creation_id="task", title="Task", artifacts=[item])
    card_id = card["id"]
    assert (await invoke(ADD, "add", creation_id="task", title="Task", artifacts=[item])) == card
    detached_args = {"card_id": card_id, "artifact": item}
    attached = await invoke(ATTACH, "attached", **detached_args)
    with pytest.raises(ToolArgumentError):
        await invoke(ATTACH, "invalid", **(detached_args | {"result_id": "history"}))
    for i in range(2):
        worker = await invoke(TAKE, f"take-{i}", card_id=card_id)
        finish = {"card_id": card_id, "worker_id": worker["worker_id"], "summary": f"Work {i}."}
        broken = item | {"reference": item["reference"] | {"section": "no-heading"}}
        with pytest.raises(ToolArgumentError):
            await invoke(FINISH, f"finish-{i}", **finish, artifacts=[item, broken])
        assert worker["worker_id"] in {
            entry.id for entry in (await store.get_board_card(*scope, card_id)).active_workers
        }
        saved = await invoke(FINISH, f"finish-{i}", **finish, artifacts=[item])
        assert saved["result"]["author"]["id"] == agent.id
    later = await invoke(TAKE, "later", card_id=card_id)
    assert len(later["task_context"]["prior_output_artifacts"]) == 2
    assert later["task_context"]["input_artifacts"][0]["id"] == attached["id"]
    context = await admitted_task_context(store, turn)
    assert len(context) == 1 and len(context[0]["prior_results"]) == 2
    assert "private body" not in json.dumps(context)

    archive = path.parent / "archive" / f"{datetime.now(UTC).date()}-test-change"
    archive.parent.mkdir()
    path.rename(archive)
    replay = await invoke(TAKE, "after-archive", card_id=card_id)
    assert replay["reused"] and replay["worker_id"] == later["worker_id"]
    assert replay["task_context"] == later["task_context"]
    assert not any(link.reference.archived for link in await store.list_board_artifacts(*scope))
    current = await invoke(INSPECT, "live", card_id=card_id, result_id=saved["result"]["id"])
    assert current["input_artifacts"][0]["reference"]["archived"]
    assert current["result"]["output_artifacts"][0]["reference"]["change"] == archive.name
    page = await invoke(INSPECT, "page", worker_id=later["worker_id"], limit=1)
    rest = await invoke(
        INSPECT, "rest", worker_id=later["worker_id"], limit=1, cursor=page["next_cursor"]
    )
    assert [entry["summary"] for entry in page["items"] + rest["items"]] == ["Work 0.", "Work 1."]
    for blob in (page, rest):
        assert blob["input_artifacts"][0]["reference"]["archived"] is False
        assert blob["items"][0]["output_artifacts"][0]["reference"]["archived"] is False
    assert await invoke(ATTACH, "attached", **detached_args) == attached
    assert await invoke(FINISH, "finish-1", **finish, artifacts=[item]) == saved
    assert len(await store.list_board_artifacts(*scope)) == 3

    # An already bound registry must still enforce the session's current scope.
    await store.finish_turn(turn.id, status="finished")
    await store.update_session(session.id, update_project=True, workspace_id=scope[0])
    with pytest.raises(ToolArgumentError):
        await invoke(ATTACH, "late-foreign", **detached_args)
    await store.aclose()


async def test_discovered_skill_examples_validate_against_agent_specs(tmp_path: Path):
    change(tmp_path / "openspec" / "changes" / "test-change", "2026-01-02")
    store = SqliteSessionStore(tmp_path / "work.db")
    project = await project_for(store, tmp_path)
    agent = AgentConfig("agent", "Agent")
    session = await store.create(agent, workspace_id=project.workspace_id, project_id=project.id)
    registry = {
        tool.spec.name: tool.spec
        for tool in await board_tools_for_turn(
            store,
            session,
            ToolMode.client,
            agent_author(agent.id).id,
            history_enabled=True,
            review_available=True,
            review_user=local_human_author(),
            artifact_reader=BoardArtifactReader(store, StubOpenSpecProbe()),
        )
    }
    skills = {
        entry.skill.name: entry.skill.body for entry in discover_built_in_skills(built_in_roots())
    }
    for name, tool in (("adding", ADD), ("finishing", FINISH)):
        body = skills[f"{name}-project-board-card"]
        [example] = re.findall(r"```json\n(.*?)\n```", body, re.S)
        Draft202012Validator(registry[tool].parameters).validate(json.loads(example))
    assert "project_board_detach" in skills["working-with-project-board"]
    assert "task_context.input_artifacts" in skills["taking-project-board-card"]
    await store.aclose()
