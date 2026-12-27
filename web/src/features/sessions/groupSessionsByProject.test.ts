import { expect, it } from "vitest";
import {
  groupSessionsByProject,
  PROJECTLESS_GROUP_KEY,
} from "./groupSessionsByProject";

const projects = [
  { id: "p1", name: "First" },
  { id: "p2", name: "Second" },
  { id: "p3", name: "Empty" },
];
const sessions = [
  { id: "s1", project_id: "p2" },
  { id: "s2", project_id: null },
  { id: "s3", project_id: "p1" },
  { id: "s4", project_id: "p2" },
  { id: "s5" },
];

it("lists projects in server order and keeps loaded session order", () => {
  const groups = groupSessionsByProject(sessions, projects);
  expect(groups.map((group) => group.key)).toEqual([
    "p1",
    "p2",
    "p3",
    PROJECTLESS_GROUP_KEY,
  ]);
  expect(groups[0].items.map((item) => item.id)).toEqual(["s3"]);
  expect(groups[1].items.map((item) => item.id)).toEqual(["s1", "s4"]);
  expect(groups[2].items).toEqual([]);
  expect(groups[3].items.map((item) => item.id)).toEqual(["s2", "s5"]);
});

it("shows unresolved project IDs in fallback groups before projectless sessions", () => {
  const groups = groupSessionsByProject(
    [
      { id: "a", project_id: "unknown" },
      { id: "b", project_id: null },
      { id: "c", project_id: "unknown" },
    ],
    projects,
  );
  expect(groups.map((group) => group.key)).toEqual([
    "p1",
    "p2",
    "p3",
    "unknown",
    PROJECTLESS_GROUP_KEY,
  ]);
  expect(groups[3].project).toBeNull();
  expect(groups[3].items.map((item) => item.id)).toEqual(["a", "c"]);
});

it("hides empty project groups while filtering", () => {
  const groups = groupSessionsByProject(
    [{ id: "match", project_id: "p1" }],
    projects,
    { filtering: true },
  );
  expect(groups.map((group) => group.key)).toEqual(["p1"]);
});

it("keeps the projectless section when filtering matches it", () => {
  const groups = groupSessionsByProject(
    [{ id: "match", project_id: null }],
    projects,
    { filtering: true },
  );
  expect(groups.map((group) => group.key)).toEqual([PROJECTLESS_GROUP_KEY]);
});

it("keeps an empty No project group last when unfiltered", () => {
  const groups = groupSessionsByProject(
    [{ id: "project-chat", project_id: "p1" }],
    projects,
  );
  expect(groups.at(-1)).toMatchObject({
    key: PROJECTLESS_GROUP_KEY,
    project: null,
    items: [],
  });
});
