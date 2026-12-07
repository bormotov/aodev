/**
 * Single source of truth for WebUI hash routes.
 *
 * Every route lives in one declarative table and is resolved into a typed
 * object. Navigation helpers build hrefs from the same table so links, the
 * address bar and the router cannot drift apart.
 */

export const ID_PATTERN = /^[A-Za-z0-9_-]{1,128}$/;

export type Route =
  | { name: "landing" }
  | { name: "new"; projectId?: string }
  | { name: "session"; sessionId: string }
  | { name: "agents" }
  | { name: "agent"; agentId: string }
  | { name: "skills" }
  | { name: "projects" }
  | { name: "project-board"; workspaceId: string; projectId: string }
  | {
      name: "project-card";
      workspaceId: string;
      projectId: string;
      cardId: string;
    }
  | { name: "change-plans" }
  | { name: "change-plan"; planId: string }
  | { name: "integrations" }
  | { name: "system"; section?: string }
  | { name: "backend"; backendId: string }
  | { name: "integration"; integrationId: string }
  | { name: "not-found"; path: string };

interface RouteDefinition {
  name: Exclude<Route["name"], "not-found">;
  match: (path: string) => Route | null;
}

function idAfter(path: string, prefix: string): string | null {
  if (!path.startsWith(prefix)) return null;
  return decodeId(path.slice(prefix.length));
}

function decodeId(raw: string): string | null {
  let id: string;
  try {
    id = decodeURIComponent(raw);
  } catch {
    return null;
  }
  return ID_PATTERN.test(id) ? id : null;
}

function newChatProjectRoute(path: string): Route | null {
  const projectId = idAfter(path, "/new/");
  return projectId === null ? null : { name: "new", projectId };
}

function sessionRoute(path: string): Route | null {
  const id = idAfter(path, "/sessions/");
  return id === null ? null : { name: "session", sessionId: id };
}

function agentRoute(path: string): Route | null {
  const id = idAfter(path, "/agents/");
  return id === null ? null : { name: "agent", agentId: id };
}

function backendRoute(path: string): Route | null {
  const id = idAfter(path, "/system/backends/");
  return id === null ? null : { name: "backend", backendId: id };
}

function integrationRoute(path: string): Route | null {
  const id = idAfter(path, "/system/integrations/");
  return id === null ? null : { name: "integration", integrationId: id };
}

function projectBoardRoute(path: string): Route | null {
  const match =
    /^\/projects\/([^/]+)\/([^/]+)\/board(?:\/cards\/([^/]+))?$/.exec(path);
  if (!match) return null;
  const workspaceId = decodeId(match[1]);
  const projectId = decodeId(match[2]);
  if (!workspaceId || !projectId) return null;
  if (match[3] === undefined)
    return { name: "project-board", workspaceId, projectId };
  const cardId = decodeId(match[3]);
  return cardId
    ? { name: "project-card", workspaceId, projectId, cardId }
    : null;
}

/** Routes in resolution order; the first match wins. */
export const ROUTE_TABLE: readonly RouteDefinition[] = [
  {
    name: "landing",
    match: (path) => (path === "/" ? { name: "landing" } : null),
  },
  {
    name: "new",
    match: (path) => (path === "/new" ? { name: "new" } : null),
  },
  { name: "new", match: newChatProjectRoute },
  // `#/sessions` was the previous session navigation entry point. Keep it as
  // an alias for the landing route so old links and bookmarks still work.
  {
    name: "landing",
    match: (path) => (path === "/sessions" ? { name: "landing" } : null),
  },
  { name: "session", match: sessionRoute },
  {
    name: "agents",
    match: (path) => (path === "/agents" ? { name: "agents" } : null),
  },
  { name: "agent", match: agentRoute },
  {
    name: "skills",
    match: (path) => (path === "/skills" ? { name: "skills" } : null),
  },
  {
    name: "projects",
    match: (path) => (path === "/projects" ? { name: "projects" } : null),
  },
  {
    name: "project-board",
    match: (path) => {
      const route = projectBoardRoute(path);
      return route?.name === "project-board" ? route : null;
    },
  },
  {
    name: "project-card",
    match: (path) => {
      const route = projectBoardRoute(path);
      return route?.name === "project-card" ? route : null;
    },
  },
  {
    name: "change-plans",
    match: (path) =>
      path === "/change-plans" ? { name: "change-plans" } : null,
  },
  {
    name: "change-plan",
    match: (path) => {
      const planId = idAfter(path, "/change-plans/");
      return planId === null ? null : { name: "change-plan", planId };
    },
  },
  {
    name: "integrations",
    match: (path) =>
      path === "/integrations" ? { name: "integrations" } : null,
  },
  {
    name: "system",
    match: (path) => (path === "/system" ? { name: "system" } : null),
  },
  { name: "backend", match: backendRoute },
  { name: "integration", match: integrationRoute },
];

function normalize(hash: string): string {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  const path = raw.split("?")[0];
  if (path === "" || path === "/") return "/";
  return path.replace(/\/+$/, "") || "/";
}

/** Resolve the current hash (with or without `#`) into a typed route. */
export function resolveRoute(hash: string): Route {
  const rawHash = hash.startsWith("#") ? hash.slice(1) : hash;
  const [pathPart, sectionPart] = rawHash.split("#", 2);
  const path = normalize(pathPart ?? rawHash);
  if (path === "/system" && sectionPart !== undefined) {
    let section = sectionPart;
    try {
      section = decodeURIComponent(sectionPart);
    } catch {
      section = "";
    }
    return section ? { name: "system", section } : { name: "system" };
  }
  for (const definition of ROUTE_TABLE) {
    const route = definition.match(path);
    if (route) return route;
  }
  return { name: "not-found", path };
}

/** Build the hash href for a route. */
export function routeHref(route: Route): string {
  switch (route.name) {
    case "landing":
      return "#/";
    case "new":
      return route.projectId
        ? `#/new/${encodeURIComponent(route.projectId)}`
        : "#/new";
    case "session":
      return `#/sessions/${encodeURIComponent(route.sessionId)}`;
    case "agents":
      return "#/agents";
    case "agent":
      return `#/agents/${encodeURIComponent(route.agentId)}`;
    case "skills":
      return "#/skills";
    case "projects":
      return "#/projects";
    case "project-board":
      return `#/projects/${encodeURIComponent(route.workspaceId)}/${encodeURIComponent(route.projectId)}/board`;
    case "project-card":
      return `${routeHref({ name: "project-board", workspaceId: route.workspaceId, projectId: route.projectId })}/cards/${encodeURIComponent(route.cardId)}`;
    case "change-plans":
      return "#/change-plans";
    case "change-plan":
      return `#/change-plans/${encodeURIComponent(route.planId)}`;
    case "integrations":
      return "#/integrations";
    case "system":
      return route.section
        ? `#/system#${encodeURIComponent(route.section)}`
        : "#/system";
    case "backend":
      return `#/system/backends/${encodeURIComponent(route.backendId)}`;
    case "integration":
      return `#/system/integrations/${encodeURIComponent(route.integrationId)}`;
    case "not-found":
      return "#/";
  }
}

/**
 * Replace the current history entry with a route.
 *
 * Starts and landing redirects must not create an extra entry, otherwise Back
 * would return to the route that immediately redirects again.
 */
export function replaceRoute(route: Route): void {
  window.history.replaceState(null, "", routeHref(route));
}

/** Push a route so Back returns to the previous destination. */
export function pushRoute(route: Route): void {
  window.location.hash = routeHref(route);
}
