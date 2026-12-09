"""OpenSpec project support domain values."""

from __future__ import annotations

import pytest
from aodev_core.command_history import OpenSpecSessionEvent, SessionFeedEvent
from aodev_core.domain import Project
from aodev_core.openspec import SUPPORTED_OPENSPEC_VERSIONS, OpenSpecProbeResult


def test_projects_start_with_openspec_disabled() -> None:
    assert Project("project", "workspace", "Project").openspec_enabled is False
    with pytest.raises(ValueError):
        Project("project", "workspace", "Project", openspec_enabled="yes")  # type: ignore[arg-type]


def test_openspec_event_carries_receiving_session_and_project() -> None:
    event: SessionFeedEvent = OpenSpecSessionEvent(7, "session-a", "project-a")
    assert isinstance(event, OpenSpecSessionEvent)
    assert (event.sequence, event.session_id, event.project_id) == (
        7,
        "session-a",
        "project-a",
    )
    assert event.type == "openspec.updated"


def test_openspec_probe_result_shape() -> None:
    result = OpenSpecProbeResult(
        available=True,
        supported=True,
        version="1.16.1",
        install_scope="global",
    )
    assert result.supported_range == SUPPORTED_OPENSPEC_VERSIONS
    assert (result.version, result.install_scope, result.detail) == (
        "1.16.1",
        "global",
        "",
    )
    unavailable = OpenSpecProbeResult(available=False, supported=False, detail="not installed")
    assert unavailable.version is None
    assert not unavailable.available
    with pytest.raises(ValueError):
        OpenSpecProbeResult(available=False, supported=True)
