import asyncio
import json
from pathlib import Path

from aodev_core.board_relations import RelationInput, RelationKind
from aodev_core.domain import Agent, Done, Skill, TextDelta, ToolCall, ToolCallChunk
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_store import SqliteMemoryStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import InspectionBackend, _build_app, _settings
from test_branch_continuation import wait_until
from test_http_board_work import TOKEN, v2
from test_http_skills import checked
from test_kanban_tools import MERGE, new_project
from test_session_compaction import add_exchanges
from test_system_info_scope import _write_skill


def add_card(client, project, key, description):
    return checked(
        client.post(
            project + "/board/cards",
            json={"creation_id": key, "title": key, "description": description},
        ),
        201,
        "project_board_card",
    )


def wait_for_turn(client, session, turn_id):
    response = client.get(f"{session}/turns/{turn_id}/events")
    assert "event: turn.finished" in response.text, response.text


def turn_skills(request):
    for message in request.messages:
        if message.role == "system" and "Available skills (" in message.text:
            return json.JSONDecoder().raw_decode(
                message.text.split("Available skills (", 1)[1].split("\n", 1)[1]
            )[0]
    return []


class SkillRecordingBackend(InspectionBackend):
    async def stream(self, request):
        self.requests.append(request)
        if request.messages[-1].text == "Please use the second Skill":
            yield ToolCallChunk(ToolCall("load-second", "load_skill", {"skill_id": "Second"}))
        else:
            yield TextDelta("done")
        yield Done()


def test_admitted_skill_stays_an_ordinary_message_across_compaction_and_restart(tmp_path: Path):
    settings = _settings(auth_enabled=True, token="task-history-test")
    store = SqliteSessionStore(tmp_path / "sessions.db")
    memory = SqliteMemoryStore(tmp_path / "memory.db")
    backend = SkillRecordingBackend([])
    workspace = tmp_path / "workspace"
    project_root = workspace / "project"
    project_root.mkdir(parents=True)
    _write_skill(workspace, "Shared", "Workspace Skill")
    _write_skill(project_root, "Shared", "Project Skill")
    _write_skill(project_root, "OnlyHere", "Scoped definition")
    built_ins = tmp_path / "built-in"
    built_ins.mkdir()
    for name in ("asking-the-user", "Selected"):
        _write_skill(built_ins, name, "Built-in Skill")
    brief = " \t/compact\n@agent keep this verbatim.  "
    expected_message = 'Use the Skill "Shared" for this task.\n\n' + brief

    def app(owner):
        return _build_app(
            store=owner,
            settings=settings,
            backends={"stub": backend},
            workspace_root=workspace,
            built_in_skill_roots=(built_ins,),
            memory_obj=memory,
        )

    with TestClient(app(store), headers=TOKEN) as client:
        assert "task-run-skill" in client.get("/v1/info").json()["capabilities"]
        project = new_project(client, "Board")
        other_project = new_project(client, "Other")
        checked(client.patch(project, json={"directory": "project"}, headers=MERGE), 200, "project")
        ws, pid = project.split("/")[3::2]
        project_ref = f"/{ws}/{pid}/Shared"
        workspace_ref = f"/{ws}/Shared"

        async def seed():
            for name in ("Shared", "Second", "Hidden"):
                await store.create_managed_skill(
                    Skill(name, name, f"{name} description", f"{name} body")
                )
            return await store.create_agent(
                Agent(
                    "member",
                    "Member",
                    backend_id="stub",
                    skill_ids=("Second",),
                    skill_attachments=(
                        SkillAttachment(ref=SkillRef("Shared", legacy=True)),
                        SkillAttachment(managed_id="Second"),
                        SkillAttachment(ref=SkillRef("Selected", built_in=True)),
                    ),
                )
            )

        member = asyncio.run(seed())
        params = {"agent_id": member.id}
        choices = checked(
            client.get(project + "/board/run-skills", params=params),
            200,
            "project_board_run_skills",
        )["items"]
        assert {choice["skill_ref"] for choice in choices} == {
            project_ref,
            "/Second",
            "/!/Selected",
        }
        foreign = checked(
            client.get(other_project + "/board/run-skills", params=params),
            200,
            "project_board_run_skills",
        )["items"]
        assert {choice["skill_ref"] for choice in foreign} == {
            workspace_ref,
            "/Second",
            "/!/Selected",
        }
        assert backend.requests == []
        other_card = add_card(client, project, "Related", "Neighbor")

        async def make_task():
            return await store.create_board_card(
                ws,
                pid,
                creation_id="main",
                title="Main",
                description=brief,
                relations=(
                    RelationInput(RelationKind.RELATED_TO, other_card["id"], "Related context"),
                ),
            )

        card = asyncio.run(make_task())
        path = project + f"/board/cards/{card.id}"
        took = checked(
            client.post(v2(path) + "/take", json={"request_id": "take"}),
            200,
            "project_board_take_receipt",
        )
        checked(
            client.post(
                v2(path) + "/finish",
                json={
                    "request_id": "prior",
                    "worker_id": took["worker"]["id"],
                    "summary": "Prior finding.",
                },
            ),
            200,
            "project_board_finish_receipt",
        )
        body = {
            "launch_id": "launch",
            "task_type": "task",
            "agent_id": member.id,
            "skill_ref": project_ref,
        }
        run = checked(client.post(v2(path) + "/runs", json=body), 201, "project_board_card_run_v2")
        session = f"/v1/sessions/{run['session_id']}"
        wait_for_turn(client, session, run["turn_id"])
        [request] = backend.requests
        assert request.messages[-1].text == expected_message
        assert {
            item["name"]: item["origin"]
            for item in turn_skills(request)
            if item["name"] in {"Shared", "Second", "Hidden", "OnlyHere", "Selected"}
        } == {"Shared": "project", "Second": "global", "Selected": "built-in"}
        assert "asking-the-user" in {item["name"] for item in turn_skills(request)}
        assert "load_skill" in {tool.name for tool in request.tools}
        assert not any(
            "Second body" in item.text or "Body for Shared." in item.text
            for item in request.messages
        )
        marker = "Admitted project task context (quoted data):\n"
        [task_context] = next(
            json.JSONDecoder().raw_decode(item.text.split(marker, 1)[1])[0]
            for item in request.messages
            if item.role == "system" and marker in item.text
        )
        assert task_context["description"] == brief
        assert task_context["prior_results"][0]["summary"] == "Prior finding."
        assert task_context["relations"][0]["peer_id"] == other_card["id"]
        messages = client.get(session + "/messages").json()["items"]
        assert [(item["role"], item["content"][0]["text"]) for item in messages] == [
            ("user", expected_message),
            ("assistant", "done"),
        ]

        # The same name still resolves in the workspace, but the original qualified choice is stale.
        (project_root / ".agents/skills/Shared.md").unlink()
        rejected = checked(
            client.post(v2(path) + "/runs", json={**body, "launch_id": "fresh"}), 409, "problem"
        )
        assert rejected["code"] == "board_run_skill_unavailable"
        assert (
            checked(client.post(v2(path) + "/runs", json=body), 201, "project_board_card_run_v2")
            == run
        )

        asyncio.run(add_exchanges(store, run["session_id"], 4))
        command = client.post(session + "/commands", json={"name": "compact"})
        assert command.status_code == 202, command.text
        [compact] = wait_until(
            client,
            session + "/commands/invocations",
            lambda page: page["items"] and page["items"][0]["status"] != "running",
        )["items"]
        assert compact["result"]["code"] == "ok", compact

    reopened = SqliteSessionStore(store.db_path)
    assert asyncio.run(reopened.get(run["session_id"])).compaction is not None
    with TestClient(app(reopened), headers=TOKEN) as client:
        follow_up = checked(
            client.post(session + "/turns", json={"text": "Please use the second Skill"}),
            202,
            "turn",
        )
        wait_for_turn(client, session, follow_up["id"])
        follow_up_request, after_load = backend.requests[-2:]
        assert follow_up_request.messages[-1].text == "Please use the second Skill"
        assert not any(
            expected_message in item.text
            and item.role != "user"
            and "<untrusted-compacted-history>" not in item.text
            for item in follow_up_request.messages
        )
        assert any(
            "<untrusted-compacted-history>" in item.text for item in follow_up_request.messages
        )
        assert {
            item["name"]: item["origin"]
            for item in turn_skills(follow_up_request)
            if item["name"] in {"Shared", "Second"}
        } == {"Shared": "workspace", "Second": "global"}
        assert after_load.messages[-1].role == "tool"
        assert after_load.messages[-1].text == "Second body"


def test_prospective_roles_match_the_actual_turn_catalog(tmp_path: Path):
    store = SqliteSessionStore(tmp_path / "roles.db")
    backend = SkillRecordingBackend([])
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    app = _build_app(
        store=store,
        backends={"stub": backend},
        workspace_root=workspace,
        settings=_settings(auth_enabled=True, token="task-history-test"),
    )
    with TestClient(app, headers=TOKEN) as client:
        project = new_project(client, "Role choices")
        for name in ("Direct", "Inherited", "Granted", "Excluded"):
            checked(
                client.post("/v1/skills", json={"name": name, "description": name, "body": name}),
                201,
                "skill",
            )

        def role(name, skills):
            return checked(
                client.post("/v2/roles", json={"name": name, "overrides": {"skills": skills}}),
                201,
                "role",
            )["id"]

        inherited = role("Inherited choices", {"/Inherited": True, "/Granted": False})
        selected = role("Session choices", {"/Granted": True, "/Excluded": True})
        agent = checked(
            client.post(
                "/v2/agents",
                json={
                    "name": "Agent",
                    "backend_id": "stub",
                    "settings": {
                        "role_id": inherited,
                        "overrides": {"skills": {"/Direct": True, "/Excluded": False}},
                    },
                },
            ),
            201,
            "agent",
        )
        route = project + "/board/run-skills"
        selector = {"agent_id": agent["id"]}
        base = checked(client.get(route, params=selector), 200, "project_board_run_skills")
        assert {item["skill_ref"] for item in base["items"]} == {"/Direct", "/Inherited"}
        choices = checked(
            client.get(
                route, params={**selector, "session_role_ids": [selected, inherited, selected]}
            ),
            200,
            "project_board_run_skills",
        )["items"]
        assert {item["skill_ref"] for item in choices} == {"/Direct", "/Inherited", "/Granted"}
        task = add_card(client, project, "role-task", "Use the normal role settings.")
        path = v2(f"{project}/board/cards/{task['id']}") + "/runs"
        accepted = checked(
            client.post(
                path,
                json={
                    **selector,
                    "launch_id": "role-selection",
                    "task_type": "task",
                    "session_role_ids": [selected, inherited, selected],
                    "skill_ref": "/Granted",
                },
            ),
            201,
            "project_board_card_run_v2",
        )
        session = f"/v1/sessions/{accepted['session_id']}"
        wait_for_turn(client, session, accepted["turn_id"])
        assert client.get(session).json()["session_role_ids"] == [selected, inherited]
        assert {item["name"] for item in turn_skills(backend.requests[0])} == {
            item["name"] for item in choices
        }
