from datetime import UTC, date, datetime

import pytest
from aodev_core.board_artifacts import (
    ArtifactInput,
    BoardArtifact,
    OpenSpecReference,
    PreparedArtifact,
    duplicate_artifact,
)
from aodev_core.task_session_links import TaskLinkSource


@pytest.mark.parametrize(
    "selectors",
    [
        {"change": "../foreign"},
        {"change": ".."},
        {"archived": 0},
        {"artifact": "proposal", "capability": "delta"},
        {"artifact": "specs", "capability": "nested/delta"},
        {"section": "2"},
        {"artifact": "tasks", "section": "  "},
    ],
)
def test_exact_reference_selectors(selectors):
    with pytest.raises(ValueError):
        OpenSpecReference(**({"change": "change", "archived": False} | selectors))


def test_optional_reason_origin_and_exact_archived_identity():
    reference = OpenSpecReference("change", False, "tasks", section="Section key")
    with pytest.raises(ValueError):
        ArtifactInput(reference, "  ")
    request = ArtifactInput(reference, " Use the section. ")
    assert request.reason == "Use the section."
    assert ArtifactInput(reference).reason is None

    prepared = PreparedArtifact("project", request, date(2026, 1, 1))
    origin = TaskLinkSource("session", "call", "message")
    args = ("link", "project", "card", None, prepared, reference, datetime.now(UTC), origin)
    link = BoardArtifact(*args)
    assert link.visible_origin(lambda item: item.session_id == "session") == origin
    assert link.visible_origin(lambda _: False) is None
    assert duplicate_artifact([link], link) == link
    archived = link.archive("2026-12-31-change")
    assert archived.id == link.id and archived.prepared == prepared and archived.origin == origin
    assert archived.reference.section == reference.section
    assert duplicate_artifact([archived], link) is None
    with pytest.raises(ValueError, match="fixed"):
        archived.archive("different")
