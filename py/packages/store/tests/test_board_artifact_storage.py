import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from aodev_core.board_artifacts import (
    ArtifactInput,
    ArtifactMove,
    ArtifactPreparationRequired,
    OpenSpecReference,
    PreparedArtifact,
)
from aodev_core.board_relations import RelationInput, RelationKind
from aodev_core.board_results import BoardCollectionPreview
from aodev_core.domain import AgentConfig, Author, Project, Turn
from aodev_core.errors import StorageError
from aodev_core.kanban import BoardCreationConflict, BoardWorkerConflict, BoardWorkRequestConflict
from aodev_core.task_session_links import TaskLinkSource
from aodev_core.tool_approvals import ToolApprovalRequest
from aodev_store import InMemorySessionStore, SqliteSessionStore
from aodev_store import sqlite as storage
from test_board_relation_storage import count_board_events

SCOPE = "workspace", "project"
USER = Author("user", "local-human")
AGENT = Author("agent", "agent")
DIRECTORY = "/test-project"


def target(artifact="tasks", *, reason="Use the plan", project="project"):
    reference = OpenSpecReference(
        "example", False, artifact, section="2" if artifact == "tasks" else None
    )
    return PreparedArtifact(project, ArtifactInput(reference, reason), date(2026, 12, 1))


async def seed(store):
    await store.create_project(Project("project", "workspace", "Project", DIRECTORY))
    await store.set_board_enabled(*SCOPE, True)
    await store.set_openspec_enabled(*SCOPE, True)
    session = await store.create(
        AgentConfig("agent", "Agent"), workspace_id="workspace", project_id="project"
    )
    return TaskLinkSource(session.id, "first", "origin-message")


@pytest.fixture(params=["memory", "sqlite"])
async def stores(request, tmp_path):
    if request.param == "sqlite":
        owner = SqliteSessionStore(tmp_path / "sessions.db")
        peer = SqliteSessionStore(owner.db_path)
    else:
        owner = peer = InMemorySessionStore()
    source = await seed(owner)
    try:
        yield owner, peer, source
    finally:
        await owner.aclose()
        if peer is not owner:
            await peer.aclose()


async def test_combined_creation_and_owner_scoped_output_membership(stores):
    store, peer, source = stores
    first = await store.create_board_card(*SCOPE, creation_id="first", title="First")
    relation = RelationInput(RelationKind.RELATED_TO, first.id, "Compare")
    baseline = await count_board_events(store, source)
    arguments = {
        "title": "Second",
        "creation_id": "second",
        "relations": (relation,),
        "source": source,
    }
    tasks = target()
    with pytest.raises(ValueError, match="owner's project"):
        await store.create_board_card(
            *SCOPE, **arguments, artifacts=(tasks, target(project="foreign"))
        )
    assert (await store.get_board(*SCOPE)).cards == (first,)
    assert not (await store.get_board_relation_graph(*SCOPE)).relations
    assert await count_board_events(store, source) == baseline
    card, replay = await asyncio.gather(
        store.create_board_card(*SCOPE, **arguments, artifacts=(tasks, tasks)),
        peer.create_board_card(*SCOPE, **arguments, artifacts=(tasks, tasks)),
    )
    assert card == replay
    assert await count_board_events(store, source) == baseline + 1
    assert len((await store.get_board_relation_graph(*SCOPE)).relations) == 1
    [card_input] = await store.list_board_artifacts(*SCOPE)
    assert card_input.result_id is None and card_input.origin == source

    work1 = await store.start_board_work(*SCOPE, card.id, USER, "one")
    work2 = await store.start_board_work(*SCOPE, card.id, USER, "two")
    with pytest.raises(BoardWorkerConflict):
        await store.finish_board_work(
            *SCOPE, first.id, work1.work.worker.id, AGENT, "wrong", "Wrong", artifacts=(tasks,)
        )
    with pytest.raises(ArtifactPreparationRequired):
        await store.finish_board_work(
            *SCOPE,
            card.id,
            work1.work.worker.id,
            AGENT,
            "one",
            "Done",
            artifacts=(tasks.requested,),
        )
    assert (await store.list_card_results(*SCOPE, card.id)).items == ()
    assert (await store.get_board_card(*SCOPE, card.id)).active_workers == (
        work1.work.worker,
        work2.work.worker,
    )

    baseline = await count_board_events(store, source)
    second_saved = asyncio.Event()

    async def finish_later():
        await second_saved.wait()
        return await peer.finish_board_work(
            *SCOPE,
            card.id,
            work1.work.worker.id,
            AGENT,
            "one",
            "First finished",
            artifacts=(tasks, target("design")),
            source=source,
        )

    async def finish_earlier():
        receipt = await store.finish_board_work(
            *SCOPE,
            card.id,
            work2.work.worker.id,
            AGENT,
            "two",
            "Second finished",
            artifacts=(tasks,),
        )
        second_saved.set()
        return receipt

    one, two = await asyncio.gather(finish_later(), finish_earlier())
    links = await store.list_board_artifacts(*SCOPE)
    assert len(links) == len({link.id for link in links}) == 4
    assert {link.reference.artifact for link in links if link.result_id == one.result.id} == {
        "tasks",
        "design",
    }
    assert {link.reference.artifact for link in links if link.result_id == two.result.id} == {
        "tasks"
    }
    assert (await store.list_card_results(*SCOPE, card.id)).items == (one.result, two.result)
    assert await count_board_events(store, source) == baseline + 2
    with pytest.raises(ValueError, match="immutable"):
        await store.remove_board_input_artifact(
            "workspace", next(link for link in links if link.result_id), card_revision=1
        )


async def test_replays_precede_fresh_resolution_and_never_restore_removed_links(stores):
    store, peer, source = stores
    plan = target()
    arguments = {"creation_id": "card", "title": "Task", "source": source}
    with pytest.raises(ArtifactPreparationRequired):
        await store.create_board_card(*SCOPE, **arguments, artifacts=(plan.requested,))
    card = await store.create_board_card(*SCOPE, **arguments, artifacts=(plan,))
    [attached] = await store.list_board_artifacts(*SCOPE)
    attach_origin = replace(source, operation_id="attach")
    two = await asyncio.gather(
        store.attach_board_artifact(*SCOPE, card.id, plan, attach_origin),
        peer.attach_board_artifact(*SCOPE, card.id, plan, attach_origin),
    )
    assert two == [attached, attached]
    start = await store.start_board_work(*SCOPE, card.id, USER, "take")
    finish = (*SCOPE, card.id, start.work.worker.id, AGENT, "finish", "Summary")
    before = await count_board_events(store, source)
    receipt, replay = await asyncio.gather(
        store.finish_board_work(*finish, artifacts=(plan,)),
        peer.finish_board_work(*finish, artifacts=(plan,)),
    )
    assert receipt == replay
    assert await count_board_events(store, source) == before + 1
    [output] = [link for link in await store.list_board_artifacts(*SCOPE) if link.result_id]
    _, revision = await store.get_board_card_revision(*SCOPE, card.id)
    assert await store.remove_board_input_artifact("workspace", attached, card_revision=revision)
    assert await store.reconcile_board_artifacts(
        *SCOPE,
        (ArtifactMove(attached, "archive-copy"), ArtifactMove(output, "archive-copy")),
        directory=DIRECTORY,
    )
    [archived] = await store.list_board_artifacts(*SCOPE)
    assert archived == output.archive("archive-copy")
    before = await count_board_events(store, source)
    assert (
        await store.create_board_card(*SCOPE, **arguments, artifacts=(plan.requested,))
    ).id == card.id
    assert await store.finish_board_work(*finish, artifacts=(plan.requested,)) == receipt
    assert (
        await store.attach_board_artifact(*SCOPE, card.id, plan.requested, attach_origin)
        == attached
    )
    assert await count_board_events(store, source) == before
    assert await store.list_board_artifacts(*SCOPE) == (archived,)
    changed = ArtifactInput(plan.requested.reference, "Different reason")
    with pytest.raises(BoardCreationConflict):
        await store.create_board_card(*SCOPE, **arguments, artifacts=(changed,))
    with pytest.raises(BoardWorkRequestConflict):
        await store.finish_board_work(*finish, artifacts=(changed,))
    with pytest.raises(ValueError, match="different input"):
        await store.attach_board_artifact(*SCOPE, card.id, changed, attach_origin)
    legacy = await store.create_board_card(*SCOPE, creation_id="legacy", title="Legacy")
    assert (
        await store.create_board_card(*SCOPE, creation_id="legacy", title="Legacy", artifacts=())
        == legacy
    )


async def test_reconciliation_skips_stale_replacement_and_emits_one_batch(stores):
    store, peer, source = stores
    plan = target()
    a = await store.create_board_card(*SCOPE, creation_id="a", title="A", artifacts=(plan,))
    await store.create_board_card(*SCOPE, creation_id="b", title="B", artifacts=(plan,))
    await store.create_board_card(*SCOPE, creation_id="c", title="C", artifacts=(plan,))
    snapshot = await store.list_board_artifacts(*SCOPE)
    replace_link = next(link for link in snapshot if link.card_id == a.id)
    _, revision = await store.get_board_card_revision(*SCOPE, a.id)
    assert await peer.remove_board_input_artifact("workspace", replace_link, card_revision=revision)
    new = await peer.attach_board_artifact(*SCOPE, a.id, plan, source)
    moves = tuple(ArtifactMove(link, "archive-copy") for link in snapshot)
    before = await count_board_events(store, source)
    assert await store.reconcile_board_artifacts(*SCOPE, moves, directory=DIRECTORY)
    assert not await peer.reconcile_board_artifacts(*SCOPE, moves, directory=DIRECTORY)
    assert await count_board_events(store, source) == before + 1
    current = await store.list_board_artifacts(*SCOPE)
    assert new in current and replace_link not in current
    assert sum(link.reference.archived for link in current) == 2
    assert not await store.remove_board_input_artifact(
        "workspace", replace_link, card_revision=revision
    )


@pytest.mark.parametrize("version", [54, storage.BOARD_ARTIFACT_SCHEMA_VERSION])
async def test_artifact_upgrade_preserves_pending_approval_and_work_snapshot(
    tmp_path, monkeypatch, version
):
    path = tmp_path / "sessions.db"
    all_migrations = storage.MIGRATIONS
    with monkeypatch.context() as old:
        old.setattr(storage, "SCHEMA_VERSION", version)
        old.setattr(
            storage, "MIGRATIONS", tuple(item for item in all_migrations if item[0] <= version)
        )
        legacy = SqliteSessionStore(path)
        source = await seed(legacy)
        card = await legacy.create_board_card(*SCOPE, creation_id="prior", title="Prior")
        admission = await legacy.start_board_work(*SCOPE, card.id, USER, "take")
        finished = await legacy.finish_board_work(
            *SCOPE, card.id, admission.work.worker.id, AGENT, "finish", "Legacy summary"
        )
        started = await legacy.start_board_work(*SCOPE, card.id, USER, "start")
        session = await legacy.get(source.session_id)
        now = datetime.now(UTC)
        await legacy.create_turn(Turn("turn", session.id, "running", now))
        request = ToolApprovalRequest(
            "approval",
            session.id,
            "turn",
            session.agent_participants[0].id,
            "call",
            "echo",
            "echo",
            True,
            created_at=now.isoformat(),
            updated_at=now.isoformat(),
        )
        await legacy.create_tool_approval_request(request)
        await legacy.aclose()

    with monkeypatch.context() as failure:
        failure.setattr(
            storage,
            "MIGRATIONS",
            tuple(
                (v, "CREATE TABLE temp_artifacts (id); INVALID;" if v == version + 1 else sql)
                for v, sql in all_migrations
            ),
        )
        failing = SqliteSessionStore(path)
        with pytest.raises(sqlite3.OperationalError):
            await failing.schema_version()
        await failing.aclose()
    backup = path.with_name(f"sessions.db.bak-{version}")
    backup_bytes = backup.read_bytes()
    for database in (path, backup):
        with closing(sqlite3.connect(database)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone() == (version,)
            assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert (
                conn.execute(
                    "SELECT name FROM sqlite_master WHERE name = 'temp_artifacts'"
                ).fetchone()
                is None
            )

    for _ in range(2):
        upgraded = SqliteSessionStore(path)
        assert await upgraded.schema_version() == storage.SCHEMA_VERSION
        assert await upgraded.list_board_artifacts(*SCOPE) == ()
        assert await upgraded.get_tool_approval_request(session.id, request.id) == request
        assert await upgraded.start_board_work(*SCOPE, card.id, USER, "start") == started
        assert (
            await upgraded.finish_board_work(
                *SCOPE,
                card.id,
                admission.work.worker.id,
                AGENT,
                "finish",
                "Legacy summary",
                artifacts=(),
            )
            == finished
        )
        assert (await upgraded.list_card_results(*SCOPE, card.id)).items == (finished.result,)
        await upgraded.aclose()

    assert backup.read_bytes() == backup_bytes
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        conn.execute(f"PRAGMA user_version = {storage.SCHEMA_VERSION + 1}")
    future = SqliteSessionStore(path)
    with pytest.raises(StorageError, match="newer than this code understands"):
        await future.schema_version()
    await future.aclose()


async def finish_preview(store, card_id, request_id: str, summary: str, artifacts=()):
    work = await store.start_board_work(*SCOPE, card_id, USER, request_id)
    return await store.finish_board_work(
        *SCOPE, card_id, work.work.worker.id, AGENT, request_id, summary, artifacts=artifacts
    )


async def test_previews_bound_both_collections_across_history(stores) -> None:
    store, _, _ = stores
    card = await store.create_board_card(*SCOPE, creation_id="card", title="Task")
    assert await store.list_board_previews(*SCOPE, card_ids=(card.id,)) == {
        card.id: BoardCollectionPreview()
    }

    targets = (
        target("proposal"),
        target("design"),
        target("tasks"),
        target("specs"),
    )
    older = await finish_preview(store, card.id, "older", "Older outputs.", targets)
    for index in range(3):
        await finish_preview(store, card.id, f"new-{index}", f"Newer {index}")
    preview = (await store.list_board_previews(*SCOPE, card_ids=(card.id,)))[card.id]
    history = (await store.list_card_results(*SCOPE, card.id)).items
    assert [item.id for item in preview.recent_results] == [item.id for item in history[:3]]
    assert preview.output_artifact_count == len(targets)
    assert len(preview.recent_outputs) == 3
    assert {link.result_id for link in preview.recent_outputs} == {older.result.id}
    links = [
        link for link in await store.list_board_artifacts(*SCOPE) if link.result_id is not None
    ]
    assert [link.id for link in preview.recent_outputs] == [
        link.id for link in sorted(links, key=lambda item: (item.created_at, item.id))
    ][:3]

    repeated = await finish_preview(store, card.id, "repeat", "Repeat.", (targets[0],))
    updated = (await store.list_board_previews(*SCOPE, card_ids=(card.id,)))[card.id]
    assert updated.output_artifact_count == len(targets) + 1
    assert updated.recent_outputs[0].result_id == repeated.result.id
    assert updated.recent_outputs[0].reference == targets[0].requested.reference
    assert {link.result_id for link in updated.recent_outputs} == {
        older.result.id,
        repeated.result.id,
    }
