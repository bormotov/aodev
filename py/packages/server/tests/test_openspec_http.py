"""HTTP coverage for project OpenSpec support."""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

import httpx
from aodev_core.domain import AgentConfig, Project
from aodev_server.openspec import OpenSpecChangeObserver, OpenSpecCliProbe
from aodev_store import InMemorySessionStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _build_app, _settings

MERGE = "application/merge-patch+json"


def _seed_project(workspace: Path, name: str = "openspec-fixture") -> Path:
    project = workspace / name
    change = project / "openspec" / "changes" / "add-greeting"
    change.mkdir(parents=True)
    (change / ".openspec.yaml").write_text('schema: "spec-driven"\ncreated: "2026-12-09"\n')
    (change / "proposal.md").write_text("# Proposal\n\nAdd a greeting.\n")
    (change / "design.md").write_text("# Design\n\nGreet.\n")
    (change / "tasks.md").write_text(
        "- [x] First step\n- [x] Second step\n- [ ] Third step\n- Plain note\n"
    )
    specs = change / "specs" / "greeting"
    specs.mkdir(parents=True)
    (specs / "spec.md").write_text("# greeting\n\n## ADDED Requirements\n")
    archived = project / "openspec" / "changes" / "archive" / "2026-01-01-old-change"
    archived.mkdir(parents=True)
    (archived / ".openspec.yaml").write_text('schema: "spec-driven"\n')
    (archived / "proposal.md").write_text("# Old proposal\n")
    (archived / "tasks.md").write_text("- [x] Done\n")
    return project


def _probe() -> OpenSpecCliProbe:
    async def runner(directory, time_limit, output_cap):
        name = Path(directory).name
        version = "2.0.0" if name.endswith("-unsupported") else "1.16.1"
        if name.endswith("-no-cli"):
            raise FileNotFoundError("openspec")
        return 0, json.dumps({"version": version, "install": {"scope": "global"}}).encode(), b""

    return OpenSpecCliProbe(runner=runner)


async def _client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


async def _create_project(client, workspace: str, directory: str) -> dict:
    response = await client.post(
        f"/v1/workspaces/{workspace}/projects",
        json={"name": f"OpenSpec {directory} {uuid4().hex}", "directory": directory},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_capability_requires_a_probe(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    with TestClient(_build_app(store=InMemorySessionStore(), workspace_root=workspace)) as client:
        info = client.get("/v1/info").json()
        assert "projects" in info["capabilities"]
        assert "openspec" not in info["capabilities"]
        project = client.post(
            f"/v1/workspaces/{info['active_workspace_id']}/projects",
            json={"name": "No probe"},
        ).json()
        assert "openspec_enabled" not in project


async def test_enable_and_read_openspec(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _seed_project(workspace)
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = _build_app(store=store, workspace_root=workspace, openspec_probe=_probe())
    async with app.router.lifespan_context(app):
        async with await _client(app) as client:
            info = (await client.get("/v1/info")).json()
            assert "openspec" in info["capabilities"]
            workspace_id = info["active_workspace_id"]
            project = await _create_project(client, workspace_id, "openspec-fixture")
            path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
            assert project["openspec_enabled"] is False
            assert (await client.get(f"{path}/openspec")).status_code == 404

            enabled = await client.patch(
                path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
            )
            assert enabled.status_code == 200, enabled.text
            assert enabled.json()["openspec_enabled"] is True

            state = (await client.get(f"{path}/openspec")).json()
            assert state["compatibility"]["supported"] is True
            assert state["compatibility"]["version"] == "1.16.1"
            change = next(item for item in state["changes"] if item["name"] == "add-greeting")
            assert (change["completed_tasks"], change["total_tasks"]) == (2, 3)

            detail = (await client.get(f"{path}/openspec/changes/add-greeting")).json()
            assert detail["delta_capabilities"] == ["greeting"]
            assert [task["text"] for task in detail["tasks"]][:3] == [
                "First step",
                "Second step",
                "Third step",
            ]

            artifact = await client.get(f"{path}/openspec/changes/add-greeting/artifacts/proposal")
            assert artifact.status_code == 200
            assert artifact.json()["text"] == "# Proposal\n\nAdd a greeting.\n"

            delta = await client.get(f"{path}/openspec/changes/add-greeting/specs/greeting")
            assert delta.status_code == 200
            assert delta.json()["path"] == "specs/greeting/spec.md"

            archive = (await client.get(f"{path}/openspec/archive")).json()
            assert [item["name"] for item in archive["changes"]] == ["2026-01-01-old-change"]
            archived = await client.get(f"{path}/openspec/archive/2026-01-01-old-change")
            assert archived.status_code == 200
            assert (
                await client.get(f"{path}/openspec/archive/2026-01-01-old-change/artifacts/design")
            ).json()["code"] == "openspec_file_not_found"

            unknown = await client.get(f"{path}/openspec/changes/missing")
            assert (unknown.status_code, unknown.json()["code"]) == (
                404,
                "openspec_change_not_found",
            )

            disabled = await client.patch(
                path, json={"openspec_enabled": False}, headers={"Content-Type": MERGE}
            )
            assert disabled.json()["openspec_enabled"] is False
            assert (await client.get(f"{path}/openspec")).json()["code"] == ("openspec_unavailable")


async def test_enabling_failures_leave_project_disabled(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _seed_project(workspace, "openspec-fixture-unsupported")
    _seed_project(workspace, "openspec-fixture-no-cli")
    store = InMemorySessionStore()
    app = _build_app(store=store, workspace_root=workspace, openspec_probe=_probe())
    async with app.router.lifespan_context(app):
        async with await _client(app) as client:
            workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
            for directory, code in (
                ("openspec-fixture-unsupported", "openspec_version_unsupported"),
                ("openspec-fixture-no-cli", "openspec_cli_unavailable"),
            ):
                project = await _create_project(client, workspace_id, directory)
                path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
                response = await client.patch(
                    path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
                )
                assert (response.status_code, response.json()["code"]) == (409, code)
                assert (await client.get(path)).json()["openspec_enabled"] is False


async def test_symbolic_links_and_store_declarations_stay_inside(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project_root = _seed_project(workspace)
    change = project_root / "openspec" / "changes" / "add-greeting"
    outside = tmp_path / "outside.md"
    outside.write_text("SECRET\n")
    (change / "design.md").unlink()
    os.symlink(outside, change / "design.md")
    (project_root / "openspec" / "config.yaml").write_text(f"store: {tmp_path / 'elsewhere'}\n")
    store = InMemorySessionStore()
    app = _build_app(store=store, workspace_root=workspace, openspec_probe=_probe())
    async with app.router.lifespan_context(app):
        async with await _client(app) as client:
            workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
            project = await _create_project(client, workspace_id, "openspec-fixture")
            path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
            await client.patch(
                path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
            )
            detail = (await client.get(f"{path}/openspec/changes/add-greeting")).json()
            design = next(item for item in detail["artifacts"] if item["id"] == "design")
            assert design["present"] is False
            response = await client.get(f"{path}/openspec/changes/add-greeting/artifacts/design")
            assert response.status_code == 404
            assert "SECRET" not in response.text
            assert (await client.get(f"{path}/openspec")).status_code == 200


async def test_unauthenticated_reads_are_refused(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _seed_project(workspace)
    store = SqliteSessionStore(tmp_path / "sessions.db")
    settings = _settings(auth_enabled=True, token="test-token")
    app = _build_app(
        store=store, workspace_root=workspace, settings=settings, openspec_probe=_probe()
    )
    async with app.router.lifespan_context(app):
        info = (await (await _client(app)).get("/v1/info")).json()
        project = Project(
            "project",
            info["active_workspace_id"],
            "OpenSpec",
            str(workspace / "openspec-fixture"),
        )
        await store.create_project(project)
        await store.set_openspec_enabled(project.workspace_id, project.id, True)
        async with await _client(app) as anonymous:
            response = await anonymous.get(
                f"/v1/workspaces/{project.workspace_id}/projects/{project.id}/openspec"
            )
            assert response.status_code == 401


async def test_probe_rechecks_when_stale(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _seed_project(workspace)
    version = {"value": "1.16.1"}

    async def runner(directory, time_limit, output_cap):
        return 0, json.dumps({"version": version["value"]}).encode(), b""

    probe = OpenSpecCliProbe(runner=runner, cache_seconds=0)
    store = InMemorySessionStore()
    app = _build_app(store=store, workspace_root=workspace, openspec_probe=probe)
    async with app.router.lifespan_context(app):
        async with await _client(app) as client:
            workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
            project = await _create_project(client, workspace_id, "openspec-fixture")
            path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
            await client.patch(
                path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
            )
            assert (await client.get(f"{path}/openspec")).status_code == 200
            version["value"] = "2.0.0"
            response = await client.get(f"{path}/openspec")
            assert (response.status_code, response.json()["code"]) == (
                409,
                "openspec_version_unsupported",
            )
            assert "2.0.0" in response.json()["detail"]


async def test_change_events_reach_sessions_and_replay(tmp_path) -> None:
    from test_change_plan_http import open_sse, read_sse_event

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _seed_project(workspace)
    token = "test-token"
    store = SqliteSessionStore(tmp_path / "sessions.db")
    settings = _settings(auth_enabled=True, token=token)
    app = _build_app(
        store=store, workspace_root=workspace, settings=settings, openspec_probe=_probe()
    )
    async with app.router.lifespan_context(app):
        from test_change_plan_http import http_client

        async with http_client(app, token=token) as client:
            info = (await client.get("/v1/info")).json()
            workspace_id = info["active_workspace_id"]
            project = await _create_project(client, workspace_id, "openspec-fixture")
            other = await _create_project(client, workspace_id, "openspec-fixture")
            path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
            session = (
                await client.post(
                    "/v1/sessions",
                    json={"backend_id": "stub", "project_id": project["id"]},
                )
            ).json()
            sibling = (
                await client.post(
                    "/v1/sessions",
                    json={"backend_id": "stub", "project_id": project["id"]},
                )
            ).json()
            other_session = (
                await client.post(
                    "/v1/sessions",
                    json={"backend_id": "stub", "project_id": other["id"]},
                )
            ).json()
            other_path = f"/v1/workspaces/{workspace_id}/projects/{other['id']}"

            async with open_sse(app, f"/v1/sessions/{session['id']}/events", token=token) as live:
                assert (
                    await client.patch(
                        path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
                    )
                ).status_code == 200
                event_id, event = await read_sse_event(live)
                assert event == {
                    "type": "openspec.updated",
                    "session_id": session["id"],
                    "project_id": project["id"],
                }

            async with open_sse(
                app, f"/v1/sessions/{sibling['id']}/events", token=token
            ) as sibling_live:
                assert (
                    await client.patch(
                        path, json={"openspec_enabled": False}, headers={"Content-Type": MERGE}
                    )
                ).status_code == 200
                _, sibling_event = await read_sse_event(sibling_live)
                assert sibling_event["project_id"] == project["id"]

            # The other project's feed carries no OpenSpec events.
            assert (
                await store.list_session_feed_events(other_session["id"], "viewer", after=0)
            ) == ()
            moved = await client.patch(
                f"/v1/sessions/{session['id']}",
                json={"project_id": other["id"]},
                headers={"Content-Type": MERGE},
            )
            assert moved.status_code == 200 and moved.json()["project_id"] == other["id"]
            await client.patch(
                path, json={"openspec_enabled": False}, headers={"Content-Type": MERGE}
            )
            assert (
                await store.list_session_feed_events(
                    session["id"], "viewer", after=int(event_id, 16)
                )
            ) == ()
            await client.patch(
                other_path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
            )
            other_events = await store.list_session_feed_events(
                other_session["id"], "viewer", after=0
            )
            assert other_events is not None
            assert [event.project_id for event in other_events] == [other["id"]]
            moved_events = await store.list_session_feed_events(
                session["id"], "viewer", after=int(event_id, 16)
            )
            assert moved_events is not None
            assert [event.project_id for event in moved_events] == [other["id"]]

            async with open_sse(
                app,
                f"/v1/sessions/{session['id']}/events",
                token=token,
                last_event_id=format(moved_events[0].sequence, "x"),
            ) as replay:
                await client.patch(
                    other_path,
                    json={"openspec_enabled": False},
                    headers={"Content-Type": MERGE},
                )
                _, replayed = await read_sse_event(replay)
                assert replayed["type"] == "openspec.updated"
                assert replayed["project_id"] == other["id"]


async def test_observer_records_one_event_per_change(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project_root = _seed_project(workspace)
    store = SqliteSessionStore(tmp_path / "sessions.db")
    project = await store.create_project(
        Project("project", "workspace", "OpenSpec", str(project_root))
    )
    await store.set_openspec_enabled(project.workspace_id, project.id, True)
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=project.workspace_id, project_id=project.id
    )
    observer = OpenSpecChangeObserver(store)
    await observer.baseline(project.id, project_root)
    anchor = await store.latest_session_feed_event(session.id, "viewer")
    await observer.observe(session)
    assert await store.latest_session_feed_event(session.id, "viewer") == anchor

    tasks = project_root / "openspec" / "changes" / "add-greeting" / "tasks.md"
    tasks.write_text("- [x] First step\n")
    await observer.observe(session)
    events = await store.list_session_feed_events(session.id, "viewer", after=anchor)
    assert events is not None
    assert [event.type for event in events] == ["openspec.updated"]
    await store.aclose()
