import re
from pathlib import Path
from uuid import UUID

import pytest
from aodev_core.domain import (
    Agent,
    AgentConfig,
    MemoryContext,
    MemoryPermission,
    Project,
    Session,
    Skill,
    SkillContext,
    ToolMode,
)
from aodev_core.memory import MemoryService
from aodev_core.memory_tools import session_memory_tools
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_core.tools import LoadSkillTool
from aodev_core.user_input import ASK_USER_TOOL_SPEC
from aodev_server import managed_config
from aodev_server.linear import LINEAR_TOOL_NAMES
from aodev_server.skill_discovery import (
    DiskSkillMetadata,
    build_disk_skill_catalog,
    discover_built_in_skills,
    discover_skill_sources,
    discover_skills,
    publish_workspace_catalog_entry,
    resolve_effective_agent,
)
from aodev_store.memory_sqlite import SqliteMemoryStore
from loguru import logger


@pytest.mark.parametrize("suffix", ["", " Use `memory_missing`."], ids=["shipped", "unknown-tool"])
def test_shipped_memory_skill_names_registered_tools(tmp_path, suffix):
    root = Path(managed_config.__file__).with_name("built_in_skills")
    (entry,) = (
        item
        for item in build_disk_skill_catalog(None, built_in_roots=(root,))
        if item.name == "using-memory"
    )
    assert entry.origin == "built-in"
    assert entry.skill_ref == "/!/using-memory"
    (guide,) = (
        candidate.skill
        for candidate in discover_built_in_skills((root,))
        if candidate.skill.id == entry.id
    )
    assert guide.description and guide.body.strip()

    registry = session_memory_tools(
        tuple(MemoryPermission),
        MemoryService(SqliteMemoryStore(tmp_path / "memory.db")),
        Session("session"),
        MemoryContext(),
        ToolMode.client,
    )
    prose = f"{guide.description}\n{guide.body}{suffix}"
    mentioned = {
        match.group(1) or match.group(0)
        for match in re.finditer(r"\bmemory_\w+\b|`([a-z]+(?:_[a-z]+)+)`", prose)
    }
    assert mentioned
    known = {spec.name for spec in registry.specs()}
    assert mentioned - known == ({"memory_missing"} if suffix else set())


@pytest.mark.parametrize(
    "unknown_name", [None, "ask_user_missing"], ids=["shipped", "unknown-tool"]
)
def test_shipped_asking_the_user_skill_names_registered_tools(unknown_name):
    root = Path(managed_config.__file__).with_name("built_in_skills")
    (entry,) = (
        item
        for item in build_disk_skill_catalog(None, built_in_roots=(root,))
        if item.skill_ref == "/!/asking-the-user"
    )
    assert entry.origin == "built-in"
    (guide,) = (
        candidate.skill
        for candidate in discover_built_in_skills((root,))
        if candidate.skill.id == entry.id
    )
    assert guide.description and guide.body.strip()

    prose = f"{guide.description}\n{guide.body}"
    if unknown_name:
        prose += f"\nUse `{unknown_name}`."
    mentioned = set(re.findall(r"`([a-zA-Z_][a-zA-Z0-9_-]*)`", prose))
    assert "ask_user" in mentioned
    known = {ASK_USER_TOOL_SPEC.name, LoadSkillTool.spec.name}
    assert mentioned - known == ({unknown_name} if unknown_name else set())


def test_shipped_using_linear_skill_names_registered_tools():
    root = Path(managed_config.__file__).with_name("built_in_skills")
    (entry,) = (
        item
        for item in build_disk_skill_catalog(None, built_in_roots=(root,))
        if item.skill_ref == "/!/using-linear"
    )
    assert entry.origin == "built-in"
    (guide,) = (
        candidate.skill
        for candidate in discover_built_in_skills((root,))
        if candidate.skill.id == entry.id
    )
    assert guide.description.startswith("Load when ")
    assert guide.body.strip()

    mentioned = set(re.findall(r"`([a-z][a-z0-9_]*)`", f"{guide.description}\n{guide.body}"))
    assert LINEAR_TOOL_NAMES <= mentioned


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
    for line in lines:
        logged_id = line.split("id='", 1)[1].split("'", 1)[0]
        assert UUID(logged_id).hex == logged_id


def test_catalog_keeps_shadowed_candidates_and_reports_each_source(tmp_path):
    _write(tmp_path / ".claude/skills/guide.md", "---\nname: guide\ndescription: first\n---\none")
    _write(
        tmp_path / ".agents/skills/group/SKILL.md",
        "---\nname: guide\ndescription: second\n---\ntwo",
    )
    (tmp_path / ".opencode/skills").mkdir(parents=True)
    result = discover_skill_sources(tmp_path, origin="workspace", summarize=True)
    assert [item.name for item in result.catalog] == ["guide", "guide"]
    assert result.catalog[0].source_layout == "flat"
    assert result.catalog[1].source_layout == "package"
    assert all(item.file_path and not Path(item.file_path).is_absolute() for item in result.catalog)
    assert [item.outcome for item in result.summaries] == ["populated", "populated", "empty"]
    assert [item.candidates for item in result.summaries] == [1, 1, 0]
    assert all(str(tmp_path.resolve()) == item.root for item in result.summaries)


def test_catalog_reports_missing_configured_root(tmp_path):
    records = []
    sink_id = logger.add(records.append, format="{message}", level="WARNING")
    try:
        missing = tmp_path / "missing"
        result = discover_skill_sources(missing, origin="project", summarize=True)
    finally:
        logger.remove(sink_id)
    assert result.catalog == ()
    assert [item.outcome for item in result.summaries] == ["missing"] * 3
    assert any(str(missing) in str(record) and "reason=" in str(record) for record in records)


def test_catalog_reports_rejected_source_that_escapes_root(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    (outside / ".agents/skills").mkdir(parents=True)
    (tmp_path / ".agents").symlink_to(outside / ".agents")
    result = discover_skill_sources(tmp_path, origin="project", summarize=True)
    assert result.catalog == ()
    assert result.summaries[1].outcome == "rejected"


def test_built_in_catalog_keeps_layouts_and_stable_refs_without_scope(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    _write(first / ".claude/skills/guide.md", '---\nname: "Review / naïve~%"\n---\nold body')
    _write(second / ".agents/skills/guide/SKILL.md", '---\nname: "Review / naïve~%"\n---\nnew body')
    alias = tmp_path / "alias"
    alias.symlink_to(first, target_is_directory=True)

    entries = build_disk_skill_catalog(first, built_in_roots=(first, alias, second))
    built_in = [entry for entry in entries if entry.origin == "built-in"]
    assert len(built_in) == 2
    assert {entry.source_layout for entry in built_in} == {"flat", "package"}
    assert {entry.skill_ref for entry in built_in} == {"/!/Review%20%2F%20na%C3%AFve%7E%25"}
    assert all(entry.scope_id is None and entry.scope_label == "Built-in" for entry in built_in)
    assert {entry.file_path for entry in built_in} == {"guide.md", "guide/SKILL.md"}
    assert len({entry.id for entry in entries}) == 3


def test_built_in_root_order_uses_first_valid_definition(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    missing = tmp_path / "missing"
    rejected = tmp_path / "rejected"
    _write(first / ".claude/skills/guide.md", "first fallback")
    _write(first / ".agents/skills/guide/SKILL.md", "first preferred")
    _write(second / ".agents/skills/guide.md", "second")
    rejected.mkdir()
    (rejected / ".agents").symlink_to(second / ".agents", target_is_directory=True)

    (winner,) = discover_built_in_skills((missing, rejected, first, second))
    assert (winner.skill.body, winner.origin) == ("first preferred", "built-in")
    assert winner.workspace_id is None and winner.project_id is None
    (reversed_winner,) = discover_built_in_skills((second, first))
    assert reversed_winner.skill.body == "second"

    entries = build_disk_skill_catalog(None, built_in_roots=(missing, rejected, second))
    assert [entry.name for entry in entries] == ["guide"]


def test_built_in_discovery_logs_origin_and_outcome_without_content(tmp_path):
    file = tmp_path / ".agents/skills/guide.md"
    _write(file, "---\nname: guide\ndescription: private description\n---\nprivate body")
    records = []
    sink = logger.add(records.append, format="{message}", level="INFO")
    try:
        result = discover_skill_sources(tmp_path, origin="built-in", summarize=True)
    finally:
        logger.remove(sink)

    assert [summary.outcome for summary in result.summaries] == ["missing", "populated", "missing"]
    messages = [str(record).strip() for record in records]
    candidates = [message for message in messages if message.startswith("Disk Skill discovered")]
    assert len(candidates) == 1
    assert str(file.resolve()) in candidates[0] and "origin='built-in'" in candidates[0]
    assert all(
        "private description" not in message and "private body" not in message
        for message in messages
    )


def test_installed_workspace_provenance_and_catalog_publication(tmp_path):
    package = tmp_path / ".agents/skills/imported/SKILL.md"
    _write(package, "---\nname: Imported\ndescription: Use\n---\nbody")
    _write(
        package.parent / ".aodev-skill-install.json",
        '{"source_url":"https://github.com/example/skills","commit":"' + "a" * 40 + '"}',
    )
    discovered = discover_skill_sources(tmp_path, origin="workspace")
    assert UUID(discovered.catalog[0].id).hex == discovered.catalog[0].id
    assert discovered.candidates[0].skill.provenance is not None
    assert discovered.catalog[0].provenance == discovered.candidates[0].skill.provenance

    stale = discovered.catalog[0]
    unrelated = DiskSkillMetadata(
        "disk-unrelated", "Other", "Use", "workspace", "scope", "root", "flat", "other.md"
    )
    published = publish_workspace_catalog_entry(
        (stale, unrelated),
        workspace_root=tmp_path,
        workspace_id="workspace-1",
        source=".agents/skills",
        package_path=package.parent,
        replaced_id=stale.id,
    )
    assert unrelated in published
    assert len([item for item in published if item.name == "Imported"]) == 1
    imported = next(item for item in published if item.name == "Imported")
    assert UUID(imported.id).hex == imported.id
    assert imported.skill_ref == "/workspace-1/Imported"
    assert imported.provenance is not None


def test_discovered_ids_are_stable_and_scope_specific(tmp_path):
    _write(
        tmp_path / ".agents/skills/guide.md",
        "---\nname: guide\ndescription: Guide\n---\nBody",
    )
    first = discover_skill_sources(
        tmp_path, origin="project", workspace_id="workspace", project_id="project-a"
    ).catalog[0]
    repeated = discover_skill_sources(
        tmp_path, origin="project", workspace_id="workspace", project_id="project-a"
    ).catalog[0]
    other_scope = discover_skill_sources(
        tmp_path, origin="project", workspace_id="workspace", project_id="project-b"
    ).catalog[0]

    assert first.id == repeated.id
    assert first.id != other_scope.id
    assert UUID(first.id).hex == first.id
    assert UUID(other_scope.id).hex == other_scope.id


def test_catalog_reports_partial_traversal_and_counts_valid_candidates(tmp_path, monkeypatch):
    import os

    import aodev_server.skill_discovery as discovery

    _write(tmp_path / ".claude/skills/guide.md", "guide body")
    walk = os.walk

    def partial_walk(top, *, followlinks, onerror):
        def iterator():
            yield from walk(top, followlinks=followlinks, onerror=onerror)
            if str(top).endswith(".claude/skills"):
                onerror(PermissionError("private filesystem detail"))

        return iterator()

    monkeypatch.setattr(discovery.os, "walk", partial_walk)
    result = discover_skill_sources(tmp_path, origin="workspace", summarize=True)
    assert result.summaries[0].outcome == "partial"
    assert result.summaries[0].candidates == 1
    assert "private filesystem detail" not in result.summaries[0].location


def test_startup_catalog_deduplicates_roots_and_is_a_snapshot(tmp_path):
    root = tmp_path / "workspace"
    skill = root / ".agents/skills/guide.md"
    _write(skill, "---\nname: guide\ndescription: before\n---\nprivate body")
    first = build_disk_skill_catalog(root, workspace_roots=(root / ".",))
    assert len(first) == 1
    assert first[0].description == "before"
    assert not hasattr(first[0], "body")
    agent = AgentConfig(id="agent", name="Agent", skill_names=("guide",))
    context = SkillContext("workspace-1", str(root))
    assert resolve_effective_agent(agent, context).skills[0].body == "private body"
    skill.write_text("---\nname: guide\ndescription: after\n---\nchanged", encoding="utf-8")
    assert first[0].description == "before"
    assert resolve_effective_agent(agent, context).skills[0].body == "changed"
    second = build_disk_skill_catalog(root)
    assert second[0].description == "after"


def test_explicit_project_context_overrides_workspace_skill(tmp_path):
    workspace = tmp_path / "workspace"
    project = workspace / "project"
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


def test_built_in_attachment_resolves_live_without_workspace_and_after_local_overrides(tmp_path):
    root = tmp_path / "application"
    built_in_file = root / ".agents/skills/guide.md"
    _write(built_in_file, "---\nname: guide\ndescription: built in\n---\nbuilt in body")
    built_in_ref = SkillRef("guide", built_in=True)
    agent = AgentConfig(
        id="agent",
        name="Agent",
        skill_attachments=(SkillAttachment(ref=built_in_ref),),
    )
    no_workspace = resolve_effective_agent(agent, SkillContext(), (root,))
    assert no_workspace.skills[0].body == "built in body"
    assert no_workspace.skill_origins == ("built-in",)

    workspace = tmp_path / "workspace"
    _write(workspace / ".agents/skills/guide.md", "workspace body")
    agent = AgentConfig(
        id="agent",
        name="Agent",
        skill_attachments=(
            SkillAttachment(ref=built_in_ref),
            SkillAttachment(ref=SkillRef("guide", "w")),
        ),
    )
    local = resolve_effective_agent(agent, SkillContext("w", str(workspace)), (root,))
    assert local.skills[0].body == "workspace body"
    built_in_file.write_text(
        "---\nname: guide\ndescription: revised\n---\nrevised body", encoding="utf-8"
    )
    updated = resolve_effective_agent(
        AgentConfig(
            id="agent",
            name="Agent",
            skill_attachments=(SkillAttachment(ref=built_in_ref),),
        ),
        SkillContext(),
        (root,),
    )
    assert updated.skills[0].body == "revised body"


def test_catalog_refs_resolve_live_in_the_selected_workspace_and_project(tmp_path):
    workspace = tmp_path / "workspace"
    nested_workspace = workspace / "nested-workspace"
    project = nested_workspace / "project"
    orphan = tmp_path / "orphan"
    project_file = project / ".agents/skills/guide.md"
    _write(project_file, "project")
    _write(nested_workspace / ".agents/skills/guide.md", "workspace")
    _write(nested_workspace / ".claude/skills/guide.md", "earlier layout")
    _write(orphan / ".agents/skills/guide.md", "orphan")
    catalog = build_disk_skill_catalog(
        workspace, workspace_roots=(nested_workspace,), project_roots=(project, orphan)
    )
    workspace_entries = [item for item in catalog if item.origin == "workspace"]
    workspace_ref = workspace_entries[0].skill_ref
    assert {item.skill_ref for item in workspace_entries} == {workspace_ref}
    assert workspace_ref is not None
    project_entry = next(item for item in catalog if item.scope_label == "project")
    assert project_entry.skill_ref is not None
    assert next(item for item in catalog if item.scope_label == "orphan").skill_ref is None
    parsed = SkillRef.parse(project_entry.skill_ref)
    assert parsed.workspace_id == SkillRef.parse(workspace_ref).workspace_id
    assert parsed.project_id == project_entry.scope_id
    context = SkillContext(
        parsed.workspace_id, str(nested_workspace), parsed.project_id, str(project)
    )
    sibling = SkillContext(parsed.workspace_id, str(nested_workspace), "sibling", str(project))

    managed = Skill("managed", "guide", "Use", "managed")
    global_attachment = SkillAttachment(managed_id=managed.id)
    explicit = Agent("agent", "Agent").with_skill_attachments((global_attachment,))
    pinned = explicit.snapshot(skills=(managed,))
    assert resolve_effective_agent(pinned, context).skills == (managed,)

    attachments = (
        global_attachment,
        SkillAttachment(ref=SkillRef.parse(workspace_ref)),
        SkillAttachment(ref=parsed),
    )
    agent = explicit.with_skill_attachments(attachments).snapshot(skills=(managed,))
    assert resolve_effective_agent(agent, context).skills[0].body == "project"
    assert resolve_effective_agent(agent, sibling).skills[0].body == "workspace"
    project_file.unlink()
    assert resolve_effective_agent(agent, context).skills[0].body == "workspace"
    _write(project_file, "restored project")
    assert resolve_effective_agent(agent, context).skills[0].body == "restored project"

    explicit_context = SkillContext(
        "explicit-workspace", str(nested_workspace), "explicit-project", str(project)
    )
    explicit_catalog = build_disk_skill_catalog(
        nested_workspace, project_roots=(project,), context=explicit_context
    )
    explicit_project = next(item for item in explicit_catalog if item.origin == "project")
    assert explicit_project.skill_ref == "/explicit-workspace/explicit-project/guide"


def test_catalog_includes_stored_projects_with_owner_and_legacy_alias(tmp_path, monkeypatch):
    import aodev_server.skill_discovery as discovery
    from aodev_core.skill_refs import SkillRef

    workspace = tmp_path / "workspace"
    project = workspace / "nested" / "project"
    skill = project / ".agents/skills/local.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: local\ndescription: Local\n---\nBody", encoding="utf-8")
    scanned = []
    original = discovery.discover_skill_sources

    def counted(root, **kwargs):
        scanned.append((root.resolve(), kwargs["origin"]))
        return original(root, **kwargs)

    monkeypatch.setattr(discovery, "discover_skill_sources", counted)
    catalog = build_disk_skill_catalog(
        workspace,
        project_roots=(project,),
        stored_projects=(
            Project("project-id", "workspace-id", "Project", str(project), "legacy-id"),
        ),
        workspace_roots_by_id={"workspace-id": workspace},
    )
    refs = {item.skill_ref for item in catalog}
    assert str(SkillRef("local", "workspace-id", "project-id")) in refs
    assert str(SkillRef("local", "workspace-id", "legacy-id")) in refs
    assert sum(item.origin == "project" for item in catalog) == 3
    assert scanned.count((project.resolve(), "project")) == 1


def test_shipped_using_blender_skill_teaches_verified_artifacts():
    root = Path(managed_config.__file__).with_name("built_in_skills")
    (entry,) = (
        item
        for item in build_disk_skill_catalog(None, built_in_roots=(root,))
        if item.skill_ref == "/!/using-blender"
    )
    assert entry.origin == "built-in"
    (skill,) = (
        item.skill for item in discover_built_in_skills((root,)) if item.skill.id == entry.id
    )
    for feature in (
        "execute_blender_code",
        "execute_blender_code_for_cli",
        "get_blendfile_summary_path_info",
        "Start MCP Bridge",
        "--background --online-mode --command blender_mcp",
        "BLENDER_PATH",
        "authorized shell",
        "330 seconds",
        "300 seconds",
        "120 for the installed CLI",
        "inspect the scene and output path before deciding whether to retry",
        "truncated icosahedron",
        "60 vertices",
        "90 edges",
        "32 faces",
        "12 pentagons",
        "20 hexagons",
        "1280 triangles",
        "evaluated mesh",
        "1e-5 * max_length",
        "save_as_mainfile",
        "Reopen the requested file",
        "checks you could not run",
    ):
        assert feature in " ".join(skill.body.split())
    (inspection,) = re.findall(r"```python\n(.*?)\n```", skill.body, flags=re.DOTALL)
    compile(inspection, "using-blender inspection", "exec")
