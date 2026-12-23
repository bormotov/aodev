"""Typed proposal validation and a staged review lifecycle."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import pytest
from aodev_core.agent_roles import AgentRole, AgentRoleSettings, AgentSettingValues, RoleId
from aodev_core.authors import local_human_author
from aodev_core.domain import Agent, Project
from aodev_server.agent_defaults import AgentDefaultsCatalog
from aodev_server.api import app as app_module
from aodev_server.change_plans import InvalidChangePlan
from aodev_server.configuration_plan_review import ReviewContext, prepare_review
from aodev_server.configuration_plans import ConfigurationPlan
from aodev_server.managed_config import resolve_configuration
from aodev_server.managed_store import ManagedConfigurationStore
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_agent_role_turns import run_turn
from test_change_plan_http import http_client, make_app, open_sse, read_sse_event
from test_change_plan_integration import _SubmitBackend


def create(key, kind, **fields):
    return {"key": key, "operation": "create", "kind": kind, "fields": fields}


def edit(key, kind, target, **fields):
    item = {"key": key, "operation": "update", "kind": kind, "fields": fields}
    if target is not None:
        item["target_id"] = target
    return item


def parse(*items):
    return ConfigurationPlan.parse({"items": list(items)})


@pytest.mark.parametrize(
    "item",
    [
        edit("agent", "agent", "target", settings={"role": {"kind": "item", "key": "unknown"}}),
        edit("agent", "agent", "target", settings={"overrides": {"change_plans": True}}),
        edit("agent", "agent", "target", settings={"overrides": {"system_information": "false"}}),
        edit("agent", "agent", "target", settings={"role": {"kind": "existing", "id": "../../x"}}),
        edit("role", "role", "target", overrides={"tools": {"memory_search": True}}),
        edit("agent", "agent", "target", settings={"overrides": {"tools": {"memory_list": None}}}),
        edit("workspace", "workspace", "workspace", directory="moved"),
        edit("project", "project", "project", directory=None),
        edit("config", "managed_config", None, workspace={"exec_enabled": True}),
        edit("backend", "backend", "stub", api_key="example"),
        edit("integration", "integration", "linear", endpoint="https://other.example"),
        edit("skill", "skill", "skill", body="https://someone:private@example.com"),
        edit("session", "session", "session", session_role_ids=["role"]),
        edit("session", "session", "session", agent_role_ids=["role"]),
    ],
)
def test_malformed_and_privileged_fields_are_rejected(item):
    with pytest.raises(InvalidChangePlan) as error:
        parse(item)
    assert error.value.diagnostics[0].path[:2] == ("items", 0)


async def context(tmp_path, *, role=None, overrides=None, other_workspace=None):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    if role:
        await store.create_role(role)
    proposer = await store.create_agent(
        Agent(
            "agent",
            "Agent",
            role_settings=AgentRoleSettings(
                role.id if role else None,
                AgentSettingValues(change_plans=True).patch(overrides or {}),
            ),
        )
    )
    await store.create_agent(
        Agent(
            "target",
            "Target",
            workspace_id=other_workspace,
            role_settings=AgentRoleSettings(role.id if role and other_workspace else None),
        )
    )
    await store.create_project(Project("project", "work", "Project"))
    session = await store.create_for_agent(proposer.id)
    return store, ReviewContext(
        snapshot=await store.configuration_plan_snapshot(session.id),
        defaults=AgentDefaultsCatalog(store, {}),
        proposer_id=proposer.id,
        workspace_id="work",
        project_id="project",
        global_granted=True,
        visible_skill_refs=frozenset(),
        backends={"stub": object()},
        backend_models={"stub": None},
        integration_ids=("linear",),
        managed=None,
        workspace_parent=tmp_path,
    )


async def test_role_creation_and_agent_assignment_capture_reset_and_false(tmp_path):
    store, current = await context(tmp_path)
    plan = parse(
        edit(
            "assignment",
            "agent",
            "target",
            settings={
                "role": {"kind": "item", "key": "role"},
                "overrides": {"system_information": False, "memory_save_on_events": None},
            },
        ),
        create("role", "role", name="Read-only", overrides={"system_information": True}),
    )
    result = await prepare_review(plan, current)
    assignment, role = result.items
    assert assignment["dependencies"] == [role["key"]]
    assert assignment["operation"]["fields"]["settings"]["overrides"] == {
        "system_information": False,
        "memory_save_on_events": None,
    }
    assert "effective_settings" in result.revisions["assignment"]
    assert (await store.get_agent("target")).role_settings.role_id is None
    assert (await store.list_roles(20, None)).items == ()


async def test_workspace_project_session_and_managed_changes_are_inert(tmp_path):
    store, current = await context(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    resolved = resolve_configuration(
        config_paths=(), cwd=tmp_path, data_dir=tmp_path / "state", environ={}
    )
    managed = ManagedConfigurationStore(resolved, read_only=False, auth_enabled=False)
    current.managed = managed
    plan = parse(
        create("workspace", "workspace", name="Second", directory="second"),
        edit("project", "project", "project", board_enabled=True),
        edit("session", "session", current.snapshot.session.id, title="Ready for review"),
        edit("server", "managed_config", None, server={"web_palette": "brown"}),
        edit("backend", "backend", "stub", enabled=False),
        edit("integration", "integration", "linear", skill=None),
        {
            "key": "new-backend",
            "kind": "backend",
            "operation": "create",
            "target_id": "second",
            "fields": {"kind": "stub", "name": "Second"},
        },
    )
    review = await prepare_review(plan, current)
    assert [entry["restart_required"] for entry in review.items] == [
        False,
        False,
        False,
        True,
        True,
        False,
        True,
    ]
    assert review.items[3]["changes"][0]["after"][-1] == {"source": "staged", "value": "brown"}
    assert managed.read()[1] == {}
    assert not (workspace / "second").exists()
    assert (await store.get_project("project")).board_enabled is False
    assert (await store.get(current.snapshot.session.id)).title == ""
    with pytest.raises(InvalidChangePlan):
        await prepare_review(plan, replace(current, global_granted=False))
    with pytest.raises(InvalidChangePlan):
        await prepare_review(
            parse(edit("project", "project", "project", name="Other")),
            replace(current, workspace_id="another"),
        )
    staged = await prepare_review(
        parse(edit("memory", "managed_config", None, memory={"save_on_events": False})),
        current,
    )
    assert staged.items[0]["changes"][0]["after"][-1] == {"source": "staged", "value": False}
    assert managed.read()[1] == {}


async def test_shared_role_and_reset_cannot_expand_proposer_authority(tmp_path):
    role = AgentRole(RoleId("role"), "Constrained", AgentSettingValues(tools={"extra": False}))
    _, current = await context(tmp_path, role=role, overrides={"tools": {"extra": False}})
    increase = edit("role", "role", role.id, overrides={"tools": {"extra": True}})
    reset = edit("agent", "agent", "agent", settings={"overrides": {"tools": {"extra": None}}})
    with pytest.raises(InvalidChangePlan) as error:
        await prepare_review(parse(increase, reset), current)
    assert error.value.diagnostics[0].code == "authority_expansion"
    # A temporary expansion during partial execution is rejected even if the final role denies it.
    protecting = edit("role", "role", role.id, overrides={"system_information": False})
    grant_only = edit("agent", "agent", "agent", settings={"role": None})
    role_baseline = replace(role, overrides=AgentSettingValues(system_information=False))
    snapshot = replace(
        current.snapshot,
        roles=(role_baseline,),
        agents=tuple(
            replace(agent, role=role_baseline) if agent.id == "agent" else agent
            for agent in current.snapshot.agents
        ),
    )
    with pytest.raises(InvalidChangePlan) as error:
        await prepare_review(parse(protecting, grant_only), replace(current, snapshot=snapshot))
    assert error.value.diagnostics[0].code == "authority_expansion"


async def test_role_edits_reject_hidden_assignments_without_details(tmp_path):
    role = AgentRole(RoleId("shared"), "Shared")
    _, current = await context(tmp_path, role=role, other_workspace="private-workspace")
    with pytest.raises(InvalidChangePlan) as error:
        await prepare_review(parse(edit("role", "role", role.id, name="Renamed")), current)
    assert error.value.diagnostics[0].code == "target_unavailable"
    assert "private-workspace" not in repr(error.value.diagnostics)


async def test_shared_role_review_distinguishes_pinned_exceptions(tmp_path):
    role = AgentRole(RoleId("shared"), "Shared", AgentSettingValues(system_information=True))
    store, current = await context(tmp_path, role=role, overrides={"system_information": True})
    await store.update_agent(Agent("target", "Target", role_settings=AgentRoleSettings(role.id)))
    current.snapshot = await store.configuration_plan_snapshot(current.snapshot.session.id)
    review = await prepare_review(
        parse(edit("role", "role", role.id, overrides={"system_information": False})), current
    )
    affected = {item["id"]: item for item in review.items[0]["affected_resources"]}
    assert affected["agent"]["pinned_exception"] and affected["agent"]["changes"] == []
    assert affected["target"]["pinned_exception"] is False
    assert affected["target"]["changes"][0]["after"] == [{"source": "inherited", "value": False}]
    assert (await store.get_role(role.id)).overrides.system_information is True
    assert "role_membership" in review.revisions["role"]


async def test_utf8_configuration_review_is_deterministic_and_stale_safe(tmp_path):
    role = AgentRole(RoleId("role"), "Исходная роль 🌟")
    store, current = await context(tmp_path, role=role)
    plan = parse(edit("rename", "role", role.id, name="Обновлённая роль 🚀"))
    first = await prepare_review(plan, current)
    second = await prepare_review(plan, current)
    assert first.revisions == second.revisions
    assert first.items == second.items
    assert first.items[0]["operation"]["fields"]["name"] == "Обновлённая роль 🚀"

    await store.patch_role(role.id, lambda stored: replace(stored, name="Вмешательство 😀"))
    refreshed = await store.configuration_plan_snapshot(current.snapshot.session.id)
    stale = await prepare_review(plan, replace(current, snapshot=refreshed))
    assert stale.revisions["rename"]["target"] != first.revisions["rename"]["target"]


def test_typed_submission_decline_isolated_from_legacy_and_other_reviewers(tmp_path, monkeypatch):
    path = tmp_path / "sessions.db"
    store = SqliteSessionStore(path)
    create_role = create("new-role", "role", name="<b>Literal role</b>")
    backend = _SubmitBackend({"items": [create_role]})
    asyncio.run(store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True)))
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        assert session.status_code == 201, session.text
        run_turn(client, session.headers["location"], "Propose a role")
        plans = client.get("/v1/configuration-plans").json()["items"]
        assert len(plans) == 1, backend.requests[-1].messages[-1]
        plan_id = plans[0]["id"]
        assert client.get("/v1/change-plans").json()["items"] == []
        assert client.post(f"/v1/change-plans/{plan_id}/apply").status_code == 404
        assert client.post(f"/v1/change-plans/{plan_id}/decline").status_code == 404
        plan_url = f"/v1/configuration-plans/{plan_id}"
        reviewed = client.get(plan_url).json()
        assert reviewed["review"][0]["operation"] == create_role
        assert client.get("/v1/roles").json()["items"] == []
        with monkeypatch.context() as patch:
            patch.setattr(
                app_module, "_viewer_author", lambda: replace(local_human_author(), id="foreign")
            )
            assert client.get(plan_url).status_code == 404
            assert client.get("/v1/configuration-plans").json()["items"] == []
            assert client.post(f"{plan_url}/decline").status_code == 404
        assert client.post(f"{plan_url}/decline", json={}).status_code == 400
        assert client.post(f"{plan_url}/decline").json()["status"] == "declined"
        assert client.get("/v1/roles").json()["items"] == []

    reopened = SqliteSessionStore(path)
    with TestClient(
        make_app(reopened, configuration_review_enabled=True), base_url="http://localhost"
    ) as client:
        assert client.get(plan_url).json()["review"] == reviewed["review"]
        history = client.get("/v1/configuration-plans", params={"status": "declined"}).json()
        assert [item["id"] for item in history["items"]] == [plan_id]
        assert client.portal is not None

        async def replay():
            return await reopened.list_session_feed_events(
                session.json()["id"], "local-human", after=0
            )

        events = client.portal.call(replay)
        assert [(event.status.value, event.configuration) for event in events] == [
            ("pending_review", True),
            ("declined", True),
        ]


async def test_configuration_plan_stream_and_reviewer_bound_pagination(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    await store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True))
    role = await store.create_role(AgentRole(RoleId("role"), "Original"))
    backend = _SubmitBackend({"items": [edit("rename", "role", role.id, name="Reviewed")]})
    app = make_app(store, backend=backend, configuration_review_enabled=True)
    session = await store.create_for_agent("agent")
    path = f"/v1/sessions/{session.id}/events"
    async with app.router.lifespan_context(app), http_client(app) as client:
        async with open_sse(app, path, token="unused") as live:
            turn = await client.post(f"/v1/sessions/{session.id}/turns", json={"text": "Propose"})
            assert turn.status_code == 202, turn.text
            event_id, event = await read_sse_event(live)
            assert event["type"] == "configuration_plan.submitted"
            assert event["participant_id"] == session.agent_participant.id
        plan_url = f"/v1/configuration-plans/{event['plan_id']}"
        plan = await store.get_change_plan(event["plan_id"], "local-human", configuration=True)
        assert plan is not None
        assert await store.create_change_plan(replace(plan.plan, id="second"))
        first = (await client.get("/v1/configuration-plans", params={"limit": 1})).json()
        assert len(first["items"]) == 1 and first["next_cursor"]
        other_scope = f"/v1/sessions/{session.id}/configuration-plans"
        assert (
            await client.get(other_scope, params={"cursor": first["next_cursor"]})
        ).status_code == 400
        assert (
            await client.get("/v1/change-plans", params={"cursor": first["next_cursor"]})
        ).status_code == 400
        assert (
            len(
                (
                    await client.get(
                        "/v1/configuration-plans", params={"cursor": first["next_cursor"]}
                    )
                ).json()["items"]
            )
            == 1
        )

        obsolete = {
            "items": [
                edit("rename", "role", role.id, name="Must not be applied"),
                edit("old", "role", role.id, overrides={"tools": {"memory_search": True}}),
            ]
        }
        assert await store.create_change_plan(
            replace(plan.plan, id="obsolete", payload_json=json.dumps(obsolete))
        )
        obsolete_url = "/v1/configuration-plans/obsolete"
        preview = (await client.get(obsolete_url)).json()
        assert preview["conflict_preview"] == [
            {"key": key, "state": "unavailable"} for key in ("rename", "old")
        ]
        rejected = await client.post(f"{obsolete_url}/apply")
        assert rejected.status_code == 409
        assert rejected.json()["code"] == "change_plan_not_pending"
        assert (await store.get_role(role.id)).name == "Original"
        assert not await store.list_change_plan_items("obsolete")
        assert (
            await store.get_change_plan("obsolete", "local-human", configuration=True)
        ).status.value == "pending_review"
        before = (await client.get(plan_url)).json()
        assert before["conflict_preview"] == [{"key": "rename", "state": "no_conflict_detected"}]
        await store.patch_role(role.id, lambda current: replace(current, name="Intervening"))
        stale = (await client.get(plan_url)).json()
        assert stale["review"] == before["review"]
        assert stale["conflict_preview"] == [
            {"key": "rename", "state": "conflict", "reason": "stale_target"}
        ]
        assert (await client.post(f"{plan_url}/decline")).status_code == 200
        async with open_sse(app, path, token="unused", last_event_id=event_id) as replay:
            _, also_submitted = await read_sse_event(replay)
            assert also_submitted["plan_id"] == "second"
            _, obsolete_event = await read_sse_event(replay)
            assert obsolete_event["plan_id"] == "obsolete"
            _, declined = await read_sse_event(replay)
            assert declined == {
                **event,
                "type": "configuration_plan.declined",
                "status": "declined",
                "participant_id": session.user_participant.id,
            }
        assert (await store.get_role(role.id)).name == "Intervening"


def test_configuration_approval_binds_human_and_preserves_stale_targets(tmp_path, monkeypatch):
    store = SqliteSessionStore(tmp_path / "sessions.db")

    async def seed():
        await store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True))
        await store.create_role(AgentRole(RoleId("stale"), "Stale"))
        await store.create_role(AgentRole(RoleId("fresh"), "Fresh"))

    asyncio.run(seed())
    backend = _SubmitBackend(
        {
            "items": [
                edit("stale", "role", "stale", name="Reviewed stale"),
                edit("fresh", "role", "fresh", name="Reviewed fresh"),
            ]
        }
    )
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Review roles")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        path = f"/v1/configuration-plans/{plan_id}"
        with monkeypatch.context() as patch:
            patch.setattr(
                app_module, "_viewer_author", lambda: replace(local_human_author(), kind="agent")
            )
            assert client.post(f"{path}/apply").status_code == 404
        assert client.post(f"{path}/apply", json={"items": []}).status_code == 400
        assert client.post(f"/v1/change-plans/{plan_id}/apply").status_code == 404
        assert (
            client.patch(
                "/v2/roles/stale",
                headers={"Content-Type": "application/merge-patch+json"},
                json={"name": "Intervening"},
            ).status_code
            == 200
        )
        response = client.post(f"{path}/apply")
        assert response.status_code == 200, response.text
        assert [(i["key"], i["state"]) for i in response.json()["items"]] == [
            ("fresh", "updated"),
            ("stale", "conflict"),
        ] or [(i["key"], i["state"]) for i in response.json()["items"]] == [
            ("stale", "conflict"),
            ("fresh", "updated"),
        ]
        assert client.get("/v1/roles/stale").json()["name"] == "Intervening"
        assert client.get("/v1/roles/fresh").json()["name"] == "Reviewed fresh"
        assert client.post(f"{path}/apply").status_code == 409


def test_configuration_approval_serializes_decisions_and_rechecks_grants(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = SqliteSessionStore(tmp_path / "sessions.db")
    asyncio.run(store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True)))
    backend = _SubmitBackend({"items": [create("role", "role", name="New role")]})
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Propose role")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        path = f"/v1/configuration-plans/{plan_id}"
        assert client.portal is not None

        async def revoke():
            await store.patch_agent(
                "agent",
                lambda agent: replace(
                    agent,
                    role_settings=AgentRoleSettings(
                        overrides=AgentSettingValues(change_plans=False)
                    ),
                ),
            )

        client.portal.call(revoke)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: client.post(f"{path}/apply"), range(2)))
        assert all(response.status_code in (200, 409) for response in responses)
        assert any(response.status_code == 200 for response in responses)
        applied = next(response.json() for response in responses if response.status_code == 200)
        assert applied["items"][0]["state"] == "failed"
        assert client.get("/v1/roles").json()["items"] == []


@pytest.mark.parametrize("intervening", [False, True])
@pytest.mark.parametrize("after_write", [False, True])
def test_managed_publication_recovers_without_overwriting_later_edits(
    tmp_path, monkeypatch, intervening, after_write
):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    asyncio.run(store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True)))
    resolved = resolve_configuration(
        config_paths=(), cwd=tmp_path, data_dir=tmp_path / "state", environ={}
    )
    managed = ManagedConfigurationStore(resolved, read_only=False, auth_enabled=False)
    backend = _SubmitBackend(
        {"items": [edit("config", "managed_config", None, server={"web_palette": "brown"})]}
    )
    app = make_app(
        store, backend=backend, configuration_review_enabled=True, managed_config_store=managed
    )
    with TestClient(app, base_url="http://localhost") as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Propose configuration")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        path = f"/v1/configuration-plans/{plan_id}"
        publish = managed.publish_plan_write

        def interrupt(intent, body):
            if after_write:
                publish(intent, body)
            raise RuntimeError("interrupted at publication")

        with monkeypatch.context() as patch:
            patch.setattr(managed, "publish_plan_write", interrupt)
            with pytest.raises(RuntimeError, match="interrupted"):
                client.post(f"{path}/apply")
    if after_write:
        assert managed.read()[1]["server"]["web_palette"] == "brown"
    if intervening:
        managed.patch(managed.read()[0], {"server": {"web_palette": "sand"}})
    reopened = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        make_app(reopened, configuration_review_enabled=True, managed_config_store=managed),
        base_url="http://localhost",
    ) as client:
        response = client.post(f"{path}/apply")
        assert response.status_code == 200, response.text
        assert response.json()["items"][0]["state"] == ("conflict" if intervening else "updated")
    assert managed.read()[1]["server"]["web_palette"] == ("sand" if intervening else "brown")


def test_changed_membership_skips_dependents_and_keeps_independent_edits(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")

    async def seed():
        await store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True))
        await store.create_agent(Agent("target", "Target"))
        await store.create_role(AgentRole(RoleId("shared"), "Shared"))
        await store.create_role(AgentRole(RoleId("independent"), "Independent"))

    asyncio.run(seed())
    backend = _SubmitBackend(
        {
            "items": [
                edit("shared", "role", "shared", overrides={"system_information": True}),
                create("new", "role", name="New role"),
                edit(
                    "dependent",
                    "agent",
                    "target",
                    settings={"role": {"kind": "item", "key": "new"}},
                ),
                edit("independent", "role", "independent", name="Changed"),
            ]
        }
    )
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Review changes")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        assert (
            client.post(
                "/v2/agents",
                json={
                    "name": "New assignment",
                    "backend_id": "stub",
                    "settings": {"role_id": "shared"},
                },
            ).status_code
            == 201
        )
        assert client.post("/v2/roles", json={"name": "New role"}).status_code == 201
        response = client.post(f"/v1/configuration-plans/{plan_id}/apply")
        assert response.status_code == 200, response.text
        states = {item["key"]: item["state"] for item in response.json()["items"]}
        assert states == {
            "shared": "conflict",
            "new": "conflict",
            "dependent": "skipped_dependency",
            "independent": "updated",
        }
        assert client.get("/v1/roles/independent").json()["name"] == "Changed"
        assert client.get("/v1/agents/target").json()["settings"].get("role_id") is None


def test_inherited_settings_change_conflicts_with_agent_edit(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")

    async def seed():
        await store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True))
        await store.create_role(AgentRole(RoleId("role"), "Role"))
        await store.create_agent(
            Agent("target", "Target", role_settings=AgentRoleSettings(RoleId("role")))
        )

    asyncio.run(seed())
    backend = _SubmitBackend({"items": [edit("target", "agent", "target", name="Reviewed")]})
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Review agent")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        assert (
            client.patch(
                "/v2/roles/role",
                headers={"Content-Type": "application/merge-patch+json"},
                json={"overrides": {"system_information": False}},
            ).status_code
            == 200
        )
        response = client.post(f"/v1/configuration-plans/{plan_id}/apply")
        assert response.status_code == 200, response.text
        assert response.json()["items"][0]["state"] == "conflict"
        assert client.get("/v1/agents/target").json()["name"] == "Target"


def test_database_outcome_and_edit_recover_together(tmp_path, monkeypatch):
    store = SqliteSessionStore(tmp_path / "sessions.db")

    async def seed():
        await store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True))
        await store.create_role(AgentRole(RoleId("one"), "One"))
        await store.create_role(AgentRole(RoleId("two"), "Two"))

    asyncio.run(seed())
    backend = _SubmitBackend(
        {
            "items": [
                edit("one", "role", "one", name="First"),
                edit("two", "role", "two", name="Second"),
            ]
        }
    )
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Review roles")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        append = store.append_change_plan_item

        async def interrupt(entry):
            if entry.item_key == "two":
                raise RuntimeError("interrupted before outcome")
            return await append(entry)

        with monkeypatch.context() as patch:
            patch.setattr(store, "append_change_plan_item", interrupt)
            with pytest.raises(RuntimeError, match="interrupted"):
                client.post(f"/v1/configuration-plans/{plan_id}/apply")
        assert client.get("/v1/roles/one").json()["name"] == "First"
        assert client.get("/v1/roles/two").json()["name"] == "Two"
    reopened = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        make_app(reopened, configuration_review_enabled=True), base_url="http://localhost"
    ) as client:
        response = client.post(f"/v1/configuration-plans/{plan_id}/apply")
        assert response.status_code == 200, response.text
        assert [item["state"] for item in response.json()["items"]] == ["updated", "updated"]
        assert client.get("/v1/roles/two").json()["name"] == "Second"


def test_linked_configuration_creations_survive_restart(tmp_path):
    from aodev_server.change_plan_config import ChangePlanSettings

    store = SqliteSessionStore(tmp_path / "sessions.db")
    asyncio.run(store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True)))
    backend = _SubmitBackend(
        {
            "items": [
                create("workspace", "workspace", name="Workspace", directory="workspace"),
                create(
                    "project",
                    "project",
                    name="Project",
                    workspace={"kind": "item", "key": "workspace"},
                    directory="project",
                    board_enabled=True,
                ),
                create("role", "role", name="Role", overrides={"system_information": False}),
                create("skill", "skill", name="Guide", description="Guide", body="Instructions"),
                create(
                    "agent",
                    "agent",
                    name="Worker",
                    backend_id="stub",
                    workspace={"kind": "item", "key": "workspace"},
                    skills=[{"kind": "item", "key": "skill"}],
                    settings={"role": {"kind": "item", "key": "role"}},
                ),
            ]
        }
    )
    settings = ChangePlanSettings(tmp_path, frozenset({"agent"}))
    with TestClient(
        make_app(
            store, backend=backend, configuration_review_enabled=True, change_plan_settings=settings
        ),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Review setup")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        response = client.post(f"/v1/configuration-plans/{plan_id}/apply")
        assert response.status_code == 200, response.text
        assert [item["state"] for item in response.json()["items"]] == ["created"] * 5, (
            response.json()["items"]
        )
        outcomes = {item["key"]: item["resource_id"] for item in response.json()["items"]}
        assert (tmp_path / "workspace" / "project").is_dir()
        worker = client.get(f"/v1/agents/{outcomes['agent']}").json()
        assert worker["settings"]["role_id"] == outcomes["role"]
    reopened = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(
        make_app(reopened, configuration_review_enabled=True, change_plan_settings=settings),
        base_url="http://localhost",
    ) as client:
        detail = client.get(f"/v1/configuration-plans/{plan_id}").json()
        assert detail["status"] == "applied"
        assert len(detail["items"]) == 5


def test_unavailable_target_does_not_block_independent_edits(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")

    async def seed():
        await store.create_agent(Agent("agent", "Proposer", change_plans_enabled=True))
        await store.create_role(AgentRole(RoleId("gone"), "Gone"))
        await store.create_role(AgentRole(RoleId("other"), "Other"))

    asyncio.run(seed())
    backend = _SubmitBackend(
        {
            "items": [
                edit("gone", "role", "gone", name="Reviewed"),
                edit("other", "role", "other", name="Independent"),
            ]
        }
    )
    with TestClient(
        make_app(store, backend=backend, configuration_review_enabled=True),
        base_url="http://localhost",
    ) as client:
        session = client.post("/v1/sessions", json={"agent_id": "agent"})
        run_turn(client, session.headers["location"], "Review roles")
        plan_id = client.get("/v1/configuration-plans").json()["items"][0]["id"]
        assert client.portal is not None

        async def archive():
            await store.archive_role(RoleId("gone"))

        client.portal.call(archive)
        response = client.post(f"/v1/configuration-plans/{plan_id}/apply")
        assert response.status_code == 200, response.text
        assert {item["key"]: item["state"] for item in response.json()["items"]} == {
            "gone": "conflict",
            "other": "updated",
        }
        assert client.get("/v1/roles/other").json()["name"] == "Independent"


async def test_mcp_selection_can_be_proposed_but_connection_edits_are_operator_only(tmp_path):
    from aodev_core.runtime import Uuid4IdGenerator
    from aodev_server.integrations import IntegrationCredentials
    from aodev_server.mcp.service import McpIntegrationService
    from aodev_store.mcp import McpRecord

    store, current = await context(tmp_path)
    await store.create_mcp_integration(
        McpRecord("mcp-fixture", "MCP", {"type": "stdio", "command": "/fixture"})
    )
    current.snapshot = await store.configuration_plan_snapshot(current.snapshot.session.id)
    current.defaults = replace(
        current.defaults,
        mcp_service=McpIntegrationService(store, IntegrationCredentials(None), Uuid4IdGenerator()),
    )
    result = await prepare_review(
        parse(
            create(
                "role", "role", name="MCP role", overrides={"integrations": {"mcp-fixture": True}}
            )
        ),
        current,
    )
    assert result.items[0]["operation"]["fields"]["overrides"]["integrations"] == {
        "mcp-fixture": True
    }
    with pytest.raises(InvalidChangePlan):
        await prepare_review(parse(edit("mcp", "integration", "mcp-fixture", skill=None)), current)


async def test_stored_session_assignment_fields_are_rejected_on_application(tmp_path):
    from types import SimpleNamespace

    from aodev_server.configuration_plan_application import _apply_item

    store, current = await context(tmp_path)
    session_id = current.snapshot.session.id
    item = SimpleNamespace(
        kind="session",
        operation="update",
        fields={"title": "New", "session_role_ids": ["role"]},
        key="session",
        target_id=session_id,
    )
    with pytest.raises(ValueError, match="not configurable"):
        await _apply_item(
            store,
            item,
            SimpleNamespace(synthetic={}),
            {},
            SimpleNamespace(),
            None,
            None,
            None,
        )
    assert (await store.get(session_id)).title == ""
