from aodev_core.domain import AgentConfig, SkillContext
from aodev_server.skill_discovery import discover_skills, resolve_effective_agent
from loguru import logger


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_discovers_flat_nested_metadata_and_source_precedence(tmp_path):
    _write(
        tmp_path / ".claude/skills/guide.md", "---\nname: guide\ndescription: old\n---\nold body"
    )
    _write(
        tmp_path / ".agents/skills/group/nested/SKILL.md",
        "---\nname: guide\ndescription: newer\n---\nnew body",
    )
    _write(tmp_path / ".opencode/skills/brief.md", "just body")
    found = discover_skills(tmp_path, origin="workspace", workspace_id="w")
    by_name = {item.skill.name: item for item in found}
    assert by_name["guide"].skill.description == "newer"
    assert by_name["guide"].skill.body == "new body"
    assert not by_name["guide"].skill.id.startswith(str(tmp_path))
    assert by_name["guide"].origin == "workspace"
    assert by_name["brief"].skill.description == ""
    assert by_name["brief"].skill.body == "just body"


def test_skips_invalid_hidden_deep_and_escaping_symlinks(tmp_path):
    source = tmp_path / ".agents/skills"
    _write(source / "bad.md", "---\nname: [broken\n---\nbody")
    _write(source / "package/SKILL.md", "---\nname: package\n---\nbody")
    _write(source / "package/child/SKILL.md", "---\nname: child\n---\nbody")
    _write(source / ".hidden/hidden.md", "body")
    _write(source / "node_modules/hidden.md", "body")
    _write(source / "too/deep/nested/one/two/three/four/five/SKILL.md", "body")
    outside = tmp_path.parent / "outside.md"
    outside.write_text("outside", encoding="utf-8")
    (source / "escape.md").symlink_to(outside)
    result = discover_skills(tmp_path, origin="project", workspace_id="w", project_id="p")
    assert [item.skill.name for item in result] == ["package"]


def test_logs_each_valid_candidate_once_without_skill_content(tmp_path):
    _write(
        tmp_path / ".claude/skills/guide.md",
        (
            "---\nname: guide\ndescription: private description\n"
            "custom: private frontmatter\n---\nprivate body"
        ),
    )
    _write(
        tmp_path / ".agents/skills/guide.md",
        "---\nname: guide\ndescription: other description\n---\nother body",
    )
    records = []
    sink_id = logger.add(records.append, format="{message}", level="INFO")
    try:
        found = discover_skills(tmp_path, origin="workspace", workspace_id="workspace-1")
    finally:
        logger.remove(sink_id)

    assert len(found) == 1
    assert len(records) == 2
    lines = [str(record).strip() for record in records]
    assert all(len(line.splitlines()) == 1 for line in lines)
    assert "private description" not in "\n".join(lines)
    assert "private body" not in "\n".join(lines)
    assert "private frontmatter" not in "\n".join(lines)
    assert "other description" not in "\n".join(lines)
    assert "other body" not in "\n".join(lines)
    assert all("name='guide'" in line for line in lines)
    assert all("origin='workspace'" in line for line in lines)
    assert all("source='." in line for line in lines)
    assert any(str((tmp_path / ".claude/skills/guide.md").resolve()) in line for line in lines)
    assert any(str((tmp_path / ".agents/skills/guide.md").resolve()) in line for line in lines)
    assert all("id='disk-" in line for line in lines)


def test_explicit_project_context_overrides_workspace_skill(tmp_path):
    workspace = tmp_path / "workspace"
    project = tmp_path / "project"
    _write(
        workspace / ".agents/skills/guide.md",
        "---\nname: guide\ndescription: workspace\n---\nworkspace body",
    )
    _write(
        project / ".agents/skills/guide.md",
        "---\nname: guide\ndescription: project\n---\nproject body",
    )
    agent = AgentConfig(id="agent", name="Agent", skill_names=("guide",))
    resolved = resolve_effective_agent(
        agent, SkillContext("workspace-1", str(workspace), "project-1", str(project))
    )
    assert resolved.skills[0].description == "project"
    assert resolved.skills[0].body == "project body"
    assert resolved.skill_origins == ("project",)


def test_global_only_context_does_not_read_disk_skills(monkeypatch):
    import aodev_server.skill_discovery as discovery

    calls = []

    def no_disk(root, **kwargs):
        calls.append(root)
        assert root is None
        return ()

    monkeypatch.setattr(discovery, "discover_skills", no_disk)
    resolved = resolve_effective_agent(AgentConfig(id="agent", name="Agent"), SkillContext())
    assert resolved.skills == ()
    assert calls == [None, None]
