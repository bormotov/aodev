"""Live Skill metadata for the active workspace and its stored projects."""

from pathlib import Path

from aodev_core.catalog_order import name_page
from aodev_core.domain import Project, Skill, SkillMetadata
from aodev_core.skill_refs import SkillRef, built_in_skill_path, managed_skill_paths

from aodev_server.api.models.skill_catalog_page import SkillCatalogEntry, SkillCatalogPage
from aodev_server.projects import resolve_project_directory
from aodev_server.skill_discovery import DiskSkillMetadata, SkillDiscovery, discover_skill_sources
from aodev_server.skill_ids import stable_skill_id


def verify_skill_catalog(root: Path, *, origin: str, within: Path | None = None) -> SkillDiscovery:
    """Read the catalog or fail when the root or part of its contents is unavailable."""
    canonical = root.resolve(strict=True)
    if not canonical.is_dir():
        raise NotADirectoryError(str(root))
    result = discover_skill_sources(canonical, origin=origin, within=within)
    if any(source.outcome in {"unavailable", "partial"} for source in result.summaries):
        raise OSError(f"Could not fully read the {origin} Skill catalog")
    return result


def discover_catalog_skills(
    workspace_id: str | None,
    workspace_root: Path | None,
    projects: tuple[Project, ...],
    *,
    include_workspace: bool = True,
    built_in_roots: tuple[Path, ...] = (),
    strict: bool = False,
) -> list[SkillCatalogEntry]:
    """Discover each root once per layer, even when projects share a directory."""
    discover = verify_skill_catalog if strict else discover_skill_sources
    entries: list[SkillCatalogEntry] = []
    for root in dict.fromkeys(path.resolve() for path in built_in_roots):
        result = discover(root, origin="built-in")
        entries.extend(
            SkillCatalogEntry(
                id=stable_skill_id("catalog", "built-in", None, None, item.id),
                name=item.name,
                description=item.description,
                origin="built-in",
                scope_label="Built-in",
                skill_ref=built_in_skill_path(item.name),
            )
            for item in result.catalog
        )
    if workspace_id is None or workspace_root is None:
        return entries
    if include_workspace:
        workspace = discover(workspace_root, origin="workspace", within=workspace_root)
        entries.extend(_disk_entry(item, workspace_id) for item in workspace.catalog)
    discovered: dict[Path, tuple[DiskSkillMetadata, ...]] = {}
    for project in projects:
        if project.workspace_id != workspace_id or project.directory is None:
            continue
        try:
            root = resolve_project_directory(project.directory, workspace_root)
        except ValueError:
            if strict:
                raise
            continue
        if root not in discovered:
            discovered[root] = discover(root, origin="project", within=workspace_root).catalog
        entries.extend(_disk_entry(item, workspace_id, project) for item in discovered[root])
    return entries


def _disk_entry(
    item: DiskSkillMetadata, workspace_id: str, project: Project | None = None
) -> SkillCatalogEntry:
    project_id = project.id if project is not None else None
    skill_id = stable_skill_id("catalog", item.origin, workspace_id, project_id, item.id)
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
    managed: tuple[Skill | SkillMetadata, ...],
    disk: list[SkillCatalogEntry],
    *,
    limit: int,
    cursor: str | None,
    sort: str | None = None,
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
        stable_skill_id("cursor", entry.origin.value, entry.scope_id, entry.id): entry
        for entry in entries
    }
    if sort == "name":
        page = name_page(
            keyed.items(),
            limit,
            cursor,
            identity=lambda item: item[0],
            name=lambda item: item[1].name,
            tie_id=lambda item: item[1].id,
        )
        return SkillCatalogPage(items=[entry for _, entry in page.items], next_cursor=page.cursor)
    keys = sorted(key for key in keyed if cursor is None or key > cursor)
    return SkillCatalogPage(
        items=[keyed[key] for key in keys[:limit]],
        next_cursor=keys[limit - 1] if len(keys) > limit else None,
    )
