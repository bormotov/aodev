"""Name eligibility and whole-token recognition for group chat mentions."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from aodev_core.domain import ContentPart, SessionParticipant, TextPart


def _name_character(character: str) -> bool:
    category = unicodedata.category(character)
    return category[0] in {"L", "M"} or category == "Nd" or character in "_-"


def mention_name_is_valid(name: str) -> bool:
    """Return whether a trimmed participant name can be typed after ``@``."""
    if not isinstance(name, str) or not name or not name.strip() or name != name.strip():
        return False
    if not 1 <= len(name) <= 64 or not (
        unicodedata.category(name[0])[0] == "L" or unicodedata.category(name[0]) == "Nd"
    ):
        return False
    if not all(_name_character(character) for character in name):
        return False
    return name.casefold() not in {"user", "all"}


def mention_eligible(participants: Sequence[SessionParticipant]) -> bool:
    """Return whether a roster can enable group mentions."""
    agents = tuple(item for item in participants if item.kind == "agent")
    if len(agents) < 2:
        return False
    names = [item.display_name for item in agents]
    return all(name is not None and mention_name_is_valid(name) for name in names) and len(
        {name.casefold() for name in names if name is not None}
    ) == len(names)


def _mention_matches(text: str, names: dict[str, str]) -> Iterable[str]:
    index = 0
    while index < len(text):
        if text[index] != "@" or (
            index and (_name_character(text[index - 1]) or text[index - 1] == "@")
        ):
            index += 1
            continue
        end = index + 1
        while end < len(text) and _name_character(text[end]):
            end += 1
        token = text[index + 1 : end]
        if token:
            matched = names.get(token.casefold())
            if matched is not None:
                yield matched
        index = max(end, index + 1)


@dataclass(frozen=True, slots=True)
class MentionResolution:
    """Recognized agent targets and whether @all appeared in visible text."""

    participant_ids: tuple[str, ...]
    all_agents: bool = False


def resolve_agent_mentions(
    parts: Sequence[ContentPart], participants: Sequence[SessionParticipant]
) -> MentionResolution:
    """Resolve recognized names independently in each text part, in roster order."""
    agents = tuple(item for item in participants if item.kind == "agent")
    names = {
        item.display_name.casefold(): item.id for item in agents if item.display_name is not None
    }
    named: set[str] = set()
    all_agents = False
    for part in parts:
        if not isinstance(part, TextPart):
            continue
        for token in _mention_matches(part.text, names | {"all": "all", "user": "user"}):
            if token == "all":
                all_agents = True
            elif token != "user":
                named.add(token)
    if all_agents:
        return MentionResolution(tuple(item.id for item in agents), True)
    return MentionResolution(tuple(item.id for item in agents if item.id in named))


def has_user_mention(parts: Sequence[ContentPart]) -> bool:
    """Return whether visible text parts contain a whole-token @user mention."""
    return any(
        token == "user"
        for part in parts
        if isinstance(part, TextPart)
        for token in _mention_matches(part.text, {"user": "user"})
    )


def recognized_mention_names(
    text: str, participants: Sequence[SessionParticipant]
) -> tuple[str, ...]:
    """Return recognized agent display names in text order for safe rendering."""
    by_id = {item.id: item.display_name for item in participants if item.kind == "agent"}
    resolution = resolve_agent_mentions((TextPart(text),), participants)
    return tuple(by_id[item] for item in resolution.participant_ids if by_id[item] is not None)
