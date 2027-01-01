"""Artifact validation, occurrence reconciliation and the HTTP read surfaces."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from aodev_core.board_artifacts import ArtifactInput, ArtifactStatus, OpenSpecReference
from aodev_core.domain import AgentConfig, Author, Project
from aodev_core.openspec import OpenSpecProbeResult
from aodev_core.task_session_links import TaskLinkSource
from aodev_server.board_artifacts import BoardArtifactReader
from aodev_server.openspec import (
    OpenSpecChangeObserver,
    OpenSpecCliUnavailable,
    OpenSpecFileNotFound,
    OpenSpecReader,
    OpenSpecSectionAmbiguous,
    OpenSpecSectionNotFound,
    StubOpenSpecProbe,
)
from aodev_store import InMemorySessionStore, SqliteSessionStore
from test_api import FakeBackend, _build_app, _settings
from test_http_board_work import TOKEN
from test_http_skills import checked

OWNER = Author("user", "local-human")
AGENT = Author("agent", "agent")
SCOPE = "workspace", "project"
MERGE = {"content-type": "application/merge-patch+json"}


def change(path: Path, created: str) -> Path:
    path.mkdir(parents=True)
    (path / ".openspec.yaml").write_text(f"created: {created}\nskip_specs: true\n")
    (path / "tasks.md").write_text(
        "## 2. Verify\n- [ ] Run the checks\n## Duplicate\n## Duplicate\n"
    )
    (path / "design.md").write_text("# Design\n")
    delta = path / "specs" / "example"
    delta.mkdir(parents=True)
    (delta / "spec.md").write_text("# Example\n")
    return path


def ref(artifact=None, *, name="test-change", archived=False, **selectors):
    return ArtifactInput(OpenSpecReference(name, archived, artifact, **selectors))


async def project_for(store, root: Path) -> Project:
    await store.create_project(Project(SCOPE[1], SCOPE[0], "Project", str(root)))
    await store.set_board_enabled(*SCOPE, True)
    return await store.set_openspec_enabled(*SCOPE, True)


async def feed_types(store, session):
    events = await store.list_session_feed_events(session.id, OWNER.id, after=0)
    return [event.type for event in events]


async def test_fresh_exact_targets_and_compatibility(tmp_path):
    root = tmp_path / "project"
    changes = root / "openspec" / "changes"
    active = change(changes / "test-change", "2026-12-01")
    archived = change(changes / "archive" / "old-test-change", "2026-11-01")
    (active / "proposal.md").symlink_to(archived / "design.md")
    probe = StubOpenSpecProbe()
    store = InMemorySessionStore()
    project = await project_for(store, root)
    reader = BoardArtifactReader(store, probe)
    plan = ref("tasks", section="2")
    exact = ref("specs", name=archived.name, archived=True, capability="example")
    skipped = change(changes / "skipped", "2026-12-02")
    (skipped / "specs" / "example" / "spec.md").unlink()
    entries = await reader.prepare(project, (plan, exact, ref("specs", name="skipped")))
    assert [link.requested for link in entries] == [plan, exact, ref("specs", name="skipped")]
    assert [str(link.change_created) for link in entries] == [
        "2026-12-01",
        "2026-11-01",
        "2026-12-02",
    ]
    with pytest.raises(OpenSpecFileNotFound):
        await reader.prepare(project, (plan, ref("proposal")))
    with pytest.raises(OpenSpecFileNotFound):
        await reader.prepare(project, (ref("specs", capability="Example"),))
    with pytest.raises(OpenSpecSectionNotFound):
        await reader.prepare(project, (ref("tasks", section="02"),))
    with pytest.raises(OpenSpecSectionAmbiguous):
        await reader.prepare(project, (ref("tasks", section="Duplicate"),))
    probe.set(root.name, OpenSpecProbeResult(False, False))
    with pytest.raises(OpenSpecCliUnavailable):
        await reader.prepare(project, (plan,))
    assert not await store.list_board_artifacts(*SCOPE)


async def test_reuse_two_moves_between_observations_and_fixed_destination(tmp_path):
    path = tmp_path / "sessions.db"
    root = tmp_path / "project"
    changes = root / "openspec" / "changes"
    day = datetime.now(UTC).date()
    older = change(changes / "archive" / "2026-01-01-test-change", "2026-01-01")
    original = change(changes / "test-change", "2026-01-02")
    store = SqliteSessionStore(path)
    project = await project_for(store, root)
    probe = StubOpenSpecProbe()
    reader = BoardArtifactReader(store, probe)
    plan = ref("tasks", section="2")
    (a,) = await reader.prepare(project, (plan,))
    fixed_target = ref("design", name=older.name, archived=True)
    (fixed,) = await reader.prepare(project, (fixed_target,))
    card = await store.create_board_card(*SCOPE, creation_id="a", title="A", artifacts=(a, fixed))
    assert a.archive_baseline == (older.name,)
    await store.aclose()

    first_archive = older.parent / f"{day}-test-change"
    original.rename(first_archive)
    original = change(changes / "test-change", "2026-01-03")
    # Capture the second occurrence before either link is reconciled.
    store = SqliteSessionStore(path)
    reader = BoardArtifactReader(store, probe)
    from aodev_server.board_artifacts import _prepare

    (b,) = _prepare(OpenSpecReader(root), project.id, (plan,))
    await store.create_board_card(*SCOPE, creation_id="b", title="B", artifacts=(b,))
    second_archive = older.parent / f"{day + timedelta(days=1)}-test-change"
    original.rename(second_archive)
    (first_archive / "tasks.md").unlink()
    change(changes / "test-change", "2026-01-04")
    probe.set(root.name, OpenSpecProbeResult(False, False))
    assert {item.status for item in await reader.read(project)} == {ArtifactStatus.UNAVAILABLE}
    assert {link.reference.change for link in await store.list_board_artifacts(*SCOPE)} == {
        older.name,
        original.name,
    }

    probe.set(root.name, OpenSpecProbeResult(True, True))
    items = await reader.read(project)
    assert {
        (item.link.reference.change, item.status, item.change_identified) for item in items
    } == {
        (older.name, ArtifactStatus.AVAILABLE, True),
        (first_archive.name, ArtifactStatus.UNAVAILABLE, True),
        (second_archive.name, ArtifactStatus.AVAILABLE, True),
    }
    assert {link.reference.change for link in await store.list_board_artifacts(*SCOPE)} == {
        older.name,
        first_archive.name,
        second_archive.name,
    }
    assert (await store.get_board_card(*SCOPE, card.id)).title == "A"
    await store.aclose()


async def test_observer_batches_owners_and_ambiguous_current_remains_unresolved(tmp_path):
    root = tmp_path / "project"
    changes = root / "openspec" / "changes"
    original = change(changes / "test-change", "2026-01-02")
    store = InMemorySessionStore()
    project = await project_for(store, root)
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=SCOPE[0], project_id=SCOPE[1]
    )
    service = BoardArtifactReader(store, StubOpenSpecProbe())
    (artifact,) = await service.prepare(project, (ref("design"),))
    for name in "ab":
        await store.create_board_card(*SCOPE, creation_id=name, title=name, artifacts=(artifact,))
    observer = OpenSpecChangeObserver(store, service.observe)
    day = datetime.now(UTC).date()
    archive = changes / "archive" / f"{day}-test-change"
    archive.parent.mkdir()
    await observer.baseline(project.id, root)
    before = await feed_types(store, session)
    original.rename(archive)
    change(original, "2026-01-02")
    await observer.observe(session)
    ambiguous = await service.read(project)
    assert len(ambiguous) == 2
    assert all(
        link.status == ArtifactStatus.AMBIGUOUS and not link.change_identified for link in ambiguous
    )
    assert (await feed_types(store, session))[len(before) :] == ["openspec.updated"]
    (original / ".openspec.yaml").write_text("created: 2026-01-03\n")
    # The public resolver remains a read of the files. It does not mutate board links.
    OpenSpecReader(root).resolve_reference(archive.name, archived=True)
    assert all(not item.reference.archived for item in await store.list_board_artifacts(*SCOPE))
    await observer.observe(session)
    await observer.observe(session)
    assert (await feed_types(store, session))[len(before) :] == [
        "openspec.updated",
        "openspec.updated",
        "board.updated",
    ]
    assert all(item.link.reference.change == archive.name for item in await service.read(project))


async def test_http_card_result_and_reverse_reads(tmp_path):
    root = tmp_path / "fixture"
    active = change(root / "openspec" / "changes" / "test-change", "2026-01-02")
    older = change(active.parent / "archive" / "2026-01-01-test-change", "2026-01-01")
    store = SqliteSessionStore(tmp_path / "sessions.db")
    probe = StubOpenSpecProbe()
    app = _build_app(
        store=store,
        workspace_root=tmp_path,
        openspec_probe=probe,
        settings=_settings(
            auth_enabled=True, token="task-history-test", allowed_hosts=("localhost",)
        ),
        backends={"stub": FakeBackend()},
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=TOKEN
        ) as client:
            workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
            collection = f"/v1/workspaces/{workspace_id}/projects"
            project = checked(
                await client.post(collection, json={"name": "Artifacts", "directory": root.name}),
                201,
                "project",
            )
            project_id = project["id"]
            scope = workspace_id, project_id
            owner = f"{collection}/{project_id}"
            board = f"{owner}/board"
            checked(
                await client.patch(
                    owner, json={"board_enabled": True, "openspec_enabled": True}, headers=MERGE
                ),
                200,
                "project",
            )
            session = checked(
                await client.post(
                    "/v1/sessions", json={"backend_id": "stub", "project_id": project_id}
                ),
                201,
                "session",
            )
            origin = TaskLinkSource(session["id"], "call", "message")
            service = BoardArtifactReader(store, probe)
            inputs = await service.prepare(
                await store.get_project(project_id), (ref("design"), ref("tasks", section="2"))
            )
            card = await store.create_board_card(
                *scope, creation_id="card", title="Card", artifacts=inputs, source=origin
            )
            second = await store.create_board_card(*scope, creation_id="second", title="Card")
            card_path = f"{board}/cards/{card.id}"
            outputs = await service.prepare(
                await store.get_project(project_id), (ref("specs", capability="example"),)
            )
            receipts = []
            for key in ("one", "two"):
                started = await store.start_board_work(*scope, card.id, OWNER, key)
                receipts.append(
                    await store.finish_board_work(
                        *scope,
                        card.id,
                        started.work.worker.id,
                        AGENT,
                        key,
                        key,
                        artifacts=outputs,
                        source=origin,
                    )
                )
            started = await store.start_board_work(*scope, second.id, OWNER, "three")
            await store.finish_board_work(
                *scope, second.id, started.work.worker.id, AGENT, "three", "No artifacts"
            )

            reverse = f"{board}/openspec/tasks"
            params = {"change": "test-change", "archived": "false"}
            links = checked(
                await client.get(reverse, params=params), 200, "project_board_openspec_tasks"
            )
            [linked] = links["items"]
            assert linked["card_id"] == card.id and linked["roles"] == ["input", "result"]
            assert set(linked["result_ids"]) == {receipt.result.id for receipt in receipts}
            assert linked["column_id"] == receipts[-1].card.column_id
            assert (
                await client.get(reverse, params={"change": older.name, "archived": "true"})
            ).json() == {"items": []}
            assert (
                await client.get(reverse, params={"change": "test-change", "archived": "true"})
            ).json()["code"] == "openspec_change_not_found"
            for bad in [
                {"change": "test-change"},
                params | {"section": "2"},
                {"change": ["test-change", "other"], "archived": "false"},
            ]:
                assert (await client.get(reverse, params=bad)).json()["code"] == "validation_error"

            payload = checked(await client.get(card_path), 200, "project_board_card")
            items = {item["reference"]["artifact"]: item for item in payload["input_artifacts"]}
            assert items["tasks"]["section_heading"] == "2. Verify"
            assert items["design"]["origin_session_id"] == session["id"]
            results = checked(
                await client.get(f"{card_path}/results"), 200, "project_board_card_result_page"
            )
            assert all(
                item["output_artifacts"][0]["status"] == "available" for item in results["items"]
            )
            board_payload = checked(await client.get(board), 200, "project_board")
            assert {item["id"]: item["input_artifacts"] for item in board_payload["cards"]}[
                second.id
            ] == []
            foreign = checked(
                await client.post(collection, json={"name": "Foreign", "directory": root.name}),
                201,
                "project",
            )
            foreign_path = f"{collection}/{foreign['id']}"
            checked(
                await client.patch(
                    foreign_path,
                    json={"board_enabled": True, "openspec_enabled": True},
                    headers=MERGE,
                ),
                200,
                "project",
            )
            assert (
                await client.get(f"{foreign_path}/board/openspec/tasks", params=params)
            ).json() == {"items": []}
            await client.patch(
                f"/v1/sessions/{session['id']}", json={"project_id": foreign["id"]}, headers=MERGE
            )
            links = (await client.get(card_path)).json()["input_artifacts"]
            assert all(
                "origin_session_id" not in item and "origin_message_id" not in item
                for item in links
            )
            await client.patch(owner, json={"openspec_enabled": False}, headers=MERGE)
            assert (await client.get(reverse, params=params)).json()[
                "code"
            ] == "openspec_unavailable"
            assert all(
                item["status"] == "unavailable"
                for item in (await client.get(card_path)).json()["input_artifacts"]
            )
            await client.patch(
                owner, json={"board_enabled": False, "openspec_enabled": True}, headers=MERGE
            )
            assert (await client.get(reverse, params=params)).json()[
                "code"
            ] == "project_board_unavailable"
            assert (await client.get(f"{owner}/openspec/resolve", params=params)).status_code == 200
