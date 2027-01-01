from contextlib import asynccontextmanager
from datetime import date

from aodev_core.board_artifacts import ArtifactInput, OpenSpecReference, PreparedArtifact
from aodev_core.domain import Project
from aodev_store import SqliteSessionStore
from test_board_artifact_storage import AGENT, SCOPE, USER


def output(artifact="proposal", **selectors):
    reference = OpenSpecReference("example", False, artifact, **selectors)
    return PreparedArtifact(
        "project", ArtifactInput(reference, f"Use the {artifact}"), date(2026, 12, 1)
    )


async def finish(store, card_id, request_id: str, summary: str, artifacts=()):
    work = await store.start_board_work(*SCOPE, card_id, USER, request_id)
    return await store.finish_board_work(
        *SCOPE,
        card_id,
        work.work.worker.id,
        AGENT,
        request_id,
        summary,
        artifacts=artifacts,
    )


async def test_preview_keeps_history_order_for_equal_timestamps(tmp_path) -> None:
    store = SqliteSessionStore(tmp_path / "ties.db")
    try:
        await store.create_project(Project("project", "workspace", "Project"))
        await store.set_board_enabled(*SCOPE, True)
        await store.set_openspec_enabled(*SCOPE, True)
        card = await store.create_board_card(*SCOPE, creation_id="card", title="Task")
        for index in range(4):
            await finish(store, card.id, f"work-{index}", f"Result {index}", (output(),))
        async with store._agent_transaction() as conn:
            await conn.execute(
                "UPDATE project_board_results SET created_at = '2026-12-30T12:00:00Z'"
            )
            await conn.execute(
                """UPDATE project_board_artifacts SET link_json = json_set(
                    link_json, '$.created_at', '2026-12-30T12:00:00+00:00')"""
            )
        history = (await store.list_card_results(*SCOPE, card.id)).items
        preview = (await store.list_board_previews(*SCOPE, card_ids=(card.id,)))[card.id]
        assert len({item.created_at for item in history}) == 1
        assert [item.id for item in preview.recent_results] == [item.id for item in history[:3]]
        links = [
            link for link in await store.list_board_artifacts(*SCOPE) if link.result_id is not None
        ]
        expected = [
            link
            for result in history[:3]
            for link in sorted(
                (item for item in links if item.result_id == result.id),
                key=lambda item: (item.created_at, item.id),
            )
        ][:3]
        assert [link.id for link in preview.recent_outputs] == [link.id for link in expected]
    finally:
        await store.aclose()


async def test_preview_query_count_is_independent_of_cards(tmp_path, monkeypatch) -> None:
    store = SqliteSessionStore(tmp_path / "batch.db")
    try:
        await store.create_project(Project("project", "workspace", "Project"))
        await store.set_board_enabled(*SCOPE, True)
        await store.set_openspec_enabled(*SCOPE, True)
        cards = []
        for index in range(6):
            card = await store.create_board_card(
                *SCOPE, creation_id=f"card-{index}", title=f"Card {index}"
            )
            await finish(store, card.id, f"work-{index}", "Done.", (output(),))
            cards.append(card)

        connect = store._connect
        queries: list[str] = []

        @asynccontextmanager
        async def traced_connect():
            async with connect() as conn:
                await conn.set_trace_callback(queries.append)
                try:
                    yield conn
                finally:
                    await conn.set_trace_callback(None)

        monkeypatch.setattr(store, "_connect", traced_connect)
        counts = set()
        for size in (1, len(cards)):
            queries.clear()
            selected = tuple(card.id for card in cards[:size])
            previews = await store.list_board_previews(*SCOPE, card_ids=selected)
            assert previews.keys() == set(selected)
            assert all(item.output_artifact_count == 1 for item in previews.values())
            counts.add(sum(query.lstrip().upper().startswith("SELECT") for query in queries))
        assert counts == {3}
    finally:
        await store.aclose()
