import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aodev_core.domain import AgentConfig, SkillContext
from aodev_core.skill_refs import SkillAttachment, SkillRef
from aodev_server.skill_discovery import resolve_effective_agent
from aodev_server.skill_installation.bundle import BundleFile, SkillBundle
from aodev_server.skill_installation.previews import (
    DestinationChanged,
    InstallPreview,
    InstallTarget,
)
from aodev_server.skill_installation.workspace_destination import (
    WorkspaceSkillDestination,
    recover_workspace_publications,
)


def _bundle(commit: str, *, name: str = "Guide", extra: tuple[BundleFile, ...] = ()) -> SkillBundle:
    return SkillBundle(
        "https://github.com/example/skills",
        commit * 40,
        name,
        "A guide",
        "# Instructions\n",
        extra,
        (),
    )


def _preview(destination: WorkspaceSkillDestination, bundle: SkillBundle, review) -> InstallPreview:
    return InstallPreview(
        "preview", datetime.now(UTC), InstallTarget("workspace-1"), bundle, review
    )


@pytest.mark.asyncio
async def test_workspace_install_create_and_replace_package_preserves_unrelated_files(
    tmp_path: Path,
):
    root = tmp_path / "workspace"
    root.mkdir()
    destination = WorkspaceSkillDestination(root, "workspace-1")
    first_bundle = _bundle("a", extra=(BundleFile("docs/guide.md", b"first"),))
    first_review = await destination.review(first_bundle)
    assert first_review.action == "create"
    created = await destination.publish(_preview(destination, first_bundle, first_review), "create")
    assert (created.path / "docs/guide.md").read_text() == "first"
    (root / ".agents/skills/unrelated").mkdir()
    (root / ".agents/skills/unrelated/SKILL.md").write_text(
        "---\nname: Other\ndescription: Other\n---\nkeep"
    )

    replacement = _bundle("b", extra=(BundleFile("docs/new.txt", b"second"),))
    review = await destination.review(replacement)
    assert review.action == "replace"
    assert any(path.endswith("docs/guide.md") for path in review.affected_paths)
    assert any(path.endswith("docs/new.txt") for path in review.files_to_write)
    result = await destination.publish(_preview(destination, replacement, review), "replace")
    assert (result.path / "docs/new.txt").read_text() == "second"
    assert not (result.path / "docs/guide.md").exists()
    assert (root / ".agents/skills/unrelated/SKILL.md").exists()
    assert json.loads((result.path / ".aodev-skill-install.json").read_text())["commit"] == "b" * 40


@pytest.mark.asyncio
async def test_workspace_flat_replacement_and_namesake_in_other_source(tmp_path: Path):
    root = tmp_path / "workspace"
    flat = root / ".claude/skills/Guide.md"
    flat.parent.mkdir(parents=True)
    flat.write_text("---\nname: Guide\ndescription: Old\n---\nold")
    destination = WorkspaceSkillDestination(root, "workspace-1")
    bundle = _bundle("c")
    review = await destination.review(bundle)
    assert review.action == "replace"
    assert " .claude/skills/Guide.md".strip() in review.affected_paths
    installed = await destination.publish(_preview(destination, bundle, review), "replace")
    assert installed.path.is_dir()
    assert not flat.exists()

    (root / ".opencode/skills").mkdir(parents=True)
    (root / ".opencode/skills/Other.md").write_text(
        "---\nname: Guide\ndescription: Another\n---\nother"
    )
    ambiguous = await destination.review(_bundle("d"))
    assert ambiguous.action is None
    with pytest.raises(DestinationChanged):
        await destination.publish(_preview(destination, _bundle("d"), ambiguous), "replace")


@pytest.mark.asyncio
async def test_workspace_review_rejects_symlinks_and_stale_inventory(tmp_path: Path):
    root = tmp_path / "workspace"
    (root / ".agents/skills/guide").mkdir(parents=True)
    (root / ".agents/skills/guide/SKILL.md").write_text(
        "---\nname: Guide\ndescription: Use\n---\nbody"
    )
    destination = WorkspaceSkillDestination(root, "workspace-1")
    bundle = _bundle("e")
    review = await destination.review(bundle)
    (root / ".agents/skills/guide/SKILL.md").write_text("external edit")
    with pytest.raises(DestinationChanged):
        await destination.publish(_preview(destination, bundle, review), "replace")

    link = root / ".agents/skills/linked"
    link.symlink_to(root / ".agents/skills/guide", target_is_directory=True)
    with pytest.raises(DestinationChanged):
        await destination.review(bundle)


@pytest.mark.asyncio
async def test_workspace_rejects_manifest_aliases_and_rolls_back_failed_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    root = tmp_path / "workspace"
    root.mkdir()
    destination = WorkspaceSkillDestination(root, "workspace-1")
    aliases = _bundle("f", extra=(BundleFile("Guide.txt", b"one"), BundleFile("guide.TXT", b"two")))
    with pytest.raises(DestinationChanged, match="unsafe path"):
        await destination.review(aliases)

    initial = _bundle("a")
    review = await destination.review(initial)
    created = await destination.publish(_preview(destination, initial, review), "create")
    replacement = _bundle("b")
    review = await destination.review(replacement)
    original = created.path
    rename = Path.rename

    def fail_stage_move(path: Path, target: Path):
        if path.name.startswith(".aodev-install-stage-"):
            raise OSError("injected rename failure")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_stage_move)
    with pytest.raises(OSError, match="injected rename failure"):
        await destination.publish(_preview(destination, replacement, review), "replace")
    assert (original / "SKILL.md").read_text().endswith("# Instructions\n")
    assert not list((root / ".agents/skills").glob(".aodev-install-backup-*"))


@pytest.mark.asyncio
async def test_workspace_skill_resolves_on_attach_after_replace_and_restart(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    destination = WorkspaceSkillDestination(root, "workspace-1")
    agent = AgentConfig(
        "agent",
        "Agent",
        skill_attachments=(SkillAttachment(ref=SkillRef("Guide", "workspace-1")),),
    )
    context = SkillContext(workspace_id="workspace-1", workspace_root=str(root))

    first = _bundle("a")
    review = await destination.review(first)
    await destination.publish(_preview(destination, first, review), "create")
    resolved = resolve_effective_agent(agent, context)
    assert [item.body for item in resolved.skills] == ["# Instructions\n"]
    assert resolved.skills[0].provenance.commit == "a" * 40

    replacement = _bundle("b")
    review = await destination.review(replacement)
    await destination.publish(_preview(destination, replacement, review), "replace")
    after_replace = resolve_effective_agent(agent, context)
    assert [item.provenance.commit for item in after_replace.skills] == ["b" * 40]

    reopened = WorkspaceSkillDestination(root, "workspace-1")
    after_restart = resolve_effective_agent(agent, context)
    assert reopened.workspace_id == "workspace-1"
    assert after_restart.skills == after_replace.skills


def test_workspace_recovery_restores_backup_before_discovery(tmp_path: Path):
    root = tmp_path / "workspace"
    source = root / ".agents/skills"
    source.mkdir(parents=True)
    original = source / "guide"
    backup = source / ".aodev-install-backup-test"
    stage = source / ".aodev-install-stage-test"
    destination = source / "guide-new"
    backup.mkdir()
    (backup / "SKILL.md").write_text("old")
    destination.mkdir()
    (destination / "SKILL.md").write_text("new")
    stage.mkdir()
    journal = source / ".aodev-install-journal-test.json"
    journal.write_text(
        json.dumps(
            {
                "stage": str(stage),
                "destination": str(destination),
                "backup": str(backup),
                "original": str(original),
            }
        )
    )

    recover_workspace_publications(root)
    assert (original / "SKILL.md").read_text() == "old"
    assert not destination.exists()
    assert not journal.exists()
