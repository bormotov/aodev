import json
from dataclasses import FrozenInstanceError, replace

import pytest
from aodev_core.board_results import (
    SCENARIO_RESULT_KINDS,
    BoardCollectionPreview,
    BoardResult,
    BoardResultPreview,
    BoardResultSource,
)
from aodev_core.domain import Author
from aodev_core.kanban import (
    BoardCard,
    BoardTaskType,
    BoardWorker,
    BoardWorkerConflict,
    BoardWorkerOrigin,
    BoardWorkOutcome,
    ColumnRole,
)

IDENTITY = dict(
    id="result", project_id="project", card_id="card", created_at="2026-12-29T00:00:00Z"
)
SOURCE = BoardResultSource("launch", "historical-chat")


def test_board_result_can_hold_text_and_actual_author_without_a_source() -> None:
    author = Author("human", "viewer")
    result = BoardResult(**IDENTITY, kind="summary", summary="Completed work.", author=author)
    assert result.author == author and result.summary == "Completed work."
    assert result.source is None
    with pytest.raises(FrozenInstanceError):
        result.summary = "Changed"
    with pytest.raises(FrozenInstanceError):
        SOURCE.session_id = "different-chat"


@pytest.mark.parametrize("launch_id,session_id", [(None, "chat"), ("launch", None), (" ", "chat")])
def test_board_result_source_requires_both_ids(launch_id, session_id) -> None:
    with pytest.raises(ValueError, match="launch and session ID"):
        BoardResultSource(launch_id, session_id)


@pytest.mark.parametrize(
    "content",
    [
        {},
        {"summary": " \n\t"},
        {"document_json": "null"},
        {"document_json": "{}"},
        {"document_json": "["},
        {"document_json": bytearray(b'{"content":1}')},
    ],
)
def test_board_result_requires_meaningful_content(content) -> None:
    with pytest.raises(ValueError):
        BoardResult(**IDENTITY, kind="summary", **content)


@pytest.mark.parametrize("kind", SCENARIO_RESULT_KINDS)
def test_scenario_result_requires_a_document_and_source(kind) -> None:
    with pytest.raises(ValueError, match="document and launch source"):
        BoardResult(**IDENTITY, kind=kind, summary="Completed", source=SOURCE)
    with pytest.raises(ValueError, match="document and launch source"):
        BoardResult(**IDENTITY, kind=kind, document_json='{"options":[]}')
    valid = BoardResult(**IDENTITY, kind=kind, document_json='{"options":[]}', source=SOURCE)
    assert valid.author is None and valid.summary is None
    assert valid.source == SOURCE


@pytest.mark.parametrize(
    "kind,payload",
    [
        (BoardTaskType.IDEAS, {"options": [{"rank": 1, "authors": [{"name": "First"}]}]}),
        (BoardTaskType.REVIEW, {"kind": "review", "review": {"accepted_risk_ids": ["risk"]}}),
        (BoardTaskType.DEBATE, {"kind": "debate", "debate": {"stop_reason": "round_limit"}}),
    ],
)
def test_scenario_mapping_keeps_document_and_common_metadata_separate(kind, payload) -> None:
    document = {
        **{key: value for key, value in IDENTITY.items() if key != "project_id"},
        "launch_id": SOURCE.launch_id,
        "options": [],
        "failures": [],
        "unscored_option_ids": [],
        **payload,
    }
    raw = json.dumps(document, indent=2)
    result = BoardResult.from_scenario(**IDENTITY, kind=kind, source=SOURCE, document_json=raw)
    assert (result.id, result.project_id, result.card_id, result.created_at) == tuple(
        IDENTITY.values()
    )
    assert result.kind == kind and result.source == SOURCE
    assert result.document_json == raw and json.loads(result.document_json) == document
    assert result.summary is None and result.author is None
    with pytest.raises(ValueError, match="kind does not match"):
        BoardResult.from_scenario(
            **IDENTITY,
            kind=kind,
            source=SOURCE,
            document_json=json.dumps(document | {"kind": None}),
        )
    with pytest.raises(ValueError, match="scope does not match"):
        BoardResult.from_scenario(
            **IDENTITY, kind=kind, source=replace(SOURCE, launch_id="other"), document_json=raw
        )


@pytest.mark.parametrize("role", list(ColumnRole))
def test_worker_start_preserves_taker_and_starts_from_every_column(role) -> None:
    first = Author("human", "first")
    current = Author("human", "current")
    worker = BoardWorker("worker", BoardWorkerOrigin.TAKE, IDENTITY["created_at"], current)
    card = BoardCard("card", role, "Task", taker=first, result_count=3)
    started = card.start_work(worker, ColumnRole.IN_PROGRESS)
    assert started.taker == first
    assert started.column_id == ColumnRole.IN_PROGRESS and started.result_count == 3
    assert len(started.active_workers) == 1
    assert not started.is_stalled(ColumnRole.IN_PROGRESS)
    assert card.is_stalled(role) is (role == ColumnRole.IN_PROGRESS)
    assert not hasattr(started, "active_worker_count")
    with pytest.raises(FrozenInstanceError):
        worker.actor = first


@pytest.mark.parametrize("last_outcome", list(BoardWorkOutcome))
def test_worker_settlement_depends_on_remaining_workers_and_last_outcome(last_outcome) -> None:
    author = Author("human", "author")
    worker = BoardWorker("one", BoardWorkerOrigin.TAKE, IDENTITY["created_at"], author)
    other = replace(worker, id="two")
    before = (
        BoardCard("card", "ready", "Task").start_work(worker, "doing").start_work(other, "doing")
    )
    assert before.taker == author
    after_first = before.settle_work("one", BoardWorkOutcome.COMPLETED, "doing", "done")
    assert after_first.column_id == "doing" and after_first.active_workers == (other,)
    after_last = after_first.settle_work("two", last_outcome, "doing", "done")
    assert after_last.result_count == 2 and not after_last.active_workers
    successful = last_outcome == BoardWorkOutcome.COMPLETED
    assert after_last.column_id == ("done" if successful else "doing")
    assert after_last.is_stalled(ColumnRole.DONE if successful else ColumnRole.IN_PROGRESS) is (
        not successful
    )
    with pytest.raises(BoardWorkerConflict):
        after_last.settle_work("two", last_outcome, "doing", "done")


def test_worker_result_uses_immutable_attribution_and_trimmed_summary() -> None:
    taker = Author("human", "taker")
    finisher = Author("agent", "finisher")
    worker = BoardWorker("one", BoardWorkerOrigin.TAKE, IDENTITY["created_at"], taker)
    result = BoardResult(
        **IDENTITY, kind="text", worker=worker, author=finisher, summary="  Ready \n"
    )
    assert result.author == finisher and result.worker.actor == taker
    assert result.summary == "Ready" and not result.is_published_document


def test_result_preview_bounds_unicode_summary_and_keeps_attribution() -> None:
    author = Author("agent", "agent")
    result = BoardResult(**IDENTITY, kind="text", summary="🙂" * 130, author=author)
    preview = BoardResultPreview.from_result(result)
    assert preview.summary_excerpt == "🙂" * 120
    assert len(preview.summary_excerpt) == 120
    assert (preview.id, preview.created_at, preview.outcome) == (
        result.id,
        result.created_at,
        result.outcome,
    )
    assert preview.author == author and preview.worker is None


def test_result_preview_omits_an_absent_summary() -> None:
    result = BoardResult(**IDENTITY, kind="ideas", document_json='{"options":[]}', source=SOURCE)
    preview = BoardResultPreview.from_result(result)
    assert preview.summary_excerpt is None
    assert preview.id == result.id and preview.outcome == result.outcome


def test_collection_preview_is_bounded() -> None:
    item = BoardResultPreview("result", IDENTITY["created_at"], BoardWorkOutcome.COMPLETED)
    assert BoardCollectionPreview((item,) * 3).recent_results == (item,) * 3
    with pytest.raises(ValueError, match="bounded"):
        BoardCollectionPreview((item,) * 4)
    with pytest.raises(ValueError, match="bounded"):
        BoardCollectionPreview(recent_outputs=(None,) * 4)
