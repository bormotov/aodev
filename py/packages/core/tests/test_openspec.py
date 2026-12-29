"""OpenSpec project support domain values."""

from __future__ import annotations

import pytest
from aodev_core.command_history import OpenSpecSessionEvent, SessionFeedEvent
from aodev_core.domain import Project
from aodev_core.openspec import (
    SUPPORTED_OPENSPEC_VERSIONS,
    OpenSpecProbeResult,
    is_supported_openspec_version,
)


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


@pytest.mark.parametrize(
    "version",
    ["2.5.0", "2.5.1", "2.5.12", "2.5.12+local.1", "2.5.999+001"],
)
def test_supported_openspec_version_accepts_stable_2_5(version: str) -> None:
    assert SUPPORTED_OPENSPEC_VERSIONS == ">=2.5.0 <2.6.0"
    assert is_supported_openspec_version(version)


@pytest.mark.parametrize(
    "version",
    [
        "1.16.1",
        "2.4.9",
        "2.6.0",
        "3.0.0",
        "2.5.1-rc.1",
        "2.5.0-rc.1+build.1",
        "",
        "2.5",
        "2.5.0.1",
        "v2.5.0",
        "02.5.0",
        "2.05.0",
        "2.5.0+",
        "2.5.0+build..1",
    ],
)
def test_supported_openspec_version_rejects_other_versions(version: str) -> None:
    assert not is_supported_openspec_version(version)


def test_openspec_probe_result_shape() -> None:
    result = OpenSpecProbeResult(
        available=True,
        supported=True,
        version="2.5.0",
        install_scope="standalone",
    )
    assert result.supported_range == SUPPORTED_OPENSPEC_VERSIONS
    assert (result.version, result.install_scope, result.detail) == (
        "2.5.0",
        "standalone",
        "",
    )
    unavailable = OpenSpecProbeResult(available=False, supported=False, detail="not installed")
    assert unavailable.version is None
    assert not unavailable.available
    with pytest.raises(ValueError):
        OpenSpecProbeResult(available=False, supported=True)
