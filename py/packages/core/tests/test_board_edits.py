from dataclasses import FrozenInstanceError

import pytest
from aodev_core.board_edits import BoardCardEdit, BoardEditField, BoardEditPreview, Omitted
from aodev_core.errors import ToolArgumentError
from aodev_core.kanban import BoardCard, BoardTaskType

BASE = {"card_id": "card", "reason": "Согласовали правку."}
ALLOWED_TYPES = {BoardTaskType.TASK, BoardTaskType.BUG}


def preview(card: BoardCard, **edits: object) -> BoardEditPreview:
    return BoardEditPreview.prepare(
        BoardCardEdit.from_arguments(BASE | edits, ALLOWED_TYPES),
        card,
        2,
        preview_id="preview",
        project_id="project",
        project_name="Project",
    )


@pytest.mark.parametrize(
    "edits",
    [
        {},
        {"card_id": " "},
        {"reason": "\n\t"},
        {"title": None},
        {"title": " "},
        {"description": []},
        {"task_type": None},
        {"task_type": "unknown"},
        {"task_type": "debate"},
        {"confirmed": True, "title": "changed"},
    ],
)
def test_rejects_malformed_partial_edits(edits: dict) -> None:
    with pytest.raises(ToolArgumentError):
        BoardCardEdit.from_arguments(BASE | edits, ALLOWED_TYPES)


def test_distinguishes_absent_and_null() -> None:
    title_only = BoardCardEdit.from_arguments(BASE | {"title": "New"}, ALLOWED_TYPES)
    assert title_only.description is Omitted.field
    card = BoardCard("card", "backlog", "Old", "Details")
    [change] = preview(card, description=None).changes
    assert change.field is BoardEditField.description
    assert change.before == "Details"
    assert change.after is None
    assert "-Details\n" in change.diff


@pytest.mark.parametrize("edits", [{"title": "Old"}, {"description": None}, {"task_type": "task"}])
def test_rejects_no_op(edits: dict) -> None:
    with pytest.raises(ToolArgumentError, match="does not change"):
        preview(BoardCard("card", "done", "Old"), **edits)


def test_stable_order_and_unambiguous_diff() -> None:
    old = BoardCard("card", "doing", "Old ", "Один\n Два\t\n")
    updated = preview(old, description="Один\n Два\\t", task_type="bug", title="Old")
    title, kind, description = updated.changes
    assert (title.field, kind.field, description.field) == tuple(BoardEditField)
    assert title.diff == "--- before/title\n+++ after/title\n@@ -1 +1 @@\n-Old \n+Old\n"
    assert description.diff == (
        "--- before/description\n+++ after/description\n@@ -1,3 +1,2 @@\n"
        " Один\n- Два\\t\n-\n+ Два\\\\t\n"
    )
    assert description.before == old.description
    assert description.after == "Один\n Два\\t"
    assert updated.reason == BASE["reason"]
    with pytest.raises(FrozenInstanceError):
        updated.revision = 4


def test_empty_description_and_null_have_distinct_diff() -> None:
    [change] = preview(BoardCard("card", "done", "Old"), description="").changes
    assert change.diff == "--- before/description\n+++ after/description\n@@ -0,0 +1 @@\n+\n"
