from dataclasses import replace

import pytest
from aodev_core.board_relations import (
    BoardDependencyCycle,
    BoardRelation,
    RelationDirection,
    RelationInput,
    RelationKind,
    project_relation,
    unresolved_prerequisites,
    validate_relation,
)
from aodev_core.kanban import BoardCard, BoardCardNotFound


def edge(subject: str, target: str, kind: RelationKind = RelationKind.DEPENDS_ON) -> BoardRelation:
    return BoardRelation("edge", "project", subject, kind, target, " plan ", "2026-12-30T00:00:00Z")


def test_inverse_and_symmetric_identity() -> None:
    cards = {"a": BoardCard("a", "done", "A"), "b": BoardCard("b", "backlog", "B")}
    related = edge("b", "a", RelationKind.RELATED_TO)
    assert related.identity == edge("a", "b", RelationKind.RELATED_TO).identity
    assert related.reason == "plan"
    assert project_relation(related, "a", cards).direction == RelationDirection.RELATED_TO
    assert project_relation(related, "b", cards).peer.id == "a"
    derived = edge("b", "a", RelationKind.DERIVED_FROM)
    dependency = edge("b", "a")
    assert len({related.identity, derived.identity, dependency.identity}) == 3
    assert project_relation(derived, "a", cards).direction == RelationDirection.PRODUCED
    assert project_relation(dependency, "a", cards).direction == RelationDirection.BLOCKS
    assert project_relation(dependency, "b", cards).direction == RelationDirection.DEPENDS_ON


def test_complete_cycle_with_multiple_paths_and_scope() -> None:
    cards = {id: BoardCard(id, "backlog", id.upper()) for id in "abcde"}
    edges = [edge("a", "c"), edge("c", "e"), edge("a", "b"), edge("b", "d"), edge("d", "e")]
    with pytest.raises(BoardDependencyCycle) as failed:
        validate_relation("project", "e", "a", RelationKind.DEPENDS_ON, cards, edges)
    assert [(card.id, card.title) for card in failed.value.cycle] == [
        (id, id.upper()) for id in "eace"
    ]
    foreign = replace(edge("a", "e"), project_id="foreign")
    provenance = edge("a", "e", RelationKind.DERIVED_FROM)
    validate_relation("project", "e", "a", RelationKind.DEPENDS_ON, cards, [foreign, provenance])
    with pytest.raises(BoardCardNotFound):
        validate_relation("project", "a", "foreign", RelationKind.DEPENDS_ON, cards, edges)


def test_self_and_blank_reasons() -> None:
    card = BoardCard("a", "backlog", "A")
    with pytest.raises(BoardDependencyCycle) as failed:
        validate_relation("project", "a", "a", RelationKind.DEPENDS_ON, {"a": card}, [])
    assert [step.id for step in failed.value.cycle] == ["a", "a"]
    with pytest.raises(ValueError, match="distinct"):
        validate_relation("project", "a", "a", RelationKind.RELATED_TO, {"a": card}, [])
    with pytest.raises(ValueError, match="nonblank"):
        RelationInput(RelationKind.RELATED_TO, "b", " \n ")


def test_occurrence_identity_survives_resolution_and_blockers_are_direct() -> None:
    provenance = replace(edge("b", "a", RelationKind.DERIVED_FROM), source_worker_id="worker")
    resolved = provenance.resolve("project", "a", "worker", "result")
    assert resolved.identity == provenance.identity
    assert resolved.source_result_id == "result"
    assert provenance.resolve("other", "a", "worker", "result") is provenance
    cards = {
        "a": BoardCard("a", "backlog", "A"),
        "b": BoardCard("b", "done", "B"),
        "c": BoardCard("c", "backlog", "C"),
    }
    edges = [edge("b", "a"), edge("c", "b"), provenance]
    assert unresolved_prerequisites("project", "c", "done", cards, edges) == ()
    assert [card.id for card in unresolved_prerequisites("project", "b", "done", cards, edges)] == [
        "a"
    ]
