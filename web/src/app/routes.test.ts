import { expect, it } from "vitest";
import { ROUTE_TABLE, resolveRoute, routeHref } from "./routes";

it.each([
  ["", { name: "landing" }],
  ["#", { name: "landing" }],
  ["#/", { name: "landing" }],
  ["#/sessions", { name: "landing" }],
  ["#/sessions/", { name: "landing" }],
  ["#/new", { name: "new" }],
  ["#/new/release%2Dplan", { name: "new", projectId: "release-plan" }],
  ["#/agents", { name: "agents" }],
  ["#/agents/writer", { name: "agent", agentId: "writer" }],
  ["#/agents/writer-1", { name: "agent", agentId: "writer-1" }],
  ["#/skills", { name: "skills" }],
  ["#/projects", { name: "projects" }],
  [
    "#/projects/workspace%2D1/project%5F1/board",
    {
      name: "project-board",
      workspaceId: "workspace-1",
      projectId: "project_1",
    },
  ],
  [
    "#/projects/workspace%2D1/project%5F1/board/cards/card%2D3",
    {
      name: "project-card",
      workspaceId: "workspace-1",
      projectId: "project_1",
      cardId: "card-3",
    },
  ],
  ["#/change-plans", { name: "change-plans" }],
  ["#/change-plans/plan%2D1", { name: "change-plan", planId: "plan-1" }],
  ["#/integrations", { name: "integrations" }],
  ["#/system", { name: "system" }],
  ["#/system#backends", { name: "system", section: "backends" }],
  ["#/system#logging%20extra", { name: "system", section: "logging extra" }],
  ["#/sessions/abc-123", { name: "session", sessionId: "abc-123" }],
  ["#/sessions/abc%2D123?_=1", { name: "session", sessionId: "abc-123" }],
  ["#/system/backends/stub", { name: "backend", backendId: "stub" }],
  ["#/system/integrations/exa", { name: "integration", integrationId: "exa" }],
] as const)("resolves %s", (hash, route) => {
  expect(resolveRoute(hash)).toEqual(route);
});

it.each([
  "#/unknown",
  "#/new/a/b",
  "#/new/not%20an%20id",
  "#/sessions/a/b",
  "#/sessions/%E0%A4%A",
  "#/sessions/not%20an%20id",
  "#/agents/a/b",
  "#/agents/not%20an%20id",
  "#/system/backends/",
  "#/system/backends/a/b",
  "#/system/integrations/",
  "#/system/integrations/a/b",
  "#/system/integrations/not%20an%20id",
  "#/projects/invalid%2Fworkspace/project/board",
  "#/projects/workspace/%GG/board",
  "#/projects/workspace/project/board/cards/",
  "#/projects/workspace/project/board/cards/invalid%2Fcard",
  "#/change-plans/a/b",
  "#/change-plans/a%20b",
])("treats %s as not found", (hash) => {
  expect(resolveRoute(hash).name).toBe("not-found");
});

it("keeps the route table and href builder in sync", () => {
  const names = new Set(ROUTE_TABLE.map((definition) => definition.name));
  expect(names).toEqual(
    new Set([
      "landing",
      "new",
      "session",
      "agents",
      "agent",
      "skills",
      "projects",
      "project-board",
      "project-card",
      "change-plans",
      "change-plan",
      "integrations",
      "system",
      "backend",
      "integration",
    ]),
  );
});

it.each([
  [{ name: "landing" } as const, "#/"],
  [{ name: "new" } as const, "#/new"],
  [{ name: "new", projectId: "release plan" } as const, "#/new/release%20plan"],
  [{ name: "agents" } as const, "#/agents"],
  [{ name: "agent", agentId: "writer" } as const, "#/agents/writer"],
  [{ name: "skills" } as const, "#/skills"],
  [{ name: "change-plans" } as const, "#/change-plans"],
  [{ name: "change-plan", planId: "plan-1" } as const, "#/change-plans/plan-1"],
  [{ name: "projects" } as const, "#/projects"],
  [{ name: "integrations" } as const, "#/integrations"],
  [{ name: "session", sessionId: "a b" } as const, "#/sessions/a%20b"],
  [{ name: "system" } as const, "#/system"],
  [{ name: "system", section: "backends" } as const, "#/system#backends"],
  [
    { name: "system", section: "logging extra" } as const,
    "#/system#logging%20extra",
  ],
  [{ name: "backend", backendId: "stub" } as const, "#/system/backends/stub"],
  [
    { name: "integration", integrationId: "exa" } as const,
    "#/system/integrations/exa",
  ],
] as const)("builds the href for %o", (route, href) => {
  expect(routeHref(route)).toBe(href);
});

it("round-trips every canonical href", () => {
  for (const definition of ROUTE_TABLE) {
    const sample =
      definition.name === "session"
        ? ({ name: "session", sessionId: "s-1" } as const)
        : definition.name === "backend"
          ? ({ name: "backend", backendId: "b-1" } as const)
          : definition.name === "agent"
            ? ({ name: "agent", agentId: "a-1" } as const)
            : definition.name === "integration"
              ? ({ name: "integration", integrationId: "i-1" } as const)
              : definition.name === "change-plan"
                ? ({ name: "change-plan", planId: "plan-1" } as const)
                : definition.name === "project-board"
                  ? ({
                      name: "project-board",
                      workspaceId: "w-1",
                      projectId: "p-1",
                    } as const)
                  : definition.name === "project-card"
                    ? ({
                        name: "project-card",
                        workspaceId: "w-1",
                        projectId: "p-1",
                        cardId: "c-1",
                      } as const)
                    : ({ name: definition.name } as const);
    expect(resolveRoute(routeHref(sample))).toEqual(sample);
  }
});

it("round-trips a project-preselected New chat href", () => {
  const route = { name: "new", projectId: "release-plan" } as const;
  expect(resolveRoute(routeHref(route))).toEqual(route);
});

it("retains a destination when the hash is read again on reload", () => {
  const first = resolveRoute("#/system/backends/stub");
  const reloaded = resolveRoute("#/system/backends/stub");
  expect(reloaded).toEqual(first);
});
