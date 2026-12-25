from aodev_core.domain import SessionParticipant, TextPart
from aodev_core.mentions import (
    has_user_mention,
    mention_eligible,
    mention_name_is_valid,
    resolve_agent_mentions,
)


def roster(*names: str) -> tuple[SessionParticipant, ...]:
    return tuple(
        SessionParticipant(f"member-{index}", "agent", f"agent-{index}", display_name=name)
        for index, name in enumerate(names)
    )


def test_mention_name_rules_reserve_special_names_and_accept_unicode() -> None:
    assert mention_name_is_valid("Аня")
    assert mention_name_is_valid("Dev_2-B")
    assert mention_name_is_valid("e\u0301")
    assert not mention_name_is_valid("Lead Reviewer")
    assert not mention_name_is_valid(" User ")
    assert not mention_name_is_valid("ALL")
    assert not mention_name_is_valid("_name")
    assert not mention_eligible(roster("Only"))
    assert mention_eligible(roster("Аня", "Dev_2-B"))


def test_resolver_folds_unicode_and_obeys_punctuation_and_email_boundaries() -> None:
    participants = roster("Sam", "Straße")
    resolved = resolve_agent_mentions(
        (TextPart("a@Sam.org (@SAM), @StraSSe! @Unknown"),), participants
    )
    assert resolved.participant_ids == ("member-0", "member-1")


def test_mentions_repeat_all_user_and_parts_are_independent() -> None:
    participants = roster("Jo", "Sam", "Alex")
    resolved = resolve_agent_mentions(
        (TextPart("@Jo @Missing"), TextPart("@Sam @Jo")), participants
    )
    assert resolved.participant_ids == ("member-0", "member-1")
    everyone = resolve_agent_mentions((TextPart("@Jo @ALL @user"),), participants)
    assert everyone.participant_ids == ("member-0", "member-1", "member-2")
    assert everyone.all_agents
    assert resolve_agent_mentions((TextPart("@user"),), participants).participant_ids == ()


def test_user_attention_is_only_a_whole_visible_text_mention() -> None:
    assert has_user_mention((TextPart("@Jo, @user please decide"),))
    assert not has_user_mention((TextPart("a@user.org"),))
    assert not has_user_mention((TextPart("@@user"),))
    assert not has_user_mention((TextPart("@userish"),))
