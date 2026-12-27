from dataclasses import replace

import pytest
from aodev_core.review import (
    ReviewDecision,
    ReviewMember,
    ReviewOutcome,
    ReviewProgress,
    ReviewValidationError,
    build_review_result,
    require_review_submission,
    validate_review_comments,
    validate_review_decisions,
    validate_review_revision,
)

AUTHOR = ReviewMember("author", "same-agent", "Author")
HOLDER = ReviewMember("holder", "same-agent", "Holder")


def comments():
    ids = iter(("blocker", "suggestion"))
    return validate_review_comments(
        [
            {"classification": "blocking", "text": "Missing owner."},
            {"classification": "suggestion", "text": "Shorten the title."},
        ],
        reviewer=AUTHOR,
        round_number=1,
        new_id=lambda: next(ids),
    )


def test_classification_and_empty_review() -> None:
    blocker, suggestion = comments()
    assert blocker.is_open_blocker and not suggestion.is_open_blocker
    assert blocker.author == suggestion.author == AUTHOR
    assert validate_review_comments([], reviewer=AUTHOR, round_number=1, new_id=lambda: "") == ()
    with pytest.raises(ReviewValidationError, match="classification"):
        validate_review_comments(
            [{"classification": "other", "text": "Comment"}],
            reviewer=AUTHOR,
            round_number=1,
            new_id=lambda: pytest.fail("malformed submission must not allocate IDs"),
        )


def test_revision_keeps_unchanged_draft_and_answers_a_user_closed_blocker() -> None:
    blocker, suggestion = comments()
    accepted = replace(
        blocker, decision=ReviewDecision(ReviewOutcome.ACCEPTED_RISK, "human", "User", 1)
    )
    response = {
        "draft": " Same draft.\n",
        "replies": [
            {"comment_id": "blocker", "text": "The owner is already listed."},
            {"comment_id": "suggestion", "text": "The title is needed for clarity."},
        ],
    }
    revision = validate_review_revision(response, (accepted, suggestion))
    assert revision.draft == response["draft"]
    assert set(revision.replies) == {"blocker", "suggestion"}
    replies = response["replies"]
    for bad in (
        replies[:1],
        replies + replies[:1],
        [*replies, {"comment_id": "extra", "text": "No"}],
        [replies[0], {"comment_id": "suggestion", "text": "   "}],
    ):
        with pytest.raises(ReviewValidationError):
            validate_review_revision({**response, "replies": bad}, (accepted, suggestion))


def test_decisions_use_membership_and_validate_whole_response() -> None:
    blocker, suggestion = comments()
    response = [{"comment_id": blocker.id, "decision": "close"}]
    assert validate_review_decisions(response, reviewer=AUTHOR, assigned=(blocker,)) == {blocker.id}
    with pytest.raises(ReviewValidationError, match="author membership"):
        validate_review_decisions(response, reviewer=HOLDER, assigned=(blocker,))
    for bad in ([], response * 2, [{"comment_id": suggestion.id, "decision": "close"}]):
        with pytest.raises(ReviewValidationError):
            validate_review_decisions(bad, reviewer=AUTHOR, assigned=(blocker,))
    assert blocker.is_open_blocker


def test_review_failure_and_disjoint_result_lists() -> None:
    with pytest.raises(ReviewValidationError, match="no reviewer"):
        require_review_submission(0)
    require_review_submission(1)
    blocker, suggestion = comments()
    accepted = replace(
        blocker, id="risk", decision=ReviewDecision(ReviewOutcome.ACCEPTED_RISK, "human", "User", 1)
    )
    resolved = replace(
        blocker,
        id="resolved",
        decision=ReviewDecision(ReviewOutcome.RESOLVED, AUTHOR.membership_id, AUTHOR.name, 1),
    )
    progress = ReviewProgress(
        HOLDER,
        1,
        1,
        "Final draft.",
        (blocker, accepted, resolved, suggestion),
        ("Author: invalid",),
    )
    result = build_review_result(
        progress, result_id="result", card_id="card", launch_id="launch", created_at="now"
    )
    assert result["review"]["open_disagreement_ids"] == ["blocker"]
    assert result["review"]["accepted_risk_ids"] == ["risk"]
    assert result["failures"] == ["Author: invalid"]
    assert len(result["review"]["threads"]) == 4
