import json
from dataclasses import FrozenInstanceError, replace

import pytest
from aodev_core.board_results import SCENARIO_RESULT_KINDS, BoardResult, BoardResultSource
from aodev_core.domain import Author
from aodev_core.kanban import BoardTaskType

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
