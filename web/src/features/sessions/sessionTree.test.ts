import { expect, it } from "vitest";
import {
  buildSessionTree,
  sessionAgeSection,
  visibleSessionTree,
} from "./sessionTree";

const item = (
  id: string,
  updated_at = "2026-12-13T12:00:00.000Z",
  parent?: string,
  project_id: string | null = "p",
) => ({
  id,
  updated_at,
  project_id,
  ...(parent ? { lineage: { parent_session_id: parent } } : {}),
});

it("builds stable nested lineage, deduplicates IDs, and lifts unresolved or cross-project parents", () => {
  const tree = buildSessionTree([
    item("root"),
    item("branch", "2026-12-13T13:00:00Z", "root"),
    item("worker", "2026-12-13T14:00:00Z", "branch"),
    item("branch", "2026-12-13T13:00:00Z", "root"),
    item("missing", "2026-12-13T11:00:00Z", "not-loaded"),
    item("cross", "2026-12-13T10:00:00Z", "root", "other"),
  ]);
  expect(tree.map(({ item: row }) => row.id)).toEqual([
    "root",
    "missing",
    "cross",
  ]);
  expect(tree[0].children[0].item.id).toBe("branch");
  expect(tree[0].children[0].children[0].item.id).toBe("worker");
});

it("uses elapsed 24 and 48 hour boundaries and keeps recent paths without old siblings", () => {
  const now = Date.parse("2026-12-13T12:00:00Z");
  expect(sessionAgeSection(new Date(now - 86_400_000).toISOString(), now)).toBe(
    "yesterday",
  );
  expect(
    sessionAgeSection(new Date(now - 172_800_000).toISOString(), now),
  ).toBe("older");
  const forest = buildSessionTree([
    item("old-parent", new Date(now - 3 * 86_400_000).toISOString()),
    item("recent-child", new Date(now - 3_600_000).toISOString(), "old-parent"),
    item(
      "old-sibling",
      new Date(now - 3 * 86_400_000).toISOString(),
      "old-parent",
    ),
  ]);
  const result = visibleSessionTree(forest, now, false, "");
  expect(result.sections.today[0].item.id).toBe("old-parent");
  expect(
    result.sections.today[0].children.map(({ item: row }) => row.id),
  ).toEqual(["recent-child"]);
  expect(result.hasHidden).toBe(true);
  expect(
    visibleSessionTree(
      forest,
      now,
      false,
      "old-sibling",
    ).sections.today[0].children.map(({ item: row }) => row.id),
  ).toEqual(["recent-child", "old-sibling"]);
});

it("reparents a loaded orphan when its parent arrives on a later page", () => {
  const child = item("child", "2026-12-13T12:00:00Z", "parent");
  expect(buildSessionTree([child])[0].item.id).toBe("child");
  const forest = buildSessionTree([
    child,
    item("parent", "2026-12-13T11:00:00Z"),
  ]);
  expect(forest).toHaveLength(1);
  expect(forest[0].item.id).toBe("parent");
  expect(forest[0].children[0].item.id).toBe("child");
});
