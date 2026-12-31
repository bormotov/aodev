import pytest
from aodev_core.authors import builtin_tool_author, tool_author_id
from aodev_core.domain import Skill, ToolCall
from aodev_core.errors import ToolArgumentError, ToolNotFound
from aodev_core.protocols import ToolRegistry as ToolRegistryProtocol
from aodev_core.tools import LoadSkillTool, StubTool, ToolRegistry


def test_load_skill_labels_an_attached_skill_by_name() -> None:
    skill = Skill("skill-1", "python", "When editing Python", "instructions")
    tool = LoadSkillTool((skill,))

    assert (
        tool.call_label(ToolCall(id="call-1", name="load_skill", arguments={"skill_id": "skill-1"}))
        == "python"
    )
    assert (
        tool.call_label(ToolCall(id="call-2", name="load_skill", arguments={"skill_id": "missing"}))
        is None
    )
    assert (
        tool.call_label(ToolCall(id="call-3", name="load_skill", arguments={"skill_id": 1})) is None
    )


async def test_load_skill_accepts_attached_names_and_builtin_refs_only() -> None:
    skill = Skill("disk-id", "understanding-aodev", "Guide", "instructions")
    tool = LoadSkillTool((skill,), ("built-in",))
    for value in ("disk-id", "understanding-aodev", "/!/understanding-aodev"):
        call = ToolCall(id="call", name="load_skill", arguments={"skill_id": value})
        assert tool.call_label(call) == skill.name
        result = await tool.invoke(call)
        assert result.content == "instructions"
        assert result.loaded_skill_id == skill.id
    with pytest.raises(ToolArgumentError):
        await tool.invoke(
            ToolCall(id="call", name="load_skill", arguments={"skill_id": "/!/other"})
        )


async def test_load_skill_requires_id_for_ambiguous_names() -> None:
    tool = LoadSkillTool((Skill("a", "same", "", "first"), Skill("b", "same", "", "second")))
    with pytest.raises(ToolArgumentError):
        await tool.invoke(ToolCall(id="call", name="load_skill", arguments={"skill_id": "same"}))
    result = await tool.invoke(ToolCall(id="call", name="load_skill", arguments={"skill_id": "b"}))
    assert result.content == "second"


async def test_stub_tool_reports_its_name_and_arguments() -> None:
    tool = StubTool("echo")
    result = await tool.invoke(ToolCall(id="call-1", name="echo", arguments={"raw": "hello"}))
    assert result.tool_call_id == "call-1"
    assert "echo" in result.content
    assert "hello" in result.content


def test_registry_resolves_and_lists_tools() -> None:
    echo = StubTool("echo")
    registry = ToolRegistry([echo])
    assert registry.get("echo") is echo
    assert registry.specs() == (echo.spec,)
    assert isinstance(registry, ToolRegistryProtocol)


def test_registry_reports_unknown_tools() -> None:
    with pytest.raises(ToolNotFound):
        ToolRegistry().get("missing")


def test_builtin_registration_matches_the_migration_identity() -> None:
    """Built-in registrations and the SQLite backfill share one constructor."""

    registry = ToolRegistry([StubTool("echo")])
    assert registry.author_for("echo") == builtin_tool_author("echo")
    assert registry.author_for("echo").kind == "tool"


def test_same_name_from_two_sources_resolves_to_distinct_identities() -> None:
    builtin = ToolRegistry([StubTool("echo")])
    in_process = ToolRegistry([StubTool("echo")], source_type="in-process", source_instance="test")

    assert builtin.author_for("echo") != in_process.author_for("echo")
    assert builtin.author_for("echo") == builtin_tool_author("echo")


def test_agent_backed_registration_uses_the_agent_id_not_the_alias() -> None:
    alias = StubTool("do-anything")
    registry = ToolRegistry([alias], source_type="agent", producer_key="agent-9")

    # The identity is encoded from the agent's stable id, not the advertised name.
    assert registry.author_for("do-anything").id == tool_author_id("agent", "", "agent-9")
    assert registry.author_for("do-anything").kind == "tool"


def test_author_for_unknown_tool_raises() -> None:
    with pytest.raises(ToolNotFound):
        ToolRegistry([StubTool("echo")]).author_for("missing")


async def test_registry_fixes_the_identity_bound_to_a_result() -> None:
    """The entry resolves the producer; the caller binds it to the outcome."""

    registry = ToolRegistry([StubTool("echo")])

    result = await registry.get("echo").invoke(ToolCall(id="call-1", name="echo"))

    assert result.tool_call_id == "call-1"
    assert registry.author_for("echo") == builtin_tool_author("echo")
    assert registry.author_for("echo").kind == "tool"
