// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { ROUTE_TABLE, replaceRoute, resolveRoute, routeHref } from "./routes";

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
  [
    "#/skills/managed/skill_1",
    { name: "skills", catalog: "managed", key: "skill_1" },
  ],
  [
    "#/skills/project/%2Fprojects%2Fabc%2Fskills%2Ffoo",
    { name: "skills", catalog: "project", key: "/projects/abc/skills/foo" },
  ],
  [
    "#/skills/disk/disk-id",
    { name: "skills", catalog: "disk", key: "disk-id" },
  ],
  ["#/projects", { name: "projects" }],
  [
    "#/projects/project%2Fopaque",
    { name: "projects", projectId: "project/opaque" },
  ],
  [
    "#/sessions/abc/panel/board",
    { name: "session", sessionId: "abc", panelTab: "board" },
  ],
  [
    "#/sessions/abc/panel/board/cards/card%2D3",
    {
      name: "session",
      sessionId: "abc",
      panelTab: "board",
      cardId: "card-3",
    },
  ],
  [
    "#/sessions/abc/cards/card-3",
    { name: "session", sessionId: "abc", cardId: "card-3" },
  ],
  [
    "#/sessions/abc/panel/board/projects/project%2D1/cards/card%2D3",
    {
      name: "session",
      sessionId: "abc",
      panelTab: "board",
      cardId: "card-3",
      cardProjectId: "project-1",
    },
  ],
  [
    "#/sessions/abc/panel/openspec/changes/add%20greeting",
    {
      name: "session",
      sessionId: "abc",
      panelTab: "openspec",
      changeName: "add greeting",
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
  "#/sessions/a/panel/",
  "#/sessions/a/panel/not%20an%20id",
  "#/sessions/a/cards/",
  "#/sessions/a/panel/board/cards/invalid%2Fcard",
  "#/sessions/a/panel/board/projects/",
  "#/sessions/a/panel/board/projects/p/cards/",
  "#/sessions/a/panel/board/projects/invalid%2Fp/cards/c",
  "#/sessions/a/panel/board/projects/p/cards/invalid%2Fc",
  "#/sessions/a/panel/openspec/changes/",
  "#/sessions/a/panel/openspec/changes/invalid%2Fchange",
  "#/projects/workspace/project/board",
  "#/skills/managed/",
  "#/skills/other/key",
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
      "roles",
      "skills",
      "projects",
      "project-workspace",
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
  [{ name: "roles" } as const, "#/roles"],
  [{ name: "roles", roleId: "reviewer" } as const, "#/roles/reviewer"],
  [{ name: "skills" } as const, "#/skills"],
  [
    {
      name: "skills",
      catalog: "project",
      key: "/projects/p/skills/x",
    } as const,
    "#/skills/project/%2Fprojects%2Fp%2Fskills%2Fx",
  ],
  [{ name: "change-plans" } as const, "#/change-plans"],
  [{ name: "change-plan", planId: "plan-1" } as const, "#/change-plans/plan-1"],
  [{ name: "projects" } as const, "#/projects"],
  [
    { name: "projects", projectId: "project/1" } as const,
    "#/projects/project%2F1",
  ],
  [{ name: "integrations" } as const, "#/integrations"],
  [{ name: "session", sessionId: "a b" } as const, "#/sessions/a%20b"],
  [
    { name: "session", sessionId: "a b", panelTab: "board" } as const,
    "#/sessions/a%20b/panel/board",
  ],
  [
    {
      name: "session",
      sessionId: "a b",
      panelTab: "board",
      cardId: "c d",
    } as const,
    "#/sessions/a%20b/panel/board/cards/c%20d",
  ],
  [
    {
      name: "session",
      sessionId: "a b",
      panelTab: "board",
      cardId: "c d",
      cardProjectId: "p-1",
    } as const,
    "#/sessions/a%20b/panel/board/projects/p-1/cards/c%20d",
  ],
  [
    {
      name: "session",
      sessionId: "a b",
      panelTab: "openspec",
      changeName: "add greeting",
    } as const,
    "#/sessions/a%20b/panel/openspec/changes/add%20greeting",
  ],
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
                : definition.name === "project-workspace"
                  ? ({ name: "project-workspace", projectId: "p-1" } as const)
                  : ({ name: definition.name } as const);
    expect(resolveRoute(routeHref(sample))).toEqual(sample);
  }
});

it("round-trips a session panel and selected card", () => {
  for (const route of [
    { name: "session", sessionId: "s-1", panelTab: "board" },
    {
      name: "session",
      sessionId: "s-1",
      panelTab: "board",
      cardId: "c-1",
    },
    {
      name: "session",
      sessionId: "s-1",
      panelTab: "board",
      cardId: "c-1",
      cardProjectId: "p-1",
    },
    {
      name: "session",
      sessionId: "s-1",
      panelTab: "openspec",
      changeName: "add greeting",
    },
  ] as const) {
    expect(resolveRoute(routeHref(route))).toEqual(route);
  }
});

it("round-trips a project-preselected New chat href", () => {
  const route = { name: "new", projectId: "release-plan" } as const;
  expect(resolveRoute(routeHref(route))).toEqual(route);
});

it("round-trips the Roles destination", () => {
  expect(resolveRoute(routeHref({ name: "roles" }))).toEqual({ name: "roles" });
});

it("retains a destination when the hash is read again on reload", () => {
  const first = resolveRoute("#/system/backends/stub");
  const reloaded = resolveRoute("#/system/backends/stub");
  expect(reloaded).toEqual(first);
});

it("replaces the address and notifies route listeners without a new entry", () => {
  window.history.replaceState(null, "", "/#/sessions/s1/panel/board");
  const listener = vi.fn();
  window.addEventListener("hashchange", listener);
  try {
    replaceRoute({ name: "session", sessionId: "s1" });
    expect(window.location.hash).toBe("#/sessions/s1");
    expect(listener).toHaveBeenCalledTimes(1);
  } finally {
    window.removeEventListener("hashchange", listener);
    window.history.replaceState(null, "", "/");
  }
});

it.each([
  [
    "#/projects/project/workspace",
    { name: "project-workspace", projectId: "project" },
  ],
  [
    "#/projects/project/sessions",
    { name: "project-workspace", projectId: "project", tab: "sessions" },
  ],
  [
    "#/projects/project/board/cards/card-1",
    {
      name: "project-workspace",
      projectId: "project",
      tab: "board",
      cardId: "card-1",
    },
  ],
  [
    "#/projects/project/openspec/changes/add%20greeting",
    {
      name: "project-workspace",
      projectId: "project",
      tab: "openspec",
      changeName: "add greeting",
    },
  ],
] as const)("round trips %s", (hash, route) => {
  expect(resolveRoute(hash)).toEqual(route);
  expect(routeHref(route)).toBe(hash);
});

it.each([
  "#/projects/p/board/changes/a",
  "#/projects/p/sessions/cards/a",
  "#/projects/p/openspec/changes/a%2Fb",
  "#/projects/p/board/cards/%ZZ",
])("rejects a malformed project destination %s", (hash) => {
  expect(resolveRoute(hash).name).toBe("not-found");
});
