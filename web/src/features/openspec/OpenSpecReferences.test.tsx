// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { resolveRoute, routeHref } from "../../app/routes";
import { OpenSpecTab } from "./OpenSpecTab";
import { ProjectOpenSpecView } from "./ProjectOpenSpecView";

type State = components["schemas"]["OpenSpecState"];
type Summary = components["schemas"]["OpenSpecState"]["changes"][number];
type Detail = components["schemas"]["OpenSpecChangeDetail"];
type Archive = components["schemas"]["OpenSpecArchive"];
type Section = components["schemas"]["OpenSpecSection"];
type Problem = components["schemas"]["Problem"];

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: [
    "projects",
    "session-panel",
    "openspec",
    "openspec-artifact-references",
  ],
  active_workspace_id: "workspace-a",
};
const oldConnection = {
  ...connection,
  capabilities: ["projects", "session-panel", "openspec"],
};
const workspaceId = connection.active_workspace_id;
const projectId = "project-a";
const base = `/v1/workspaces/${workspaceId}/projects/${projectId}/openspec`;
const resolvePath = `${base}/resolve`;
const activeNames = new Set(["change-a", "change-b", "add-greeting"]);
const archiveNames = new Set([
  "2026-12-20-add-greeting",
  "2026-12-25-old-change",
]);

const compatibility: State["compatibility"] = {
  supported: true,
  version: "2.5.0",
  install_scope: "standalone",
  supported_range: ">=2.5.0 <2.6.0",
};

const defaultTasksText = [
  "# Tasks",
  "",
  "## 1. Implement",
  "",
  "- [~] First step",
  "",
  "## 2. Verify greeting",
  "",
  "- [] Second step",
  "",
  "<script>window.__openspec = true</script>",
].join("\n");

const defaultTasksSections: Section[] = [
  { key: "1", heading: "1. Implement", line: 3 },
  { key: "2", heading: "2. Verify greeting", line: 7 },
];

function summary(overrides: Partial<Summary> & Pick<Summary, "name">): Summary {
  return {
    modified_at: null,
    schema: "spec-driven",
    artifacts: [],
    completed_tasks: 0,
    total_tasks: 0,
    created: "2026-12-09",
    ...overrides,
  };
}

function detail(overrides: Partial<Detail> & Pick<Detail, "name">): Detail {
  return {
    modified_at: null,
    schema: "spec-driven",
    created: "2026-12-09",
    goal: "Ship the change",
    skip_specs: false,
    artifacts: [
      { id: "proposal", present: true, status: "done" },
      { id: "specs", present: true, status: "done" },
      { id: "design", present: true, status: "done" },
      { id: "tasks", present: true, status: "done" },
    ],
    tasks: [
      { text: "First step", completed: true, line: 5 },
      { text: "Second step", completed: false, line: 9 },
    ],
    completed_tasks: 1,
    total_tasks: 2,
    delta_capabilities: ["alpha", "beta"],
    ...overrides,
  };
}

const state: State = {
  compatibility,
  changes: [
    summary({
      name: "change-a",
      completed_tasks: 1,
      total_tasks: 2,
    }),
    summary({ name: "change-b" }),
  ],
  actions: [],
};

const archive: Archive = {
  changes: [
    summary({
      name: "2026-12-20-add-greeting",
      created: "2026-12-05",
    }),
    summary({
      name: "2026-12-25-old-change",
      created: "2026-12-04",
    }),
  ],
};

function json(body: unknown, status = 200) {
  return Response.json(body, { status });
}

function problemResponse(
  status: number,
  code: string,
  detailText?: string,
  extra: Partial<Problem> = {},
) {
  const titles: Record<string, string> = {
    openspec_change_not_found: "OpenSpec change not found",
    openspec_file_not_found: "OpenSpec file not found",
    openspec_section_not_found: "OpenSpec section not found",
    openspec_reference_ambiguous: "Ambiguous OpenSpec reference",
  };
  return json(
    {
      type: `https://aodev.dev/problems/${code.replaceAll("_", "-")}`,
      title: titles[code] ?? code,
      status,
      code,
      ...(detailText ? { detail: detailText } : {}),
      ...extra,
    },
    status,
  );
}

interface FixtureOptions {
  tasksText?: string;
  tasksSections?: Section[];
  override?: (url: URL) => Response | Promise<Response> | undefined;
  resolve?: (url: URL) => Response | Promise<Response> | undefined;
}

function makeHandler(options: FixtureOptions = {}) {
  const tasksText = options.tasksText ?? defaultTasksText;
  const tasksSections = options.tasksSections ?? defaultTasksSections;
  return async (url: URL): Promise<Response> => {
    const custom = options.override?.(url);
    if (custom) return custom;
    const pathname = url.pathname;
    if (pathname === base) return json(state);
    if (pathname === `${base}/archive`) return json(archive);
    if (pathname === resolvePath) {
      const customResolve = options.resolve?.(url);
      if (customResolve) return customResolve;
      const change = url.searchParams.get("change") ?? "";
      const archived = url.searchParams.get("archived") === "true";
      const artifact = url.searchParams.get("artifact");
      const capability = url.searchParams.get("capability");
      const section = url.searchParams.get("section");
      if (!(archived ? archiveNames : activeNames).has(change))
        return problemResponse(404, "openspec_change_not_found");
      const reference: Record<string, unknown> = { change, archived };
      if (artifact) reference.artifact = artifact;
      if (artifact === "specs" && capability) {
        if (!["alpha", "beta"].includes(capability))
          return problemResponse(
            404,
            "openspec_file_not_found",
            "Delta spec not found.",
          );
        reference.capability = capability;
      }
      let descriptor: Section | undefined;
      if (artifact === "tasks" && section) {
        const matches = tasksSections.filter((entry) => entry.key === section);
        if (matches.length === 0)
          return problemResponse(
            404,
            "openspec_section_not_found",
            "No Tasks heading matches this section key.",
          );
        if (matches.length > 1)
          return problemResponse(
            409,
            "openspec_reference_ambiguous",
            "Several Tasks headings match this reference.",
            { section_candidates: matches },
          );
        reference.section = section;
        descriptor = matches[0];
      }
      return json({
        project_id: projectId,
        reference,
        created: archived ? "2026-12-05" : "2026-12-09",
        ...(descriptor ? { section: descriptor } : {}),
      });
    }
    const rest = pathname.slice(base.length);
    const match =
      /^\/(changes|archive)\/([^/]+)(?:\/artifacts\/(proposal|design|tasks)|\/specs\/([^/]+))?$/.exec(
        rest,
      );
    if (match) {
      const archived = match[1] === "archive";
      let name: string;
      let capability: string;
      try {
        name = decodeURIComponent(match[2]);
        capability = match[4] ? decodeURIComponent(match[4]) : "";
      } catch {
        return problemResponse(404, "openspec_change_not_found");
      }
      if (!(archived ? archiveNames : activeNames).has(name))
        return problemResponse(404, "openspec_change_not_found");
      if (match[3]) {
        if (match[3] === "tasks")
          return json({
            path: "tasks.md",
            text: tasksText,
            sections: tasksSections,
          });
        if (match[3] === "design")
          return json({ path: "design.md", text: `# Design for ${name}` });
        return json({
          path: "proposal.md",
          text: `# Proposal for ${name}`,
        });
      }
      if (match[4]) {
        return json({
          path: `specs/${capability}/spec.md`,
          text: `# ${capability} spec for ${name}`,
        });
      }
      return json(detail({ name }));
    }
    return problemResponse(404, "not_found" as never);
  };
}

function navigateHash(href: string) {
  act(() => {
    window.location.hash = href;
  });
}

function renderProject({
  handler = makeHandler(),
  initialHash = "#/projects/project-a/openspec",
  server = connection,
}: {
  handler?: (url: URL) => Promise<Response>;
  initialHash?: string;
  server?: typeof connection;
} = {}) {
  window.history.replaceState(null, "", `/${initialHash}`);
  const fetchMock = vi.fn(async (request: Request) =>
    handler(new URL(request.url)),
  );
  vi.stubGlobal("fetch", fetchMock);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  function Host() {
    const [hash, setHash] = useState(window.location.hash);
    useEffect(() => {
      const onHash = () => setHash(window.location.hash);
      window.addEventListener("hashchange", onHash);
      return () => window.removeEventListener("hashchange", onHash);
    }, []);
    const route = resolveRoute(hash);
    const selection =
      route.name === "project-workspace" && route.tab === "openspec"
        ? route
        : null;
    return (
      <QueryClientProvider client={cache}>
        <ProjectOpenSpecView
          connection={server}
          workspaceId={workspaceId}
          projectId={projectId}
          changeName={selection?.changeName}
          archived={selection?.archived}
          artifact={selection?.artifact}
          capability={selection?.capability}
          section={selection?.section}
          changeHref={(changeName) =>
            routeHref({
              name: "project-workspace",
              projectId,
              tab: "openspec",
              changeName,
            })
          }
          selectionHref={(next) =>
            routeHref({
              name: "project-workspace",
              projectId,
              tab: "openspec",
              ...(next ?? {}),
            })
          }
          openspecHref={routeHref({
            name: "project-workspace",
            projectId,
            tab: "openspec",
          })}
          onUnauthorized={vi.fn()}
        />
      </QueryClientProvider>
    );
  }
  render(<Host />);
  return { fetchMock, cache };
}

function renderSession({
  handler = makeHandler(),
  initialHash = "#/sessions/s1/panel/openspec",
}: {
  handler?: (url: URL) => Promise<Response>;
  initialHash?: string;
} = {}) {
  window.history.replaceState(null, "", `/${initialHash}`);
  const fetchMock = vi.fn(async (request: Request) =>
    handler(new URL(request.url)),
  );
  vi.stubGlobal("fetch", fetchMock);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  function Host() {
    const [hash, setHash] = useState(window.location.hash);
    useEffect(() => {
      const onHash = () => setHash(window.location.hash);
      window.addEventListener("hashchange", onHash);
      return () => window.removeEventListener("hashchange", onHash);
    }, []);
    const route = resolveRoute(hash);
    const selection = route.name === "session" ? route : null;
    return (
      <QueryClientProvider client={cache}>
        <OpenSpecTab
          connection={connection}
          workspaceId={workspaceId}
          projectId={projectId}
          changeName={selection?.changeName}
          archived={selection?.archived}
          artifact={selection?.artifact}
          capability={selection?.capability}
          section={selection?.section}
          changeHref={(changeName) =>
            routeHref({
              name: "session",
              sessionId: "s1",
              panelTab: "openspec",
              changeName,
            })
          }
          selectionHref={(next) =>
            routeHref({
              name: "session",
              sessionId: "s1",
              panelTab: "openspec",
              ...(next ?? {}),
            })
          }
          openspecHref={routeHref({
            name: "session",
            sessionId: "s1",
            panelTab: "openspec",
          })}
          projectName="Research"
          submitText={vi.fn()}
          onUnauthorized={vi.fn()}
        />
      </QueryClientProvider>
    );
  }
  render(<Host />);
  return { fetchMock, cache };
}

beforeEach(() => {
  const storage = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
      clear: () => storage.clear(),
    },
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("keeps older servers on local browsing without resolver requests", async () => {
  const user = userEvent.setup();
  const { fetchMock } = renderProject({
    server: oldConnection,
    initialHash: "#/projects/project-a/openspec",
  });
  expect(
    await screen.findByRole("link", { name: "change-a" }),
  ).toBeInTheDocument();
  const archived = screen.getByRole("region", { name: "Archived" });
  const archiveButton = within(archived).getByRole("button", {
    name: "add-greeting",
  });
  await user.click(archiveButton);
  expect(
    await screen.findByRole("heading", {
      name: "2026-12-20-add-greeting",
    }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", {
      name: "Proposal for 2026-12-20-add-greeting",
    }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name: /Tasks/ }));
  expect(
    await screen.findByRole("heading", { name: "1. Implement" }),
  ).toBeInTheDocument();
  expect(
    fetchMock.mock.calls.some(([request]) =>
      new URL(request.url).pathname.endsWith("/openspec/resolve"),
    ),
  ).toBe(false);
  expect(screen.queryByRole("navigation", { name: "Sections" })).toBeNull();
});

it("restores an archived change, artifact and explicit delta from the project route", async () => {
  const archived = "2026-12-20-add-greeting";
  const { fetchMock } = renderProject({
    initialHash: `#/projects/project-a/openspec/archive/${archived}/specs/beta`,
  });
  expect(
    await screen.findByRole("heading", { name: archived }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", { name: `beta spec for ${archived}` }),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "beta" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: "alpha" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  const archiveRegion = screen.getByRole("region", { name: "Archived" });
  expect(
    within(archiveRegion).getByRole("link", { name: "add-greeting" }),
  ).toHaveAttribute("aria-current", "true");
  const resolverCalls = fetchMock.mock.calls
    .map(([request]) => new URL(request.url))
    .filter((url) => url.pathname === resolvePath);
  expect(resolverCalls).toHaveLength(1);
  expect(resolverCalls[0].searchParams.get("change")).toBe(archived);
  expect(resolverCalls[0].searchParams.get("archived")).toBe("true");
  expect(resolverCalls[0].searchParams.get("artifact")).toBe("specs");
  expect(resolverCalls[0].searchParams.get("capability")).toBe("beta");
  expect(
    fetchMock.mock.calls.some(([request]) =>
      new URL(request.url).pathname.endsWith(
        `/changes/${archived}/specs/alpha`,
      ),
    ),
  ).toBe(false);
});

it("navigates project archive entries and explicit deltas through the address", async () => {
  const user = userEvent.setup();
  const archived = "2026-12-20-add-greeting";
  renderProject({
    initialHash: "#/projects/project-a/openspec",
  });
  const archiveRegion = await screen.findByRole("region", {
    name: "Archived",
  });
  await user.click(
    await within(archiveRegion).findByRole("link", { name: "add-greeting" }),
  );
  expect(
    await screen.findByRole("heading", { name: archived }),
  ).toBeInTheDocument();
  expect(window.location.hash).toBe(
    `#/projects/project-a/openspec/archive/${archived}`,
  );
  expect(
    await within(archiveRegion).findByRole("link", { name: "add-greeting" }),
  ).toHaveAttribute("aria-current", "true");

  await user.click(screen.getByRole("tab", { name: /Specs/ }));
  expect(
    await screen.findByRole("heading", { name: `alpha spec for ${archived}` }),
  ).toBeInTheDocument();
  expect(window.location.hash).toBe(
    `#/projects/project-a/openspec/archive/${archived}/specs`,
  );
  await user.click(screen.getByRole("button", { name: "beta" }));
  expect(
    await screen.findByRole("heading", { name: `beta spec for ${archived}` }),
  ).toBeInTheDocument();
  expect(window.location.hash).toBe(
    `#/projects/project-a/openspec/archive/${archived}/specs/beta`,
  );
});

it("updates the session view from route changes and discards stale responses", async () => {
  let releaseA: () => void = () => {};
  const gateA = new Promise<void>((resolve) => {
    releaseA = resolve;
  });
  const handler = makeHandler({
    override: (url) => {
      if (
        url.pathname === resolvePath &&
        url.searchParams.get("change") === "change-a"
      ) {
        return gateA.then(() =>
          json({
            project_id: projectId,
            reference: { change: "change-a", archived: false },
            created: "2026-12-09",
          }),
        );
      }
      if (url.pathname === `${base}/changes/change-a`) {
        return gateA.then(() => json(detail({ name: "change-a" })));
      }
      return undefined;
    },
  });
  const { fetchMock } = renderSession({
    handler,
    initialHash: "#/sessions/s1/panel/openspec/changes/change-a",
  });
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([request]) => {
        const url = new URL(request.url);
        return (
          url.pathname === resolvePath &&
          url.searchParams.get("change") === "change-a"
        );
      }),
    ).toBe(true),
  );
  navigateHash("#/sessions/s1/panel/openspec/changes/change-b/design");
  expect(
    await screen.findByRole("heading", { name: "change-b" }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", { name: "Design for change-b" }),
  ).toBeInTheDocument();
  await act(async () => {
    releaseA();
    await gateA;
  });
  await act(async () => {
    await Promise.resolve();
  });
  expect(screen.getByRole("heading", { name: "change-b" })).toBeInTheDocument();
  expect(
    screen.queryByRole("heading", { name: "change-a" }),
  ).not.toBeInTheDocument();
  expect(screen.queryByText(/Proposal for change-a/)).not.toBeInTheDocument();
});

it("reports an unavailable document with a route back to the change", async () => {
  const change = "change-a";
  const { fetchMock } = renderProject({
    handler: makeHandler({
      override: (url) =>
        url.pathname === resolvePath &&
        url.searchParams.get("artifact") === "design"
          ? problemResponse(404, "openspec_file_not_found")
          : undefined,
    }),
    initialHash: `#/projects/project-a/openspec/changes/${change}/design`,
  });
  expect(
    await screen.findByRole("heading", { name: change }),
  ).toBeInTheDocument();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "OpenSpec file not found",
  );
  expect(screen.getByRole("link", { name: "Open change" })).toHaveAttribute(
    "href",
    `#/projects/project-a/openspec/changes/${change}`,
  );
  expect(
    fetchMock.mock.calls.some(([request]) =>
      new URL(request.url).pathname.endsWith(
        `/changes/${change}/artifacts/design`,
      ),
    ),
  ).toBe(false);
  expect(
    fetchMock.mock.calls.some(([request]) =>
      new URL(request.url).pathname.endsWith("/artifacts/proposal"),
    ),
  ).toBe(false);
});

it("does not fall back to the first delta when a named delta is missing", async () => {
  const change = "change-a";
  renderProject({
    handler: makeHandler({
      override: (url) =>
        url.pathname === resolvePath &&
        url.searchParams.get("capability") === "missing"
          ? problemResponse(404, "openspec_file_not_found")
          : undefined,
    }),
    initialHash: `#/projects/project-a/openspec/changes/${change}/specs/missing`,
  });
  expect(
    await screen.findByRole("heading", { name: change }),
  ).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "OpenSpec file not found",
  );
  expect(
    screen.getByText("Delta spec “missing” is not available for this change."),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("heading", { name: `alpha spec for ${change}` }),
  ).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "alpha" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
});

it("refreshes the resolved reference and artifact without changing the route", async () => {
  const user = userEvent.setup();
  const change = "change-a";
  const { fetchMock } = renderProject({
    handler: makeHandler(),
    initialHash: `#/projects/project-a/openspec/changes/${change}/tasks`,
  });
  expect(
    await screen.findByRole("heading", { name: "1. Implement" }),
  ).toBeInTheDocument();
  const initialHash = window.location.hash;
  const count = (suffix: string) =>
    fetchMock.mock.calls.filter(([request]) =>
      new URL(request.url).pathname.endsWith(suffix),
    ).length;
  const resolveCalls = count("/openspec/resolve");
  const taskCalls = count(`/changes/${change}/artifacts/tasks`);
  await user.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() => {
    expect(count("/openspec/resolve")).toBeGreaterThan(resolveCalls);
    expect(count(`/changes/${change}/artifacts/tasks`)).toBeGreaterThan(
      taskCalls,
    );
  });
  expect(window.location.hash).toBe(initialHash);
});

it("scrolls to a selected Tasks section after safe rendering and not on refresh", async () => {
  const user = userEvent.setup();
  const scrolled: Element[] = [];
  const scrollIntoView = vi.fn(function (this: Element) {
    scrolled.push(this);
  });
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    value: scrollIntoView,
  });
  const change = "change-a";
  const { fetchMock } = renderProject({
    handler: makeHandler(),
    initialHash: `#/projects/project-a/openspec/changes/${change}/tasks/2`,
  });
  const heading = await screen.findByRole("heading", {
    name: "2. Verify greeting",
  });
  expect(heading).toHaveAttribute("data-openspec-line", "7");
  await waitFor(() => expect(scrollIntoView).toHaveBeenCalledTimes(1));
  expect(scrolled[0]).toBe(heading);
  expect(scrollIntoView).toHaveBeenCalledWith({ block: "start" });
  expect(document.querySelector(".openspec-reader script")).toBeNull();
  const checkboxes = Array.from(
    document.querySelectorAll<HTMLInputElement>(
      ".openspec-artifact input[type='checkbox']",
    ),
  );
  expect(checkboxes.map((box) => box.checked)).toEqual([true, false]);
  expect(checkboxes.every((box) => box.disabled)).toBe(true);
  const sections = screen.getByRole("navigation", { name: "Sections" });
  expect(
    within(sections).getByRole("link", { name: "2. Verify greeting" }),
  ).toHaveAttribute("aria-current", "location");
  expect(
    within(sections).getByRole("link", { name: "1. Implement" }),
  ).toHaveAttribute(
    "href",
    `#/projects/project-a/openspec/changes/${change}/tasks/1`,
  );

  const taskCalls = fetchMock.mock.calls.filter(([request]) =>
    new URL(request.url).pathname.endsWith(
      `/changes/${change}/artifacts/tasks`,
    ),
  ).length;
  await user.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.filter(([request]) =>
        new URL(request.url).pathname.endsWith(
          `/changes/${change}/artifacts/tasks`,
        ),
      ).length,
    ).toBeGreaterThan(taskCalls),
  );
  expect(scrollIntoView).toHaveBeenCalledTimes(1);

  const sectionLink = within(
    screen.getByRole("navigation", { name: "Sections" }),
  ).getByRole("link", { name: "1. Implement" });
  sectionLink.focus();
  expect(sectionLink).toHaveFocus();
  await user.keyboard("{Enter}");
  await waitFor(() => expect(scrollIntoView).toHaveBeenCalledTimes(2));
  expect(scrolled[1]).toBe(
    screen.getByRole("heading", { name: "1. Implement" }),
  );
  expect(window.location.hash).toBe(
    `#/projects/project-a/openspec/changes/${change}/tasks/1`,
  );
});

it("reports a missing Tasks section while keeping Tasks readable", async () => {
  const scrollIntoView = vi.fn();
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    value: scrollIntoView,
  });
  const change = "change-a";
  renderProject({
    handler: makeHandler(),
    initialHash: `#/projects/project-a/openspec/changes/${change}/tasks/missing`,
  });
  expect(
    await screen.findByRole("heading", { name: "1. Implement" }),
  ).toBeInTheDocument();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "OpenSpec section not found",
  );
  expect(
    screen.getByText("Section “missing” is not available in Tasks."),
  ).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open Tasks" })).toHaveAttribute(
    "href",
    `#/projects/project-a/openspec/changes/${change}/tasks`,
  );
  expect(scrollIntoView).not.toHaveBeenCalled();
});

it("reports ambiguous Tasks headings with candidates and no arbitrary jump", async () => {
  const scrollIntoView = vi.fn();
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    value: scrollIntoView,
  });
  const tasksText = [
    "# Tasks",
    "## 3. Review",
    "- [ ] One",
    "## 3. Repeat review",
    "- [ ] Two",
  ].join("\n");
  const tasksSections: Section[] = [
    { key: "3", heading: "3. Review", line: 2 },
    { key: "3", heading: "3. Repeat review", line: 4 },
  ];
  renderProject({
    handler: makeHandler({ tasksText, tasksSections }),
    initialHash: "#/projects/project-a/openspec/changes/change-a/tasks/3",
  });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Ambiguous OpenSpec reference",
  );
  expect(
    screen.getByText("Several Tasks headings match section “3”."),
  ).toBeInTheDocument();
  expect(screen.getByText("3. Review (line 2)")).toBeInTheDocument();
  expect(screen.getByText("3. Repeat review (line 4)")).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", { name: "3. Repeat review" }),
  ).toBeInTheDocument();
  const sections = screen.getByRole("navigation", { name: "Sections" });
  expect(
    within(sections)
      .getAllByRole("link")
      .every((link) => !link.hasAttribute("aria-current")),
  ).toBe(true);
  expect(scrollIntoView).not.toHaveBeenCalled();
});

it("reports a section that disappeared from the rendered response", async () => {
  const change = "change-a";
  renderProject({
    handler: makeHandler({
      tasksSections: [{ key: "1", heading: "1. Implement", line: 3 }],
      resolve: (url) =>
        url.searchParams.get("section") === "2"
          ? json({
              project_id: projectId,
              reference: {
                change,
                archived: false,
                artifact: "tasks",
                section: "2",
              },
              created: "2026-12-09",
              section: {
                key: "2",
                heading: "2. Verify greeting",
                line: 7,
              },
            })
          : undefined,
    }),
    initialHash: `#/projects/project-a/openspec/changes/${change}/tasks/2`,
  });
  expect(
    await screen.findByRole("heading", { name: "1. Implement" }),
  ).toBeInTheDocument();
  expect(
    await screen.findByText("Section “2” is not available in Tasks."),
  ).toBeInTheDocument();
});

it.each([
  "project",
  "session",
] as const)("copies the literal current link for current and archived selections (%s)", async (context) => {
  const user = userEvent.setup();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  const harness = context === "project" ? renderProject : renderSession;
  const prefix =
    context === "project"
      ? "#/projects/project-a/openspec"
      : "#/sessions/s1/panel/openspec";
  const archived = "2026-12-20-add-greeting";
  harness({
    initialHash: `${prefix}/changes/change-a/tasks/2`,
  });
  expect(
    await screen.findByRole("heading", { name: "2. Verify greeting" }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Copy change link" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
  expect(String(writeText.mock.calls[0][0])).toMatch(
    new RegExp(`${prefix.replaceAll("/", "\\/")}/changes/change-a/tasks/2$`),
  );
  expect(await screen.findByText("Change link copied.")).toBeInTheDocument();
  cleanup();

  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  harness({
    initialHash: `${prefix}/archive/${archived}/specs/beta`,
  });
  expect(
    await screen.findByRole("heading", {
      name: `beta spec for ${archived}`,
    }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Copy change link" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(2));
  expect(String(writeText.mock.calls[1][0])).toMatch(
    new RegExp(
      `${prefix.replaceAll("/", "\\/")}/archive/${archived}/specs/beta$`,
    ),
  );
});
