/**
 * Single source of truth for WebUI hash routes.
 *
 * Every route lives in one declarative table and is resolved into a typed
 * object. Navigation helpers build hrefs from the same table so links, the
 * address bar and the router cannot drift apart.
 */

export const ID_PATTERN = /^[A-Za-z0-9_-]{1,128}$/;

export type ProjectTab = "board" | "sessions" | "openspec";
export type ProjectWorkspaceRoute = {
  name: "project-workspace";
  projectId: string;
} & (
  | { tab?: undefined }
  | { tab: "sessions" }
  | { tab: "board"; cardId?: string }
  | { tab: "openspec"; changeName?: string }
);

export type Route =
  | { name: "landing" }
  | { name: "new"; projectId?: string }
  | {
      name: "session";
      sessionId: string;
      panelTab?: string;
      cardId?: string;
      cardProjectId?: string;
      changeName?: string;
    }
  | { name: "agents" }
  | { name: "agent"; agentId: string }
  | { name: "roles"; roleId?: string }
  | { name: "skills"; catalog?: "managed" | "project" | "disk"; key?: string }
  | { name: "projects"; projectId?: string }
  | ProjectWorkspaceRoute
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

function decodeName(raw: string): string | null {
  let name: string;
  try {
    name = decodeURIComponent(raw);
  } catch {
    return null;
  }
  if (!name || name.length > 128 || /[/\\]/.test(name)) return null;
  return name;
}

function sessionRoute(path: string): Route | null {
  const match =
    /^\/sessions\/([^/]+)(?:\/panel\/([^/]+))?(?:(?:\/projects\/([^/]+)\/cards\/([^/]+))|(?:\/cards\/([^/]+))|(?:\/changes\/([^/]+)))?$/.exec(
      path,
    );
  if (!match) return null;
  const sessionId = decodeId(match[1]);
  if (sessionId === null) return null;
  const route: Route = { name: "session", sessionId };
  if (match[2] !== undefined) {
    const panelTab = decodeId(match[2]);
    if (panelTab === null) return null;
    route.panelTab = panelTab;
  }
  if (match[3] !== undefined) {
    const cardProjectId = decodeId(match[3]);
    if (cardProjectId === null) return null;
    route.cardProjectId = cardProjectId;
  }
  const rawCard = match[4] ?? match[5];
  if (rawCard !== undefined) {
    const cardId = decodeId(rawCard);
    if (cardId === null) return null;
    route.cardId = cardId;
  }
  if (match[6] !== undefined) {
    const changeName = decodeName(match[6]);
    if (changeName === null) return null;
    route.changeName = changeName;
  }
  return route;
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

function settingsRoute(path: string): Route | null {
  const skill = /^\/skills\/([^/]+)\/([^/]+)$/.exec(path);
  if (skill) {
    const catalog = skill[1];
    let key: string;
    try {
      key = decodeURIComponent(skill[2]);
    } catch {
      return null;
    }
    if (
      !["managed", "project", "disk"].includes(catalog) ||
      !key ||
      key.length > 512
    )
      return null;
    return {
      name: "skills",
      catalog: catalog as "managed" | "project" | "disk",
      key,
    };
  }
  const project = /^\/projects\/([^/]+)$/.exec(path);
  if (project) {
    let projectId: string;
    try {
      projectId = decodeURIComponent(project[1]);
    } catch {
      return null;
    }
    return projectId && projectId.length <= 128
      ? { name: "projects", projectId }
      : null;
  }
  return null;
}

function projectWorkspaceRoute(path: string): ProjectWorkspaceRoute | null {
  const match =
    /^\/projects\/([^/]+)\/(workspace|sessions|board|openspec)(?:\/(cards|changes)\/([^/]+))?$/.exec(
      path,
    );
  if (!match) return null;
  const [, rawProject, tab, detail, rawDetail] = match;
  const projectId = decodeId(rawProject);
  if (!projectId) return null;
  const project = { name: "project-workspace", projectId } as const;
  if (!detail) {
    if (tab === "board" || tab === "sessions" || tab === "openspec")
      return { ...project, tab };
    return project;
  }
  if (tab === "board" && detail === "cards") {
    const cardId = decodeId(rawDetail);
    return cardId ? { ...project, tab, cardId } : null;
  }
  if (tab === "openspec" && detail === "changes") {
    const changeName = decodeName(rawDetail);
    return changeName ? { ...project, tab, changeName } : null;
  }
  return null;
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
    name: "roles",
    match: (path) => {
      if (path === "/roles") return { name: "roles" };
      const roleId = idAfter(path, "/roles/");
      return roleId ? { name: "roles", roleId } : null;
    },
  },
  { name: "skills", match: settingsRoute },
  {
    name: "skills",
    match: (path) =>
      path === "/skills" ? { name: "skills" } : settingsRoute(path),
  },
  {
    name: "projects",
    match: (path) =>
      path === "/projects" ? { name: "projects" } : settingsRoute(path),
  },
  { name: "project-workspace", match: projectWorkspaceRoute },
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
    case "session": {
      let href = `#/sessions/${encodeURIComponent(route.sessionId)}`;
      if (route.panelTab)
        href += `/panel/${encodeURIComponent(route.panelTab)}`;
      if (route.cardId) {
        href += route.cardProjectId
          ? `/projects/${encodeURIComponent(route.cardProjectId)}/cards/${encodeURIComponent(route.cardId)}`
          : `/cards/${encodeURIComponent(route.cardId)}`;
      }
      if (route.changeName)
        href += `/changes/${encodeURIComponent(route.changeName)}`;
      return href;
    }
    case "agents":
      return "#/agents";
    case "agent":
      return `#/agents/${encodeURIComponent(route.agentId)}`;
    case "roles":
      return route.roleId
        ? `#/roles/${encodeURIComponent(route.roleId)}`
        : "#/roles";
    case "skills":
      return route.catalog && route.key
        ? `#/skills/${route.catalog}/${encodeURIComponent(route.key)}`
        : "#/skills";
    case "projects":
      return route.projectId
        ? `#/projects/${encodeURIComponent(route.projectId)}`
        : "#/projects";
    case "project-workspace": {
      const href = `#/projects/${encodeURIComponent(route.projectId)}/${route.tab ?? "workspace"}`;
      if (route.tab === "board" && route.cardId)
        return `${href}/cards/${encodeURIComponent(route.cardId)}`;
      if (route.tab === "openspec" && route.changeName)
        return `${href}/changes/${encodeURIComponent(route.changeName)}`;
      return href;
    }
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
  // A replaced hash entry does not fire `hashchange`. Notify listeners that
  // resolve the address, so components driven by the route close or open in
  // place without adding a history entry.
  window.dispatchEvent(new Event("hashchange"));
}

/** Push a route so Back returns to the previous destination. */
export function pushRoute(route: Route): void {
  window.location.hash = routeHref(route);
}
