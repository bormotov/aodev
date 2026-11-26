import pytest
from aodev_core.domain import Agent, Skill, SkillContext
from aodev_core.skill_context import (
    SkillCandidate,
    agent_can_attach_candidate,
    agent_can_use_context,
    resolve_attached_skills,
)
from aodev_core.skill_refs import SkillAttachment, SkillRef


def test_context_supports_global_only_and_project_without_directory():
    assert SkillContext() == SkillContext(None, None, None, None)
    assert SkillContext("w", "/workspace")
    assert SkillContext("w", "/workspace", "p").project_root is None
    with pytest.raises(ValueError):
        SkillContext(project_id="p", project_root="/project")
    with pytest.raises(ValueError):
        SkillContext("w", "/workspace", project_root="/project")


def test_workspace_identity_limits_bound_agent():
    agent = Agent("a", "Agent", workspace_id="w1")
    assert agent_can_use_context(agent, SkillContext("w1", "/one"))
    assert not agent_can_use_context(agent, SkillContext("w2", "/two"))
    assert agent_can_use_context(Agent("global", "Global"), SkillContext("w2", "/two"))


def test_attachment_visibility_allows_global_agent_any_workspace():
    local = SkillCandidate(Skill("local", "local", "", ""), "project", "w1", "p")
    other = SkillCandidate(Skill("other", "other", "", ""), "project", "w2", "p")
    global_skill = SkillCandidate(Skill("global", "global", "", ""), "global")
    assert agent_can_attach_candidate(Agent("a", "A", workspace_id="w1"), local)
    assert not agent_can_attach_candidate(Agent("a", "A", workspace_id="w1"), other)
    assert agent_can_attach_candidate(Agent("global", "G"), other)
    assert agent_can_attach_candidate(Agent("a", "A", workspace_id="w1"), global_skill)


def test_resolves_attached_names_by_locality_and_skips_unattached_and_invisible():
    ctx = SkillContext("w", "/workspace", "p", "/project")
    candidates = (
        SkillCandidate(Skill("global", " guide ", "global", "g"), "global"),
        SkillCandidate(Skill("workspace", "guide", "workspace", "w"), "workspace", "w"),
        SkillCandidate(Skill("project", "guide", "project", "p"), "project", "w", "p"),
        SkillCandidate(Skill("sibling", "other", "sibling", "s"), "project", "w", "sibling"),
        SkillCandidate(Skill("foreign", "foreign", "foreign", "f"), "workspace", "elsewhere"),
    )
    result = resolve_attached_skills(
        Agent("a", "A", skill_names=(" guide ", "missing")), ctx, candidates
    )
    assert [(item.skill.id, item.skill.description, item.origin) for item in result] == [
        ("project", "project", "project")
    ]


def test_workspace_fallback_and_deterministic_duplicate_choice():
    ctx = SkillContext("w", "/workspace")
    candidates = (
        SkillCandidate(Skill("z", "guide", "z", "z"), "global"),
        SkillCandidate(Skill("a", "guide", "a", "a"), "global"),
        SkillCandidate(Skill("workspace", "guide", "workspace", "w"), "workspace", "w"),
    )
    result = resolve_attached_skills(Agent("a", "A", skill_names=("guide",)), ctx, candidates)
    assert [(item.skill.id, item.origin) for item in result] == [("workspace", "workspace")]
    global_only = resolve_attached_skills(
        Agent("a", "A", workspace_id="other", skill_names=("guide",)),
        ctx,
        candidates[:2],
    )
    assert global_only[0].skill.id == "a"


def test_legacy_project_alias_is_active_only_in_its_linked_project():
    context = SkillContext("workspace", "/workspace", "project-a", "/workspace/a", "legacy")
    candidate = SkillCandidate(Skill("local", "guide", "", ""), "project", "workspace", "legacy")
    agent = Agent(
        "agent",
        "Agent",
        skill_attachments=(SkillAttachment(ref=SkillRef("guide", "workspace", "legacy")),),
    )
    assert [item.skill.id for item in resolve_attached_skills(agent, context, (candidate,))] == [
        "local"
    ]
    sibling = SkillContext("workspace", "/workspace", "project-b", "/workspace/b")
    assert resolve_attached_skills(agent, sibling, (candidate,)) == ()
    projectless = SkillContext("workspace", "/workspace")
    assert resolve_attached_skills(agent, projectless, (candidate,)) == ()


def test_builtin_attachment_is_available_without_workspace_and_loses_to_local_scope():
    built_in = SkillCandidate(Skill("builtin", "guide", "built-in", "built-in"), "built-in")
    workspace = SkillCandidate(
        Skill("workspace", "guide", "workspace", "workspace"), "workspace", "w"
    )
    agent = Agent(
        "agent",
        "Agent",
        skill_attachments=(SkillAttachment(ref=SkillRef("guide", built_in=True)),),
    )
    assert [
        (item.skill.id, item.origin)
        for item in resolve_attached_skills(agent, SkillContext(), (built_in,))
    ] == [("builtin", "built-in")]
    local_agent = agent.with_skill_attachments(
        (*agent.ordered_skill_attachments, SkillAttachment(ref=SkillRef("guide", "w")))
    )
    assert [
        (item.skill.id, item.origin)
        for item in resolve_attached_skills(
            local_agent, SkillContext("w", "/workspace"), (built_in, workspace)
        )
    ] == [("workspace", "workspace")]
