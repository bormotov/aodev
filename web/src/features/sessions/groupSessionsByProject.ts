/**
 * Loaded-session grouping for the sidebar.
 *
 * Projects render in server order, including projects with no loaded sessions.
 * Sessions whose project record has not loaded yet stay visible in a fallback
 * group keyed by their project ID. Projectless sessions render last.
 */

export interface ProjectSummary {
  id: string;
  name: string;
  board_enabled?: boolean;
}

export interface ProjectGroup<T> {
  /** Project ID, or PROJECTLESS_GROUP_KEY for the final section. */
  key: string;
  /** Loaded project record, or null for a fallback or projectless group. */
  project: ProjectSummary | null;
  items: T[];
}

export const PROJECTLESS_GROUP_KEY = "__projectless__";

/**
 * Group loaded sessions by stored project.
 *
 * An empty project group is hidden only while a text filter is active; the
 * unfiltered sidebar always shows every loaded project.
 */
export function groupSessionsByProject<
  T extends { project_id?: string | null },
>(
  items: readonly T[],
  projects: readonly ProjectSummary[],
  options: { filtering?: boolean } = {},
): ProjectGroup<T>[] {
  const byProject = new Map<string, T[]>();
  const projectless: T[] = [];
  for (const item of items) {
    if (!item.project_id) {
      projectless.push(item);
      continue;
    }
    const group = byProject.get(item.project_id);
    if (group) group.push(item);
    else byProject.set(item.project_id, [item]);
  }

  const groups: ProjectGroup<T>[] = [];
  for (const project of projects) {
    const projectItems = byProject.get(project.id) ?? [];
    byProject.delete(project.id);
    if (options.filtering && projectItems.length === 0) continue;
    groups.push({ key: project.id, project, items: projectItems });
  }

  // Any project ID not in the loaded project pages remains navigable under a
  // fallback heading until its project record arrives.
  for (const [projectId, projectItems] of byProject) {
    groups.push({ key: projectId, project: null, items: projectItems });
  }

  if (projectless.length > 0 || !options.filtering) {
    groups.push({
      key: PROJECTLESS_GROUP_KEY,
      project: null,
      items: projectless,
    });
  }
  return groups;
}
