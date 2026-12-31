"""HTTP coverage for project OpenSpec support."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import httpx
from aodev_core.domain import AgentConfig, Project
from aodev_server.openspec import OpenSpecChangeObserver, OpenSpecCliProbe
from aodev_store import InMemorySessionStore, SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _build_app, _settings

MERGE = "application/merge-patch+json"
INSTALL_LOCATION = "/opt/openspec-secret/bin"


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
        version = "1.16.1" if name.endswith("-unsupported") else "2.5.0"
        if name.endswith("-no-cli"):
            raise FileNotFoundError("openspec")
        payload = {
            "schemaVersion": 1,
            "version": version,
            "install": {
                "location": INSTALL_LOCATION,
                "packageManager": None,
                "scope": "standalone",
            },
        }
        return 0, json.dumps(payload).encode(), b""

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
        assert "openspec-artifact-references" not in info["capabilities"]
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
            assert "openspec-artifact-references" in info["capabilities"]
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
            assert INSTALL_LOCATION not in enabled.text

            state_response = await client.get(f"{path}/openspec")
            assert state_response.status_code == 200
            assert INSTALL_LOCATION not in state_response.text
            state = state_response.json()
            assert state["compatibility"]["supported"] is True
            assert state["compatibility"]["version"] == "2.5.0"
            assert state["compatibility"]["install_scope"] == "standalone"
            assert state["compatibility"]["supported_range"] == ">=2.5.0 <2.6.0"
            assert "location" not in state["compatibility"]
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
                assert INSTALL_LOCATION not in response.text
                assert (await client.get(path)).json()["openspec_enabled"] is False
                if code == "openspec_version_unsupported":
                    assert "1.16.1" in response.json()["detail"]
                    assert ">=2.5.0 <2.6.0" in response.json()["detail"]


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
            resolver = await anonymous.get(
                f"/v1/workspaces/{project.workspace_id}/projects/{project.id}/openspec/resolve",
                params={"change": "add-greeting"},
            )
            assert (resolver.status_code, resolver.json()["code"]) == (401, "unauthorized")


async def test_probe_rechecks_when_stale(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _seed_project(workspace)
    version = {"value": "2.5.0"}

    async def runner(directory, time_limit, output_cap):
        payload = {
            "schemaVersion": 1,
            "version": version["value"],
            "install": {
                "location": INSTALL_LOCATION,
                "packageManager": None,
                "scope": "standalone",
            },
        }
        return 0, json.dumps(payload).encode(), b""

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
            enabled = await client.get(f"{path}/openspec")
            assert enabled.status_code == 200
            assert enabled.json()["compatibility"]["version"] == "2.5.0"
            assert INSTALL_LOCATION not in enabled.text

            version["value"] = "1.16.1"
            downgraded = await client.get(f"{path}/openspec")
            assert (downgraded.status_code, downgraded.json()["code"]) == (
                409,
                "openspec_version_unsupported",
            )
            assert "1.16.1" in downgraded.json()["detail"]
            assert ">=2.5.0 <2.6.0" in downgraded.json()["detail"]
            assert INSTALL_LOCATION not in downgraded.text
            resolver = await client.get(
                f"{path}/openspec/resolve",
                params={"change": "add-greeting", "lookup_archive": True},
            )
            assert (resolver.status_code, resolver.json()["code"]) == (
                409,
                "openspec_version_unsupported",
            )
            assert "archive_candidates" not in resolver.json()
            project_response = await client.get(path)
            assert project_response.json()["openspec_enabled"] is True
            assert INSTALL_LOCATION not in project_response.text

            version["value"] = "2.5.12"
            restored = await client.get(f"{path}/openspec")
            assert restored.status_code == 200
            assert restored.json()["compatibility"]["version"] == "2.5.12"
            assert INSTALL_LOCATION not in restored.text
            detail = await client.get(f"{path}/openspec/changes/add-greeting")
            assert detail.status_code == 200
            assert INSTALL_LOCATION not in detail.text


async def test_task_markers_match_summary_detail_and_archive(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project_root = _seed_project(workspace)
    active = project_root / "openspec" / "changes" / "add-greeting" / "tasks.md"
    active.write_text(
        "\n".join(
            [
                "# Tasks",
                "",
                "- [x] Done",
                "- [] Empty marker",
                "- [ x] Padded lower",
                "- [ X ] Padded upper",
                "- [~] Unknown marker",
                "- Plain note",
                "  - [x] Nested complete",
                "  - [ ] Nested open",
                "* [ ] Star open",
                "+ [X] Plus complete",
                "1. [x] Ordered complete",
                "1) [ ] Ordered paren open",
                "- [xx] Too long",
            ]
        )
        + "\n"
    )
    archived_tasks = (
        project_root / "openspec" / "changes" / "archive" / "2026-01-01-old-change" / "tasks.md"
    )
    archived_tasks.write_text(
        "\n".join(
            [
                "- [x] Archived complete",
                "- [] Archived empty",
                "  - [~] Archived nested unknown",
                "- [ X ] Archived padded",
                "- Plain archived note",
            ]
        )
        + "\n"
    )
    store = InMemorySessionStore()
    app = _build_app(store=store, workspace_root=workspace, openspec_probe=_probe())
    async with app.router.lifespan_context(app):
        async with await _client(app) as client:
            workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
            project = await _create_project(client, workspace_id, "openspec-fixture")
            path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
            enabled = await client.patch(
                path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
            )
            assert enabled.status_code == 200

            state = (await client.get(f"{path}/openspec")).json()
            summary = next(item for item in state["changes"] if item["name"] == "add-greeting")
            detail = (await client.get(f"{path}/openspec/changes/add-greeting")).json()
            assert (detail["completed_tasks"], detail["total_tasks"]) == (6, 11)
            assert (summary["completed_tasks"], summary["total_tasks"]) == (
                detail["completed_tasks"],
                detail["total_tasks"],
            )
            tasks = {task["text"]: task["completed"] for task in detail["tasks"]}
            assert tasks["Done"] is True
            assert tasks["Empty marker"] is False
            assert tasks["Padded lower"] is True
            assert tasks["Padded upper"] is True
            assert tasks["Unknown marker"] is False
            assert tasks["Nested complete"] is True
            assert tasks["Nested open"] is False
            assert tasks["Star open"] is False
            assert tasks["Plus complete"] is True
            assert tasks["Ordered complete"] is True
            assert tasks["Ordered paren open"] is False
            assert "Plain note" not in tasks
            assert "Too long" not in tasks
            assert len(detail["tasks"]) == 11

            archive = (await client.get(f"{path}/openspec/archive")).json()
            archived_summary = next(
                item for item in archive["changes"] if item["name"] == "2026-01-01-old-change"
            )
            archived_detail = (
                await client.get(f"{path}/openspec/archive/2026-01-01-old-change")
            ).json()
            assert (archived_detail["completed_tasks"], archived_detail["total_tasks"]) == (2, 4)
            assert (archived_summary["completed_tasks"], archived_summary["total_tasks"]) == (
                archived_detail["completed_tasks"],
                archived_detail["total_tasks"],
            )
            archived_by_text = {
                task["text"]: task["completed"] for task in archived_detail["tasks"]
            }
            assert archived_by_text == {
                "Archived complete": True,
                "Archived empty": False,
                "Archived nested unknown": False,
                "Archived padded": True,
            }


async def test_resolver_is_read_only_and_preserves_exact_selectors(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project_root = _seed_project(workspace)
    changes = project_root / "openspec" / "changes"
    name, capability = "greeting #1", "welcome β"
    change = changes / name
    delta = change / "specs" / capability / "spec.md"
    delta.parent.mkdir(parents=True)
    delta.write_text("# Welcome\n")
    (change / "tasks.md").write_text("## 1. First\n- [x] Done\n\n## 1. Second\n")
    for directory, created in (
        ("2026-01-01-greeting #1", "2025-12-31"),
        ("2026-01-02-greeting #1", None),
    ):
        entry = changes / "archive" / directory
        entry.mkdir()
        if created is not None:
            (entry / ".openspec.yaml").write_text(f"created: {created}\n")

    database = tmp_path / "sessions.db"
    store = SqliteSessionStore(database)
    app = _build_app(store=store, workspace_root=workspace, openspec_probe=_probe())
    async with app.router.lifespan_context(app):
        async with await _client(app) as client:
            workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
            project = await _create_project(client, workspace_id, project_root.name)
            path = f"/v1/workspaces/{workspace_id}/projects/{project['id']}"
            chat = await client.post(
                "/v1/sessions", json={"backend_id": "stub", "project_id": project["id"]}
            )
            assert chat.status_code == 201, chat.text
            session_id = chat.json()["id"]
            assert (
                await client.patch(
                    path, json={"openspec_enabled": True}, headers={"Content-Type": MERGE}
                )
            ).status_code == 200
            events = await store.list_session_feed_events(session_id, "viewer", after=0)
            assert events and [event.type for event in events] == ["openspec.updated"]
            before = {
                file: (file.read_bytes(), file.stat().st_mtime_ns)
                for file in changes.rglob("*")
                if file.is_file()
            }
            endpoint = f"{path}/openspec/resolve"

            with closing(sqlite3.connect(database)) as audit:
                version = audit.execute("PRAGMA data_version").fetchone()
                result = await client.get(
                    endpoint, params={"change": name, "artifact": "specs", "capability": capability}
                )
                assert result.status_code == 200, result.text
                assert result.json() == {
                    "project_id": project["id"],
                    "reference": {
                        "change": name,
                        "archived": False,
                        "artifact": "specs",
                        "capability": capability,
                    },
                    "created": None,
                }
                artifact = await client.get(
                    f"{path}/openspec/changes/{quote(name)}/specs/{quote(capability)}"
                )
                assert artifact.status_code == 200, artifact.text
                assert artifact.json()["text"] == "# Welcome\n"

                archive = await client.get(
                    endpoint, params={"change": name, "lookup_archive": True}
                )
                assert archive.status_code == 409
                assert archive.headers["content-type"] == "application/problem+json"
                assert archive.json()["code"] == "openspec_reference_ambiguous"
                assert archive.json()["archive_candidates"] == [
                    {"name": "2026-01-01-greeting #1", "created": "2025-12-31"},
                    {"name": "2026-01-02-greeting #1"},
                ]
                sections = await client.get(
                    endpoint, params={"change": name, "artifact": "tasks", "section": "1"}
                )
                assert sections.status_code == 409
                assert sections.json()["code"] == "openspec_reference_ambiguous"
                assert sections.json()["section_candidates"] == [
                    {"key": "1", "heading": "1. First", "line": 1},
                    {"key": "1", "heading": "1. Second", "line": 4},
                ]
                missing = await client.get(
                    endpoint, params={"change": name, "artifact": "tasks", "section": "missing"}
                )
                assert (missing.status_code, missing.json()["code"]) == (
                    404,
                    "openspec_section_not_found",
                )
                invalid = await client.get(endpoint, params={"change": name, "section": "1"})
                assert (invalid.status_code, invalid.json()["code"]) == (400, "validation_error")
                assert invalid.json()["errors"] == ["section"]
                assert audit.execute("PRAGMA data_version").fetchone() == version
            assert await store.list_session_feed_events(session_id, "viewer", after=0) == events
            assert {
                file: (file.read_bytes(), file.stat().st_mtime_ns)
                for file in changes.rglob("*")
                if file.is_file()
            } == before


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
