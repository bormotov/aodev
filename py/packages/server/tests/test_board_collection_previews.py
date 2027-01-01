"""HTTP collection previews resolved through the artifact reader."""

import httpx
from aodev_core.domain import Author
from aodev_core.task_session_links import TaskLinkSource
from aodev_server.board_artifacts import BoardArtifactReader
from aodev_server.openspec import StubOpenSpecProbe
from aodev_store import SqliteSessionStore
from test_api import FakeBackend, _build_app, _settings
from test_board_artifact_reads import MERGE, change, ref
from test_http_board_work import TOKEN
from test_http_skills import checked

OWNER = Author("user", "local-human")
AGENT = Author("agent", "agent")
PREVIEW_FIELDS = ("recent_results", "output_artifact_count", "recent_output_artifacts")


def preview_fields(card: dict) -> dict:
    return {key: card[key] for key in PREVIEW_FIELDS if key in card}


async def setup(tmp_path):
    root = tmp_path / "fixture"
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
    return root, store, probe, app


async def project(client, root) -> tuple[str, str, tuple[str, str]]:
    workspace_id = (await client.get("/v1/info")).json()["active_workspace_id"]
    collection = f"/v1/workspaces/{workspace_id}/projects"
    created = checked(
        await client.post(collection, json={"name": "Previews", "directory": root.name}),
        201,
        "project",
    )
    owner = f"{collection}/{created['id']}"
    checked(
        await client.patch(
            owner, json={"board_enabled": True, "openspec_enabled": True}, headers=MERGE
        ),
        200,
        "project",
    )
    return owner, f"{owner}/board", (workspace_id, created["id"])


async def finish(store, scope, card_id: str, key: str, artifacts, source=None) -> dict:
    work = await store.start_board_work(*scope, card_id, OWNER, key)
    return await store.finish_board_work(
        *scope,
        card_id,
        work.work.worker.id,
        AGENT,
        key,
        f"Result {key} " + "é" * 130,
        artifacts=artifacts,
        source=source,
    )


async def test_board_and_card_previews_resolve_with_history(tmp_path) -> None:
    root, store, probe, app = await setup(tmp_path)
    active = change(root / "openspec" / "changes" / "test-change", "2026-01-02")
    older = change(active.parent / "archive" / "2026-01-01-test-change", "2026-01-01")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=TOKEN
        ) as client:
            owner, board, scope = await project(client, root)
            session = checked(
                await client.post(
                    "/v1/sessions", json={"backend_id": "stub", "project_id": scope[1]}
                ),
                201,
                "session",
            )
            origin = TaskLinkSource(session["id"], "call", "message")
            service = BoardArtifactReader(store, probe)
            project_record = await store.get_project(scope[1])
            inputs = await service.prepare(project_record, (ref("design"),))
            outputs = await service.prepare(
                project_record, (ref("tasks", section="2"), ref("specs", capability="example"))
            )
            archived = await service.prepare(
                project_record, (ref("design", name=older.name, archived=True),)
            )
            card = await store.create_board_card(
                *scope, creation_id="card", title="Card", artifacts=inputs, source=origin
            )
            path = f"{board}/cards/{card.id}"
            await finish(store, scope, card.id, "one", outputs, origin)
            await finish(store, scope, card.id, "two", archived, origin)

            history = checked(
                await client.get(f"{path}/results"), 200, "project_board_card_result_page"
            )["items"]
            current = checked(await client.get(path), 200, "project_board_card")
            snapshot = checked(await client.get(board), 200, "project_board")
            [listed] = snapshot["cards"]
            assert preview_fields(current) == preview_fields(listed)
            assert [item["id"] for item in current["recent_results"]] == [
                item["id"] for item in history[:3]
            ]
            newest = current["recent_results"][0]
            assert newest["summary_excerpt"] == history[0]["summary"][:120]
            assert len(newest["summary_excerpt"]) == 120
            assert newest["author"] == history[0]["author"]
            assert newest["worker"]["id"] == history[0]["worker"]["id"]
            assert current["output_artifact_count"] == 3
            expected = [
                (entry["id"], item["id"])
                for entry in history
                for item in entry.get("output_artifacts", [])
            ][:3]
            assert [
                (item["result_id"], item["artifact"]["id"])
                for item in current["recent_output_artifacts"]
            ] == expected
            assert all(
                item["artifact"]["status"] == "available"
                for item in current["recent_output_artifacts"]
            )
            archived_flags = {
                item["artifact"]["reference"]["archived"]
                for item in current["recent_output_artifacts"]
            }
            assert archived_flags == {False, True}

            v2_path = path.replace("/v1/", "/v2/", 1)
            receipt = checked(
                await client.post(f"{v2_path}/take", json={"request_id": "after"}),
                200,
                "project_board_take_receipt",
            )
            assert not preview_fields(receipt["card"])
            finished = checked(
                await client.post(
                    f"{v2_path}/finish",
                    json={
                        "request_id": "finish",
                        "worker_id": receipt["worker"]["id"],
                        "summary": "Done.",
                    },
                ),
                200,
                "project_board_finish_receipt",
            )
            assert not preview_fields(finished["card"])
            created = checked(
                await client.post(
                    f"{board}/cards", json={"creation_id": "fresh", "title": "Fresh"}
                ),
                201,
                "project_board_card",
            )
            assert not preview_fields(created)

            checked(
                await client.patch(owner, json={"openspec_enabled": False}, headers=MERGE),
                200,
                "project",
            )
            disabled = checked(await client.get(path), 200, "project_board_card")
            assert disabled["output_artifact_count"] == 3
            assert all(
                item["artifact"]["status"] == "unavailable"
                for item in disabled["recent_output_artifacts"]
            )
            history = checked(
                await client.get(f"{path}/results"), 200, "project_board_card_result_page"
            )["items"]
            assert [item["id"] for item in disabled["recent_results"]] == [
                item["id"] for item in history[:3]
            ]

            checked(
                await client.patch(owner, json={"openspec_enabled": True}, headers=MERGE),
                200,
                "project",
            )
            foreign = checked(
                await client.post(f"/v1/workspaces/{scope[0]}/projects", json={"name": "Foreign"}),
                201,
                "project",
            )
            checked(
                await client.patch(
                    f"/v1/sessions/{session['id']}",
                    json={"project_id": foreign["id"]},
                    headers=MERGE,
                ),
                200,
                "session",
            )
            moved = checked(await client.get(path), 200, "project_board_card")
            assert moved["output_artifact_count"] == 3
            assert all(
                "origin_session_id" not in item["artifact"]
                for item in moved["recent_output_artifacts"]
            )

            checked(
                await client.patch(owner, json={"board_enabled": False}, headers=MERGE),
                200,
                "project",
            )
            assert (await client.get(path)).status_code == 404


async def test_ambiguous_and_exact_archived_previews_keep_their_status(tmp_path) -> None:
    root, store, probe, app = await setup(tmp_path)
    active = change(root / "openspec" / "changes" / "test-change", "2026-01-02")
    archived_change = change(active.parent / "archive" / "2026-01-01-test-change", "2026-01-01")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=TOKEN
        ) as client:
            _, board, scope = await project(client, root)
            service = BoardArtifactReader(store, probe)
            project_record = await store.get_project(scope[1])
            exact = await service.prepare(
                project_record, (ref("design", name=archived_change.name, archived=True),)
            )
            card = await store.create_board_card(*scope, creation_id="card", title="Card")
            path = f"{board}/cards/{card.id}"
            await finish(store, scope, card.id, "archived", exact)
            awaiting = await service.prepare(project_record, (ref("tasks", section="2"),))
            await finish(store, scope, card.id, "active", awaiting)

            for day in ("2027-06-01", "2027-07-01"):
                (active.parent / "archive" / f"{day}-test-change").mkdir(parents=True)

            current = checked(await client.get(path), 200, "project_board_card")
            by_change = {
                item["artifact"]["reference"]["change"]: item["artifact"]
                for item in current["recent_output_artifacts"]
            }
            assert current["output_artifact_count"] == 2
            assert by_change["test-change"]["status"] == "ambiguous"
            ambiguous = by_change["test-change"]["reference"]
            assert (ambiguous["change"], ambiguous["archived"]) == ("test-change", False)
            assert by_change[archived_change.name]["status"] == "available"
            assert by_change[archived_change.name]["reference"]["archived"] is True
            snapshot = checked(await client.get(board), 200, "project_board")
            assert preview_fields(snapshot["cards"][0]) == preview_fields(current)
