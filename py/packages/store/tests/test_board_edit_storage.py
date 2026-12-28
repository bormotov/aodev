import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.authors import local_human_author
from aodev_core.board_edits import BoardCardEdit, BoardEditOutcome, BoardEditPreview, StaleBoardEdit
from aodev_core.domain import AgentConfig, Project, Turn
from aodev_core.errors import SessionNotFound, ToolApprovalDecisionConflict
from aodev_core.kanban import BoardCard, BoardCreationConflict, BoardTaskType
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_store import InMemorySessionStore, SqliteSessionStore

WORKSPACE = "workspace"
PROJECT = "project"
NOW = "2026-12-28T12:00:00Z"
USER = local_human_author()
TYPES = frozenset(BoardTaskType)


@pytest.fixture(params=["memory", "sqlite"])
async def edit_store(request, tmp_path: Path):
    store = (
        SqliteSessionStore(tmp_path / "sessions.db")
        if request.param == "sqlite"
        else InMemorySessionStore()
    )
    await store.create_project(Project(PROJECT, WORKSPACE, "Project"))
    await store.set_board_enabled(WORKSPACE, PROJECT, True)
    yield store
    await store.aclose()


async def card_for(store, creation_id: str = "creation") -> BoardCard:
    return await store.create_board_card(WORKSPACE, PROJECT, creation_id=creation_id, title="Old")


async def proposal(store, card, request_id, **changes):
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id=WORKSPACE, project_id=PROJECT
    )
    turn = Turn(f"turn-{request_id}", session.id, "running", datetime.now(UTC))
    await store.create_turn(turn)
    request = ToolApprovalRequest(
        request_id,
        session.id,
        turn.id,
        session.agent_participants[0].id,
        f"call-{request_id}",
        "project_board_update",
        "project_board_update",
        False,
        created_at=NOW,
        updated_at=NOW,
    )
    current, revision = await store.get_board_card_revision(WORKSPACE, PROJECT, card.id)
    preview = BoardEditPreview.prepare(
        BoardCardEdit.from_arguments(
            {"card_id": card.id, "reason": "Confirmed requirements", **changes}, TYPES
        ),
        current,
        revision,
        preview_id=f"preview-{request_id}",
        project_id=PROJECT,
        project_name="Project",
    )
    return request, preview


async def admit(store, card, request_id, **changes):
    request, preview = await proposal(store, card, request_id, **changes)
    await store.create_board_edit_request(request, WORKSPACE, USER, preview)
    return request, preview


async def approve(store, proposal):
    request, preview = proposal
    return await store.resolve_board_edit_request(
        request.session_id, request.id, USER, "allow_once", preview.preview_id, NOW, TYPES
    )


async def test_one_of_two_disjoint_proposals_applies_and_replays(edit_store) -> None:
    card = await card_for(edit_store)
    first = await admit(edit_store, card, "first", title="New")
    second = await admit(edit_store, card, "second", description="Details")
    other = (
        SqliteSessionStore(edit_store.db_path)
        if isinstance(edit_store, SqliteSessionStore)
        else edit_store
    )
    try:
        results = await asyncio.gather(
            approve(edit_store, first), approve(other, second), return_exceptions=True
        )
    finally:
        if other is not edit_store:
            await other.aclose()
    resolution = next(result for result in results if not isinstance(result, BaseException))
    loser = next(result for result in results if isinstance(result, BaseException))
    assert isinstance(loser, ToolApprovalDecisionConflict)
    assert resolution.receipt is not None
    assert resolution.outcome is BoardEditOutcome.applied
    assert len(resolution.invalidated) == 1
    stale = resolution.invalidated[0]
    assert stale.edit_outcome is BoardEditOutcome.stale
    assert (await edit_store.list_board_edit_reviews(stale.session_id, 1, None)).items[
        0
    ].outcome is (BoardEditOutcome.stale)
    current, revision = await edit_store.get_board_card_revision(WORKSPACE, PROJECT, card.id)
    assert revision == 2
    assert current == resolution.receipt.card
    assert await card_for(edit_store) == current
    with pytest.raises(BoardCreationConflict):
        await edit_store.create_board_card(
            WORKSPACE, PROJECT, creation_id="creation", title="Changed creation metadata"
        )
    winner = first if resolution.request.id == first[0].id else second
    replay = await approve(edit_store, winner)
    assert replay.receipt == resolution.receipt
    assert not replay.changed
    feed = await edit_store.list_session_feed_events(
        resolution.request.session_id, USER.id, after=0
    )
    assert [event.type for event in feed] == ["board.updated"] * 3  # enable, create, edit
    await edit_store.delete(resolution.request.session_id)
    with pytest.raises(SessionNotFound):
        await edit_store.get_tool_approval_request(
            resolution.request.session_id, resolution.request.id
        )
    if isinstance(edit_store, SqliteSessionStore):
        async with edit_store._connect() as conn:
            async with conn.execute("SELECT request_id FROM project_board_edit_requests") as rows:
                assert [row["request_id"] for row in await rows.fetchall()] == [stale.id]


async def test_revert_does_not_revive_review_and_other_cards_are_independent(edit_store) -> None:
    card = await card_for(edit_store)
    other = await card_for(edit_store, "other")
    old = await admit(edit_store, card, "old", title="Would change")
    draft = await proposal(edit_store, card, "unpublished", title="Prebuilt")
    independent = await admit(edit_store, other, "independent", title="New")
    await edit_store.update_board_card_task_type(WORKSPACE, PROJECT, card.id, BoardTaskType.BUG)
    await edit_store.update_board_card_task_type(WORKSPACE, PROJECT, card.id, BoardTaskType.TASK)
    assert await edit_store.get_board_card_revision(WORKSPACE, PROJECT, card.id) == (card, 3)
    with pytest.raises(ToolApprovalDecisionConflict):
        await approve(edit_store, old)
    with pytest.raises(StaleBoardEdit):
        await edit_store.create_board_edit_request(draft[0], WORKSPACE, USER, draft[1])
    assert (await approve(edit_store, independent)).outcome is BoardEditOutcome.applied


async def test_sqlite_rolls_back_writes_when_approval_cannot_record_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    try:
        await store.create_project(Project(PROJECT, WORKSPACE, "Project"))
        await store.set_board_enabled(WORKSPACE, PROJECT, True)
        card = await card_for(store)
        pending = await admit(store, card, "first", title="New")
        other = await admit(store, card, "second", description="Details")
        request = pending[0]
        before = await store.latest_session_feed_event(request.session_id, USER.id)

        async def broken_event(_conn, _project_id):
            raise RuntimeError("synthetic event write failure")

        with monkeypatch.context() as failing:
            failing.setattr(store, "_record_board_event", broken_event)
            with pytest.raises(RuntimeError, match="synthetic event write failure"):
                await approve(store, pending)
        assert await store.get_board_card_revision(WORKSPACE, PROJECT, card.id) == (card, 1)
        for saved in (pending[0], other[0]):
            [still_pending] = await store.list_pending_tool_approval_requests(saved.session_id)
            assert still_pending.id == saved.id
        assert await store.latest_session_feed_event(request.session_id, USER.id) == before
        assert (await approve(store, pending)).outcome is BoardEditOutcome.applied
    finally:
        await store.aclose()
