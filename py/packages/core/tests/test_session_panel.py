"""Session panel domain state and board change event values."""

from __future__ import annotations

import pytest
from aodev_core.command_history import BoardSessionEvent, SessionFeedEvent
from aodev_core.domain import Session
from aodev_core.session_panel import SessionPanel


def test_new_session_panel_is_closed_without_a_tab() -> None:
    assert Session("session").panel == SessionPanel(False, None)


def test_closing_keeps_the_selected_tab() -> None:
    panel = SessionPanel(True, "board")
    assert SessionPanel(False, panel.tab) == SessionPanel(False, "board")


def test_tab_is_opaque_text() -> None:
    panel = SessionPanel(True, "future-tab")
    assert panel.tab == "future-tab"
    with pytest.raises(ValueError):
        SessionPanel(True, "")


def test_board_event_carries_receiving_session_and_project() -> None:
    event: SessionFeedEvent = BoardSessionEvent(7, "session-a", "project-a")
    assert isinstance(event, BoardSessionEvent)
    assert (event.sequence, event.session_id, event.project_id) == (
        7,
        "session-a",
        "project-a",
    )
    assert event.type == "board.updated"
