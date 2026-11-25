import pytest
from aodev_core.authors import tool_author_id
from aodev_core.domain import Agent, AgentConfig, Skill
from aodev_core.integrations import (
    IntegrationContribution,
    IntegrationTool,
    compose_integrations,
)
from aodev_core.tools import StubTool, ToolRegistry


def test_agent_preserves_integration_order_in_snapshot():
    agent = Agent("agent", "Agent", integration_ids=("second", "first"))
    assert Agent.from_snapshot(agent.snapshot()).integration_ids == agent.integration_ids
    with pytest.raises(ValueError, match="unique"):
        Agent("agent", "Agent", integration_ids=("same", "same"))


def test_integrations_extend_tools_and_deduplicate_skills():
    direct = Skill("direct", "Research", "Direct", "Direct instructions")
    agent = AgentConfig("agent", "Agent", skills=(direct,), skill_origins=("project",))
    conflicting = Skill("other", "Research", "Other", "Other instructions")
    first = Skill("first", "Reading", "First", "First instructions")
    second = Skill("second", "Reading", "Second", "Second instructions")
    builtin = StubTool("builtin")
    tool = StubTool("public_alias")
    base = ToolRegistry((builtin,))
    resolved, tools = compose_integrations(
        agent,
        base,
        (
            IntegrationContribution("a", (IntegrationTool("stable_operation", tool),), conflicting),
            IntegrationContribution("b", (), first),
            IntegrationContribution("c", (), second),
        ),
    )
    assert resolved.skills == (direct, first)
    assert resolved.skill_origins == ("project", "global")
    assert tools.get("builtin") is builtin
    assert tools.author_for("builtin") == base.author_for("builtin")
    assert tools.get("public_alias") is tool
    assert tools.author_for("public_alias").id == tool_author_id(
        "integration", "a", "stable_operation"
    )
    assert [spec.name for spec in tools.specs()] == ["builtin", "public_alias"]


@pytest.mark.parametrize("name", ["builtin", "load_skill", "external"])
def test_repeat_tool_name_is_rejected(name):
    agent = AgentConfig("agent", "Agent")
    base = ToolRegistry((StubTool("builtin"),))
    with pytest.raises(ValueError, match="duplicate integration tool name"):
        compose_integrations(
            agent,
            base,
            (
                IntegrationContribution("a", (IntegrationTool("run", StubTool("external")),)),
                IntegrationContribution("b", (IntegrationTool("run", StubTool(name)),)),
            ),
        )
