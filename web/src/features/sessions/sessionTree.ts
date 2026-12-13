export interface TreeSession {
  id: string;
  project_id?: string | null;
  updated_at: string;
  lineage?: { parent_session_id: string };
}

export interface SessionTree<T> {
  item: T;
  children: SessionTree<T>[];
}

/** Build a stable forest from the currently loaded summaries. */
export function buildSessionTree<T extends TreeSession>(items: readonly T[]) {
  const unique = [...new Map(items.map((item) => [item.id, item])).values()];
  const nodes = new Map(
    unique.map((item) => [item.id, { item, children: [] } as SessionTree<T>]),
  );
  const roots: SessionTree<T>[] = [];
  for (const node of nodes.values()) {
    const parentId = node.item.lineage?.parent_session_id;
    const parent = parentId ? nodes.get(parentId) : undefined;
    if (
      parent &&
      parent.item.project_id === node.item.project_id &&
      parent !== node
    )
      parent.children.push(node);
    else roots.push(node);
  }
  const activity = (node: SessionTree<T>): number =>
    Math.max(Date.parse(node.item.updated_at), ...node.children.map(activity));
  const sort = (forest: SessionTree<T>[]) => {
    forest.sort(
      (a, b) => activity(b) - activity(a) || a.item.id.localeCompare(b.item.id),
    );
    forest.forEach((node) => {
      sort(node.children);
    });
  };
  sort(roots);
  return roots;
}

export type ActivitySection = "today" | "yesterday" | "older";
export function sessionAgeSection(
  updatedAt: string,
  now: number,
): ActivitySection {
  const age = now - Date.parse(updatedAt);
  return age < 86_400_000 ? "today" : age < 172_800_000 ? "yesterday" : "older";
}

export function visibleSessionTree<T extends TreeSession>(
  roots: readonly SessionTree<T>[],
  now: number,
  revealed: boolean,
  selected: string,
): { sections: Record<ActivitySection, SessionTree<T>[]>; hasHidden: boolean } {
  const sections: Record<ActivitySection, SessionTree<T>[]> = {
    today: [],
    yesterday: [],
    older: [],
  };
  let hasHidden = false;
  const visit = (node: SessionTree<T>): SessionTree<T> | undefined => {
    const ownVisible =
      revealed ||
      selected === node.item.id ||
      Date.parse(node.item.updated_at) > now - 172_800_000;
    const children = node.children
      .map(visit)
      .filter((x): x is SessionTree<T> => !!x);
    if (!ownVisible && children.length === 0) {
      hasHidden = true;
      return undefined;
    }
    if (!ownVisible) hasHidden = true;
    return { item: node.item, children };
  };
  for (const root of roots) {
    const visible = visit(root);
    if (!visible) continue;
    const newestInTree = (node: SessionTree<T>): number =>
      Math.max(
        Date.parse(node.item.updated_at),
        ...node.children.map(newestInTree),
      );
    const section = sessionAgeSection(
      new Date(newestInTree(visible)).toISOString(),
      now,
    );
    sections[section].push(visible);
  }
  return { sections, hasHidden };
}
