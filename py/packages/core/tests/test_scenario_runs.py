import pytest
from aodev_core.scenario_runs import (
    ScenarioOption,
    ScenarioPhase,
    ScenarioProgress,
    ScenarioProposal,
    ScenarioResult,
    ScenarioStatus,
    ScenarioValidationError,
    eligible_memberships,
    rank_options,
    singleton_options,
    validate_ballot,
    validate_grouping,
    validate_proposals,
)


def test_scenario_types_capture_progress_and_result() -> None:
    result = ScenarioResult("result-a", "card-a", "launch-a", ())
    progress = ScenarioProgress(
        "message-a", ScenarioPhase.PROPOSAL, 1, 3, 0, ScenarioStatus.RUNNING
    )

    assert result.options == ()
    assert progress.completed_steps == 1


@pytest.mark.parametrize(
    "response",
    [
        ["one", "two", "three", "four"],
        ["one", "   "],
        ["one", 2],
        "one",
    ],
)
def test_proposal_validator_rejects_the_whole_invalid_response(response: object) -> None:
    with pytest.raises(ScenarioValidationError):
        validate_proposals(response, membership_id="member-a", proposal_limit=3, id_prefix="p-a")


def test_proposals_keep_repeated_agent_memberships_distinct() -> None:
    first = validate_proposals(
        ["One idea"], membership_id="membership-a", proposal_limit=3, id_prefix="p-a"
    )[0]
    second = validate_proposals(
        ["Another idea"], membership_id="membership-b", proposal_limit=3, id_prefix="p-b"
    )[0]
    options = validate_grouping([[first.id, second.id]], (first, second))

    assert options[0].author_membership_ids == {"membership-a", "membership-b"}
    assert eligible_memberships(options[0], ("membership-a", "membership-b", "membership-c")) == (
        "membership-c",
    )


@pytest.mark.parametrize(
    "groups",
    [[], [[]], [["p-a"], ["p-a"]], [["p-a", "unknown"]], [["p-a"]]],
)
def test_grouping_rejects_invalid_partitions_and_can_fall_back(groups: list[list[str]]) -> None:
    proposals = (
        ScenarioProposal("p-a", "First", "member-a"),
        ScenarioProposal("p-b", "Second", "member-b"),
    )
    with pytest.raises(ScenarioValidationError):
        validate_grouping(groups, proposals)
    fallback = singleton_options(proposals)
    assert [option.text for option in fallback] == ["First", "Second"]


def test_grouping_preserves_originals_and_coauthors() -> None:
    proposals = (
        ScenarioProposal("p-a", "Start with a pilot", "member-a"),
        ScenarioProposal("p-b", "Run a limited trial", "member-b"),
        ScenarioProposal("p-c", "Measure results", "member-c"),
    )
    options = validate_grouping([["p-b", "p-a"], ["p-c"]], proposals)

    assert options[0].text == "Start with a pilot"
    assert [proposal.id for proposal in options[0].originals] == ["p-a", "p-b"]
    assert eligible_memberships(options[0], ("member-a", "member-b", "member-c")) == ("member-c",)


@pytest.mark.parametrize(
    "response",
    [
        [{"option_id": "option-a", "score": 5}],
        [
            {"option_id": "option-a", "score": 5},
            {"option_id": "option-a", "score": 4},
        ],
        [
            {"option_id": "option-a", "score": 5},
            {"option_id": "unknown", "score": 4},
        ],
        [
            {"option_id": "option-a", "score": True},
            {"option_id": "option-b", "score": 4},
        ],
        [
            {"option_id": "option-a", "score": 0},
            {"option_id": "option-b", "score": 4},
        ],
        [
            {"option_id": "option-a", "score": 5},
            {"option_id": "option-b", "score": 4, "extra": "not allowed"},
        ],
    ],
)
def test_ballot_validation_rejects_any_invalid_vote(response: object) -> None:
    with pytest.raises(ScenarioValidationError):
        validate_ballot(
            response,
            membership_id="member-a",
            eligible_option_ids=("option-a", "option-b"),
        )


def test_ballot_validation_accepts_one_score_per_option() -> None:
    ballot = validate_ballot(
        [
            {"option_id": "option-a", "score": 1, "objection": "Too costly"},
            {"option_id": "option-b", "score": 5},
        ],
        membership_id="member-a",
        eligible_option_ids=("option-a", "option-b"),
    )

    assert [(vote.option_id, vote.score) for vote in ballot.votes] == [
        ("option-a", 1),
        ("option-b", 5),
    ]


def test_rank_options_uses_competition_ranks_and_lowest_objections() -> None:
    options = tuple(
        ScenarioOption(
            f"option-{name}", (ScenarioProposal(f"p-{name}", name.upper(), f"author-{name}"),)
        )
        for name in "xyz"
    )
    option_ids = tuple(option.id for option in options)
    ballots = (
        validate_ballot(
            [
                {"option_id": "option-x", "score": 1, "objection": "Cost"},
                {"option_id": "option-y", "score": 2},
                {"option_id": "option-z", "score": 2},
            ],
            membership_id="voter-a",
            eligible_option_ids=option_ids,
        ),
        validate_ballot(
            [
                {"option_id": "option-x", "score": 5, "objection": "Slow"},
                {"option_id": "option-y", "score": 2},
                {"option_id": "option-z", "score": 2, "objection": "Limited"},
            ],
            membership_id="voter-b",
            eligible_option_ids=option_ids,
        ),
        validate_ballot(
            [
                {"option_id": "option-x", "score": 1, "objection": "Complex"},
                {"option_id": "option-y", "score": 3},
                {"option_id": "option-z", "score": 2},
            ],
            membership_id="voter-c",
            eligible_option_ids=option_ids,
        ),
    )
    eligibility = {option.id: ("voter-a", "voter-b", "voter-c") for option in options}
    result = rank_options(options, ballots, eligibility)

    assert [(option.id, option.rank, option.mean) for option in result] == [
        ("option-x", 1, pytest.approx(7 / 3)),
        ("option-y", 1, pytest.approx(7 / 3)),
        ("option-z", 3, 2.0),
    ]
    assert result[0].minimum == 1 and result[0].maximum == 5
    assert result[0].objections == ("Cost", "Complex")
    assert result[2].objections == ("Limited",)


def test_rank_options_handles_unequal_counts_single_scores_and_unscored_options() -> None:
    options = (
        ScenarioOption("option-a", (ScenarioProposal("p-a", "A", "author-a"),)),
        ScenarioOption("option-b", (ScenarioProposal("p-b", "B", "author-b"),)),
        ScenarioOption(
            "option-c",
            (
                ScenarioProposal("p-c1", "C1", "author-c1"),
                ScenarioProposal("p-c2", "C2", "author-c2"),
            ),
        ),
    )
    ballots = (
        validate_ballot(
            [{"option_id": "option-a", "score": 4}, {"option_id": "option-b", "score": 5}],
            membership_id="voter-a",
            eligible_option_ids=("option-a", "option-b"),
        ),
        validate_ballot(
            [{"option_id": "option-a", "score": 4}],
            membership_id="voter-b",
            eligible_option_ids=("option-a",),
        ),
    )
    result = rank_options(
        options,
        ballots,
        {
            "option-a": ("voter-a", "voter-b"),
            "option-b": ("voter-a",),
            "option-c": (),
        },
    )

    assert result[0].id == "option-b" and result[0].mean == 5.0 and result[0].vote_count == 1
    assert result[1].id == "option-a" and result[1].mean == 4.0 and result[1].vote_count == 2
    assert result[2].rank is None
    assert result[2].mean is None and result[2].minimum is None and result[2].maximum is None
    assert result[2].unscored_reason == "no_eligible_voters"


def test_rank_options_rejects_self_votes() -> None:
    option = ScenarioOption("option-a", (ScenarioProposal("p-a", "A", "author-a"),))
    ballot = validate_ballot(
        [{"option_id": "option-a", "score": 5}],
        membership_id="author-a",
        eligible_option_ids=("option-a",),
    )

    with pytest.raises(ValueError, match="ineligible membership"):
        rank_options((option,), (ballot,), {"option-a": ()})
