"""HTTP-only checks for bounded result and output collection previews."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from test_board_edit_approvals import create_card
from test_projects import (
    _project_api,
    assert_json,
    assert_problem,
    create_project,
    set_board,
)
from test_task_artifact_references import artifact, call, project_session
from test_task_result_history import finish, finish_input, read_card, results, start
from test_task_session_links import card


@pytest.fixture
def preview_api(base_url: str) -> Iterator[tuple[httpx.Client, str]]:
    for client, _, collection in _project_api(base_url, "task-result-history"):
        project = create_project(client, collection, name=f"Previews {uuid4().hex}")
        owner = f"{collection}/{project['id']}"
        try:
            set_board(client, owner, True)
            yield client, owner
        finally:
            client.delete(owner)


@pytest.fixture
def output_api(base_url: str) -> Iterator[tuple]:
    """A project and chat that can publish OpenSpec outputs."""
    for client, _, collection in _project_api(base_url, "task-artifact-references"):
        caps = set(client.get("/info").raise_for_status().json()["capabilities"])
        assert {
            "project-kanban-board",
            "project-board-edit-approval",
            "task-result-history",
            "openspec-artifact-references",
        } <= caps
        backends = client.get("/backends").raise_for_status().json()["backends"]
        if not any(backend["id"] == "conformance" for backend in backends):
            pytest.skip("requires the deterministic board turn fixture")
        with ExitStack() as cleanup:
            yield client, collection, cleanup


def history(client: httpx.Client, path: str) -> list[dict]:
    """Read the complete result history in small pages."""
    entries: list[dict] = []
    cursor = None
    while True:
        params: dict[str, int | str] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        page = results(client, path, **params)
        entries.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return entries


def previews(client: httpx.Client, owner: str, path: str) -> dict:
    """Read one card through both GETs and require collection preview support."""
    card_id = path.rsplit("/", 1)[-1]
    snapshot = assert_json(client.get(f"{owner}/board"), 200, "project_board")
    detail = read_card(client, path)
    assert detail == next(item for item in snapshot["cards"] if item["id"] == card_id)
    if "recent_results" not in detail:
        pytest.skip("implementation omits result collection previews")
    return detail


def finish_result(client: httpx.Client, path: str, summary: str | None = None) -> dict:
    body = finish_input(start(client, path)["worker"]["id"])
    if summary is not None:
        body["summary"] = summary
    return finish(client, path, body)


# operationId: getProjectBoard
# operationId: getProjectBoardCard
def test_result_previews_match_paged_history(preview_api: tuple[httpx.Client, str]) -> None:
    client, owner = preview_api
    path = card(client, owner, "Bounded results")
    empty = previews(client, owner, path)
    assert empty["result_count"] == 0 and empty["recent_results"] == []
    assert history(client, path) == []

    long = "Grüße " + "🙂" * 130
    for index in range(3):
        finish_result(client, path, long if index == 2 else f"Result {index}")
    entries = history(client, path)
    current = previews(client, owner, path)
    assert current["result_count"] == len(entries) == 3
    assert [item["id"] for item in current["recent_results"]] == [item["id"] for item in entries]
    for preview, entry in zip(current["recent_results"], entries, strict=True):
        assert (preview["created_at"], preview["outcome"]) == (
            entry["created_at"],
            entry["outcome"],
        )
        if "summary" in entry:
            assert preview["summary_excerpt"] == entry["summary"][:120]
        else:
            assert "summary_excerpt" not in preview
        if "author" in entry:
            assert preview["author"] == entry["author"]
        if "worker" in entry:
            assert preview["worker"]["id"] == entry["worker"]["id"]
    newest = current["recent_results"][0]
    assert len(newest["summary_excerpt"]) == 120 and newest["summary_excerpt"] == long[:120]

    finish_result(client, path, "Overflow")
    overflow = previews(client, owner, path)
    entries = history(client, path)
    assert overflow["result_count"] == 4
    assert len(overflow["recent_results"]) == 3
    assert [item["id"] for item in overflow["recent_results"]] == [
        item["id"] for item in entries[:3]
    ]


# operationId: getProjectBoard
# operationId: getProjectBoardCard
def test_output_previews_span_history_and_exclude_inputs(output_api: tuple) -> None:
    client, _, _ = output_api
    owner, session = project_session(output_api)
    board = f"{owner}/board"
    source = artifact(artifact="tasks", section="1")
    created = create_card(
        client,
        session,
        board,
        creation_id=uuid4().hex,
        title="Output previews",
        artifacts=[source],
    )
    path = f"{board}/cards/{created['id']}"
    targets = [
        artifact(artifact="proposal"),
        artifact(artifact="design"),
        artifact(artifact="tasks", section="1"),
        artifact(artifact="specs", capability="greeting"),
    ]
    worker = call(client, session, "take", card_id=created["id"])["worker_id"]
    older = call(
        client,
        session,
        "finish",
        card_id=created["id"],
        worker_id=worker,
        summary="Older outputs.",
        artifacts=targets,
    )["result"]["id"]
    for index in range(3):
        finish_result(client, path, f"Newer {index}")
    current = previews(client, owner, path)
    assert current["result_count"] == 4
    if "output_artifact_count" not in current:
        pytest.skip("implementation omits output collection previews")
    published = [
        (entry["id"], item)
        for entry in history(client, path)
        for item in entry.get("output_artifacts", [])
    ]
    assert current["output_artifact_count"] == len(published) == len(targets)
    assert [
        (item["result_id"], item["artifact"]["id"]) for item in current["recent_output_artifacts"]
    ] == [(result_id, item["id"]) for result_id, item in published[:3]]
    assert {item["result_id"] for item in current["recent_output_artifacts"]} == {older}
    assert created["input_artifacts"][0]["id"] not in {
        item["artifact"]["id"] for item in current["recent_output_artifacts"]
    }

    worker = call(client, session, "take", card_id=created["id"])["worker_id"]
    repeated = call(
        client,
        session,
        "finish",
        card_id=created["id"],
        worker_id=worker,
        summary="Repeat the proposal.",
        artifacts=[targets[0]],
    )["result"]["id"]
    updated = previews(client, owner, path)
    proposal = [
        (entry["id"], item)
        for entry in history(client, path)
        for item in entry.get("output_artifacts", [])
        if item["reference"] == targets[0]["reference"]
    ]
    assert len(proposal) == 2
    assert {result_id for result_id, _ in proposal} == {older, repeated}
    assert len({item["id"] for _, item in proposal}) == 2
    assert updated["output_artifact_count"] == len(targets) + 1
    assert updated["recent_output_artifacts"][0]["result_id"] == repeated

    foreign_owner, _ = project_session(output_api)
    foreign_path = card(client, foreign_owner, "Foreign results")
    foreign = previews(client, foreign_owner, foreign_path)
    assert foreign.get("recent_results") == []
    assert foreign.get("output_artifact_count", 0) == 0
    assert foreign.get("recent_output_artifacts", []) == []
    assert_problem(
        client.get(path.replace(owner, foreign_owner, 1)),
        404,
        "project_board_card_not_found",
    )
    set_board(client, owner, False)
    assert_problem(client.get(path), 404, "project_board_unavailable")
