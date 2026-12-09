"""Session panel state and durable board change notifications."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class SessionPanel:
    """The stored open state and selected tab of a session's side panel.

    A tab is an opaque identifier: the store and the server keep it without
    interpreting it. Closing the panel keeps the selected tab.
    """

    open: bool = False
    tab: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.open, bool):
            raise ValueError("panel open must be boolean")
        if self.tab is not None and (not isinstance(self.tab, str) or not self.tab):
            raise ValueError("panel tab must be nonblank text")


@dataclass(frozen=True, slots=True)
class BoardSessionEvent:
    """A project board changed; refresh data for the receiving session's panel.

    The event carries no board data. ``session_id`` is the session whose stream
    delivered it, and ``project_id`` identifies the changed project.
    """

    sequence: int
    session_id: str
    project_id: str
    type: Literal["board.updated"] = field(default="board.updated", init=False)

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("event sequence must be positive")
        if not self.session_id:
            raise ValueError("event session is required")
        if not self.project_id:
            raise ValueError("event project is required")


@runtime_checkable
class SessionPanelStore(Protocol):
    """Reads and writes the panel state stored on a session."""

    async def get_session_panel(self, session_id: str) -> SessionPanel: ...

    async def set_session_panel(self, session_id: str, panel: SessionPanel) -> None: ...
