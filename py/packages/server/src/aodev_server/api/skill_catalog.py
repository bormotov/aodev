"""Live Skill metadata for the active workspace and its stored projects."""

from hashlib import sha256
from pathlib import Path

from aodev_core.domain import Project, Skill
from aodev_core.skill_refs import SkillRef, managed_skill_paths

from aodev_server.api.models.skill_catalog_page import SkillCatalogEntry, SkillCatalogPage
from aodev_server.projects import resolve_project_directory
from aodev_server.skill_discovery import DiskSkillMetadata, discover_skill_sources


def discover_catalog_skills(
    workspace_id: str,
    workspace_root: Path,
    projects: tuple[Project, ...],
    *,
    include_workspace: bool = True,
) -> list[SkillCatalogEntry]:
    """Discover each root once per layer, even when projects share a directory."""
    entries: list[SkillCatalogEntry] = []
    if include_workspace:
        workspace = discover_skill_sources(
            workspace_root, origin="workspace", within=workspace_root
        )
        entries.extend(_disk_entry(item, workspace_id) for item in workspace.catalog)
    discovered: dict[Path, tuple[DiskSkillMetadata, ...]] = {}
    for project in projects:
        if project.workspace_id != workspace_id or project.directory is None:
            continue
        try:
            root = resolve_project_directory(project.directory, workspace_root)
        except ValueError:
            continue
        if root not in discovered:
            discovered[root] = discover_skill_sources(
                root, origin="project", within=workspace_root
            ).catalog
        entries.extend(_disk_entry(item, workspace_id, project) for item in discovered[root])
    return entries


def _disk_entry(
    item: DiskSkillMetadata, workspace_id: str, project: Project | None = None
) -> SkillCatalogEntry:
    project_id = project.id if project is not None else None
    skill_id = item.id
    if project_id is not None:
        skill_id = "disk-" + sha256(f"{item.id}:{project_id}".encode()).hexdigest()[:24]
    return SkillCatalogEntry(
        id=skill_id,
        name=item.name,
        description=item.description,
        origin=item.origin,
        scope_id=project_id or workspace_id,
        scope_label=project.name if project is not None else item.scope_label,
        skill_ref=str(SkillRef(item.name, workspace_id, project_id)),
    )


def catalog_page(
    managed: tuple[Skill, ...],
    disk: list[SkillCatalogEntry],
    *,
    limit: int,
    cursor: str | None,
) -> SkillCatalogPage:
    paths = managed_skill_paths(managed)
    entries = [
        *disk,
        *(
            SkillCatalogEntry(
                id=skill.id,
                name=skill.name,
                description=skill.description,
                origin="global",
                scope_label="Global",
                skill_ref=paths[skill.id],
            )
            for skill in managed
        ),
    ]
    # This bounded opaque key keeps pages stable even when IDs overlap between layers.
    keyed = {
        sha256(
            f"{entry.origin.value}:{entry.scope_id or ''}:{entry.id}".encode()
        ).hexdigest(): entry
        for entry in entries
    }
    keys = sorted(key for key in keyed if cursor is None or key > cursor)
    return SkillCatalogPage(
        items=[keyed[key] for key in keys[:limit]],
        next_cursor=keys[limit - 1] if len(keys) > limit else None,
    )
