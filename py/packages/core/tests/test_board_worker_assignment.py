from dataclasses import replace

import pytest
from aodev_core.domain import Author, SessionParticipant
from aodev_core.kanban import (
    BoardWorker,
    BoardWorkerMember,
    BoardWorkerOrigin,
    board_agent_membership,
)


@pytest.mark.parametrize(
    ("origin", "roster", "participant", "controlled", "assigned"),
    [
        (BoardWorkerOrigin.RUN, ("beam",), None, False, ("beam",)),
        (BoardWorkerOrigin.RUN, ("beam", "peer"), None, False, ("beam", "peer")),
        (BoardWorkerOrigin.RUN, ("beam",), None, True, ("beam",)),
        (BoardWorkerOrigin.TAKE_INTO_CHAT, ("beam",), None, False, ("beam",)),
        (BoardWorkerOrigin.AGENT_TAKE, (), "beam", False, ("beam",)),
        (BoardWorkerOrigin.TAKE, (), None, False, ()),
    ],
)
def test_assignment_matches_session_membership(origin, roster, participant, controlled, assigned):
    worker = BoardWorker(
        "worker",
        origin,
        "2026-01-01",
        Author("user", "owner"),
        tuple(BoardWorkerMember(member, "agent", member) for member in roster),
        "session",
        participant,
        "launch" if controlled else None,
        controlled,
    )
    for candidate in ("beam", "peer", "same-agent", "owner", "agent", None):
        assert worker.is_assigned_to("session", candidate) == (candidate in assigned)
        assert not worker.is_assigned_to("different-session", candidate)
    assert not replace(worker, roster=(), participant_id=None).is_assigned_to("session", "beam")


def test_resolve_agent_membership_only_when_unambiguous():
    first = SessionParticipant("first", "agent", "agent")
    second = SessionParticipant("second", "agent", "agent")
    peer = SessionParticipant("peer", "agent", "different-agent")
    assert board_agent_membership((first, peer), None, "agent") == first
    assert board_agent_membership((first, second, peer), None, "agent") is None
    assert board_agent_membership((first, second, peer), second.id, "agent") == second
    assert board_agent_membership((first, peer), peer.id, "agent") is None
    assert board_agent_membership((), None, "agent") is None
