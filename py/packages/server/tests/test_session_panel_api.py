"""HTTP coverage for session panel state and board change events."""

from __future__ import annotations

import httpx
from aodev_core.session_panel import BoardSessionEvent
from aodev_store import SqliteSessionStore
from starlette.testclient import TestClient
from test_api import _build_app, _settings
from test_change_plan_http import open_sse, read_sse_event

MERGE = "application/merge-patch+json"


def test_panel_capability_defaults_patch_and_validation(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    with TestClient(_build_app(store=store)) as client:
        assert "session-panel" in client.get("/v1/info").json()["capabilities"]
        created = client.post("/v1/sessions", json={"backend_id": "stub", "title": "Panel"}).json()
        assert created["panel"] == {"open": False, "tab": None}

        patched = client.patch(
            f"/v1/sessions/{created['id']}",
            json={"panel": {"open": True, "tab": "board"}},
            headers={"Content-Type": MERGE},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["panel"] == {"open": True, "tab": "board"}
        titled = client.patch(
            f"/v1/sessions/{created['id']}",
            json={"title": "Renamed"},
            headers={"Content-Type": MERGE},
        ).json()
        assert (titled["title"], titled["panel"]) == ("Renamed", {"open": True, "tab": "board"})

        for body in (
            {"panel": {"open": True, "tab": "board", "extra": True}},
            {"panel": {"open": "yes", "tab": "board"}},
            {"panel": {"open": True}},
            {"panel": None},
            {"unknown": True},
        ):
            response = client.patch(
                f"/v1/sessions/{created['id']}", json=body, headers={"Content-Type": MERGE}
            )
            assert response.status_code == 400, response.text
            assert response.json()["code"] == "validation_error"

    authenticated = _build_app(
        store=store, settings=_settings(auth_enabled=True, token="test-token")
    )
    with TestClient(authenticated) as client:
        assert client.get(f"/v1/sessions/{created['id']}").status_code == 401
        assert (
            client.patch(
                f"/v1/sessions/{created['id']}",
                json={"panel": {"open": False, "tab": "board"}},
                headers={"Content-Type": MERGE},
            ).status_code
            == 401
        )


async def test_board_events_are_framed_replayed_and_scoped(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    settings = _settings()
    app = _build_app(store=store, workspace_root=workspace, settings=settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client:
            info = (await client.get("/v1/info")).json()
            assert "session-panel" in info["capabilities"]
            workspace_id = info["active_workspace_id"]
            collection = f"/v1/workspaces/{workspace_id}/projects"
            first = (await client.post(collection, json={"name": "First"})).json()
            second = (await client.post(collection, json={"name": "Second"})).json()
            for project in (first, second):
                response = await client.patch(
                    f"{collection}/{project['id']}",
                    json={"board_enabled": True},
                    headers={"Content-Type": MERGE},
                )
                assert response.status_code == 200, response.text
            session = (
                await client.post(
                    "/v1/sessions",
                    json={"backend_id": "stub", "project_id": first["id"]},
                )
            ).json()
            sibling = (
                await client.post(
                    "/v1/sessions",
                    json={"backend_id": "stub", "project_id": first["id"]},
                )
            ).json()
            other = (
                await client.post(
                    "/v1/sessions",
                    json={"backend_id": "stub", "project_id": second["id"]},
                )
            ).json()
            projectless = (await client.post("/v1/sessions", json={"backend_id": "stub"})).json()
            anchor = await store.latest_session_feed_event(session["id"], "local-human")

            board = f"{collection}/{first['id']}/board"
            path = f"/v1/sessions/{session['id']}/events"
            async with open_sse(app, path, token="") as live:
                card = (
                    await client.post(
                        f"{board}/cards",
                        json={"creation_id": "first", "title": "Card"},
                    )
                ).json()
                first_id, event = await read_sse_event(live)
                assert event == {
                    "type": "board.updated",
                    "session_id": session["id"],
                    "project_id": first["id"],
                }

            sibling_events = await store.list_session_feed_events(
                sibling["id"], "local-human", after=anchor
            )
            assert sibling_events is not None and sibling_events
            assert all(isinstance(item, BoardSessionEvent) for item in sibling_events)
            assert [item.session_id for item in sibling_events] == [sibling["id"]]
            other_anchor = await store.latest_session_feed_event(other["id"], "local-human")
            await client.post(f"{board}/cards/{card['id']}/take")
            assert (
                await store.list_session_feed_events(other["id"], "local-human", after=other_anchor)
            ) == ()
            assert (
                await store.list_session_feed_events(projectless["id"], "local-human", after=0)
            ) == ()

            async with open_sse(app, path, token="", last_event_id=first_id) as replay:
                await client.post(f"{board}/cards/{card['id']}/finish")
                _, replayed = await read_sse_event(replay)
                assert replayed["type"] == "board.updated"
                assert replayed["project_id"] == first["id"]
