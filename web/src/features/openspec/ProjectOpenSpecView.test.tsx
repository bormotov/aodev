// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { resolveRoute, routeHref } from "../../app/routes";
import { text as ui } from "../../strings";
import { normalizeTaskMarkdown } from "./OpenSpecContent";
import { OPENSPEC_NAV_WIDTH_KEY } from "./OpenSpecLayout";
import { ProjectOpenSpecView } from "./ProjectOpenSpecView";

type State = components["schemas"]["OpenSpecState"];
type Summary = components["schemas"]["OpenSpecState"]["changes"][number];
type Detail = components["schemas"]["OpenSpecChangeDetail"];
type Archive = components["schemas"]["OpenSpecArchive"];

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects", "openspec"],
  active_workspace_id: "workspace-a",
};
const workspaceId = connection.active_workspace_id;
const projectId = "project-a";
const base = `/v1/workspaces/${workspaceId}/projects/${projectId}/openspec`;
const boardBase = `/v1/workspaces/${workspaceId}/projects/${projectId}/board`;
const enc = encodeURIComponent;
const activePath = (name: string) => `${base}/changes/${enc(name)}`;
const archivedPath = (name: string) => `${base}/archive/${enc(name)}`;
const artifactPath = (path: string, artifact: string) =>
  `${path}/artifacts/${artifact}`;
const deltaPath = (path: string, capability: string) =>
  `${path}/specs/${enc(capability)}`;

const compatibility: State["compatibility"] = {
  supported: true,
  version: "2.5.0",
  install_scope: "standalone",
  supported_range: ">=2.5.0 <2.6.0",
};

function summary(overrides: Partial<Summary> & Pick<Summary, "name">): Summary {
  return {
    modified_at: null,
    schema: "spec-driven",
    artifacts: [],
    completed_tasks: 0,
    total_tasks: 0,
    created: "2026-01-01",
    ...overrides,
  };
}

function detail(overrides: Partial<Detail> & Pick<Detail, "name">): Detail {
  return {
    modified_at: null,
    schema: "spec-driven",
    created: "2026-01-01",
    goal: "Ship the change",
    skip_specs: false,
    artifacts: [
      { id: "proposal", present: true, status: "done" },
      { id: "specs", present: true, status: "done" },
      { id: "design", present: true, status: "done" },
      { id: "tasks", present: true, status: "done" },
    ],
    tasks: [],
    completed_tasks: 0,
    total_tasks: 0,
    delta_capabilities: [],
    ...overrides,
  };
}

const defaultState: State = {
  compatibility,
  changes: [summary({ name: "change-a", completed_tasks: 1, total_tasks: 2 })],
  actions: [],
};
const defaultArchive: Archive = { changes: [] };

function json(body: unknown, status = 200) {
  return Response.json(body, { status });
}

function setup({
  state = defaultState,
  archive = defaultArchive,
  responses = {},
  changeName,
  requestOverride,
  capabilities = connection.capabilities,
  cardHref,
}: {
  state?: State;
  archive?: Archive;
  responses?: Record<string, unknown>;
  changeName?: string;
  requestOverride?: (url: URL) => Response | undefined;
  capabilities?: string[];
  cardHref?: (cardId: string) => string;
} = {}) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const override = requestOverride?.(url);
    if (override) return override;
    if (url.pathname === base) return json(state);
    if (url.pathname === `${base}/archive`) return json(archive);
    if (Object.hasOwn(responses, url.pathname)) {
      const value = responses[url.pathname];
      return value instanceof Response ? value : json(value);
    }
    return json({ code: "not_found", title: "Not found" }, 404);
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const props = {
    connection: { ...connection, capabilities },
    workspaceId,
    projectId,
    changeName,
    ...(cardHref ? { cardHref } : {}),
    changeHref: (name: string) =>
      routeHref({
        name: "project-workspace",
        projectId,
        tab: "openspec",
        changeName: name,
      }),
    openspecHref: routeHref({
      name: "project-workspace",
      projectId,
      tab: "openspec",
    }),
    onUnauthorized: vi.fn(),
  };
  const view = render(
    <QueryClientProvider client={cache}>
      <ProjectOpenSpecView {...props} />
    </QueryClientProvider>,
  );
  return {
    fetch,
    cache,
    props,
    rerender: (next?: Partial<typeof props>) => {
      Object.assign(props, next);
      view.rerender(
        <QueryClientProvider client={cache}>
          <ProjectOpenSpecView {...props} />
        </QueryClientProvider>,
      );
    },
  };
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
  window.history.replaceState(null, "", "#/projects/project-a/openspec");
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("orders changes by declared creation date, then names, with undated rows last", async () => {
  setup({
    state: {
      ...defaultState,
      changes: [
        summary({
          name: "older-newer-modified",
          created: "2026-01-01",
          modified_at: "2026-12-31T12:00:00Z",
          completed_tasks: 1,
          total_tasks: 3,
        }),
        summary({
          name: "newer",
          created: "2026-02-01",
          modified_at: "2026-01-02T12:00:00Z",
          completed_tasks: 2,
          total_tasks: 2,
        }),
        summary({
          name: "tie-b",
          created: "2026-02-01",
        }),
        summary({
          name: "tie-a",
          created: "2026-02-01",
        }),
        summary({
          name: "undated",
          created: null,
          modified_at: "2026-12-30T12:00:00Z",
          completed_tasks: 0,
          total_tasks: 0,
        }),
      ],
    },
    archive: {
      changes: [
        summary({
          name: "2026-12-31-old-change",
          created: "2026-12-01",
          completed_tasks: 4,
          total_tasks: 5,
        }),
        summary({
          name: "2026-12-20-another-change",
          created: "2026-12-02",
        }),
        summary({ name: "undated-archive", created: null }),
      ],
    },
  });
  const current = await screen.findByRole("region", { name: "Current" });
  await waitFor(() =>
    expect(
      within(current)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual([
      "newer2/2",
      "tie-a0/0",
      "tie-b0/0",
      "older-newer-modified1/3",
      "undated0/0",
    ]),
  );
  const archived = screen.getByRole("region", { name: "Archived" });
  const archivedList = archived.querySelector(
    ".openspec-nav-list",
  ) as HTMLElement;
  expect(
    within(archivedList)
      .getAllByRole("button")
      .map((button) => button.querySelector(".openspec-nav-name")?.textContent),
  ).toEqual(["another-change", "old-change", "undated-archive"]);
  expect(screen.queryByText("2026-12-31-old-change")).not.toBeInTheDocument();
  const old = within(archived).getByRole("button", { name: /old-change/ });
  expect(old).toHaveAttribute(
    "title",
    "2026-12-31-old-change — created 2026-12-01",
  );
  expect(within(archived).getByText("4/5")).toBeInTheDocument();
});

it("supports independent collapse, filtering, keyboard selection and archive identity", async () => {
  const user = userEvent.setup();
  const archivedName = "2026-12-31-old-change";
  const { fetch } = setup({
    state: {
      ...defaultState,
      changes: [
        summary({ name: "add-greeting" }),
        summary({ name: "remove-banner" }),
      ],
    },
    archive: {
      changes: [summary({ name: archivedName, created: "2026-12-01" })],
    },
    responses: {
      [activePath("add-greeting")]: detail({ name: "add-greeting" }),
      [artifactPath(activePath("add-greeting"), "proposal")]: {
        path: "proposal.md",
        text: "# Active proposal",
      },
      [archivedPath(archivedName)]: detail({
        name: archivedName,
        created: "2026-12-01",
      }),
      [artifactPath(archivedPath(archivedName), "proposal")]: {
        path: "proposal.md",
        text: "# Archived proposal",
      },
    },
    changeName: "add-greeting",
  });
  expect(
    await screen.findByRole("heading", { name: "Active proposal" }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Collapse Current" }));
  expect(
    screen.getByRole("button", { name: "Expand Current" }),
  ).toHaveAttribute("aria-expanded", "false");
  expect(
    screen.queryByRole("link", { name: /add-greeting/ }),
  ).not.toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: /old-change/ }),
  ).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Collapse Archived" }));
  expect(
    screen.queryByRole("button", { name: /old-change/ }),
  ).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Expand Archived" }));
  await user.click(screen.getByRole("button", { name: "Expand Current" }));

  await user.type(
    screen.getByRole("searchbox", { name: "Filter changes" }),
    "old-change",
  );
  expect(
    screen.queryByRole("link", { name: /add-greeting/ }),
  ).not.toBeInTheDocument();
  const archivedRow = screen.getByRole("button", { name: /old-change/ });
  archivedRow.focus();
  await user.keyboard("{Enter}");
  await waitFor(() =>
    expect(
      screen.getByRole("heading", { name: "Archived proposal" }),
    ).toBeInTheDocument(),
  );
  expect(archivedRow).toHaveAttribute("aria-current", "true");
  expect(
    fetch.mock.calls.some(
      ([request]) =>
        new URL(request.url).pathname === archivedPath(archivedName),
    ),
  ).toBe(true);

  await user.clear(screen.getByRole("searchbox", { name: "Filter changes" }));
  expect(
    screen.getByRole("link", { name: /remove-banner/ }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: /old-change/ }),
  ).toBeInTheDocument();
});

it("shows a selection prompt, empty state and independent list failures", async () => {
  setup({ state: defaultState, archive: { changes: [] } });
  expect(
    await screen.findByText(/Select a change to read/),
  ).toBeInTheDocument();
  cleanup();

  setup({ state: { ...defaultState, changes: [] }, archive: { changes: [] } });
  expect(
    await screen.findByRole("heading", { name: "No OpenSpec changes" }),
  ).toBeInTheDocument();
  cleanup();

  let stateFails = true;
  const archivedName = "2026-12-31-old-change";
  setup({
    archive: { changes: [summary({ name: archivedName })] },
    requestOverride: (url) => {
      if (url.pathname === base && stateFails)
        return json({ code: "boom", title: "Boom" }, 500);
      return undefined;
    },
    responses: {
      [archivedPath(archivedName)]: detail({ name: archivedName }),
      [artifactPath(archivedPath(archivedName), "proposal")]: {
        path: "proposal.md",
        text: "# Archived proposal",
      },
    },
  });
  const current = await screen.findByRole("region", { name: "Current" });
  expect(await within(current).findByRole("alert")).toBeInTheDocument();
  const archived = screen.getByRole("region", { name: "Archived" });
  fireEvent.click(within(archived).getByRole("button", { name: /old-change/ }));
  expect(
    await screen.findByRole("heading", { name: "Archived proposal" }),
  ).toBeInTheDocument();
  stateFails = false;
  fireEvent.click(within(current).getByRole("button", { name: "Retry" }));
  expect(
    await within(current).findByRole("link", { name: /change-a/ }),
  ).toBeInTheDocument();
  cleanup();

  setup({
    state: defaultState,
    requestOverride: (url) =>
      url.pathname === `${base}/archive`
        ? json({ code: "boom", title: "Archive failed" }, 500)
        : undefined,
    responses: {
      [activePath("change-a")]: detail({ name: "change-a" }),
      [artifactPath(activePath("change-a"), "proposal")]: {
        path: "proposal.md",
        text: "# Active proposal",
      },
    },
  });
  const archiveRegion = await screen.findByRole("region", {
    name: "Archived",
  });
  expect(await within(archiveRegion).findByRole("alert")).toHaveTextContent(
    "Archive failed",
  );
  expect(
    within(screen.getByRole("region", { name: "Current" })).getByRole("link", {
      name: /change-a/,
    }),
  ).toHaveAttribute("href", "#/projects/project-a/openspec/changes/change-a");
});

it("resizes, remembers and resets the navigator width through the separator", () => {
  setup();
  const separator = screen.getByRole("separator", {
    name: "Resize OpenSpec changes",
  });
  expect(screen.getByRole("complementary", { name: "Changes" })).toHaveClass(
    "openspec-nav-pane",
  );
  expect(screen.getByRole("region", { name: "OpenSpec" })).toHaveClass(
    "openspec-detail-pane",
  );
  fireEvent.keyDown(separator, { key: "ArrowRight" });
  expect(separator).toHaveAttribute("aria-valuenow", "276");
  expect(window.localStorage.getItem(OPENSPEC_NAV_WIDTH_KEY)).toBe("276");
  cleanup();

  setup();
  expect(
    screen.getByRole("separator", { name: "Resize OpenSpec changes" }),
  ).toHaveAttribute("aria-valuenow", "276");
  fireEvent.keyDown(
    screen.getByRole("separator", { name: "Resize OpenSpec changes" }),
    { key: "Home" },
  );
  expect(
    screen.getByRole("separator", { name: "Resize OpenSpec changes" }),
  ).not.toHaveAttribute("aria-valuenow");
  expect(window.localStorage.getItem(OPENSPEC_NAV_WIDTH_KEY)).toBeNull();
});

it("renders metadata, artifact tabs, delta selection, copy and refresh", async () => {
  const user = userEvent.setup();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  const changeName = "change-a";
  const changePath = activePath(changeName);
  const { fetch } = setup({
    responses: {
      [changePath]: detail({
        name: changeName,
        goal: "Ship the project view",
        created: "2026-12-09",
        completed_tasks: 1,
        total_tasks: 2,
        delta_capabilities: ["alpha", "beta"],
        artifacts: [
          { id: "proposal", present: true, status: "done" },
          { id: "specs", present: true, status: "done" },
          { id: "design", present: false, status: "pending" },
          { id: "tasks", present: true, status: "done" },
        ],
      }),
      [artifactPath(changePath, "proposal")]: {
        path: "proposal.md",
        text: "# Proposal body",
      },
      [artifactPath(changePath, "tasks")]: {
        path: "tasks.md",
        text: "# Tasks body",
      },
      [deltaPath(changePath, "alpha")]: {
        path: "specs/alpha/spec.md",
        text: "# Alpha spec",
      },
      [deltaPath(changePath, "beta")]: {
        path: "specs/beta/spec.md",
        text: "# Beta spec",
      },
    },
    changeName,
  });
  expect(
    await screen.findByRole("heading", { name: "change-a" }),
  ).toBeInTheDocument();
  expect(await screen.findByText("Schema: spec-driven")).toBeInTheDocument();
  expect(screen.getByText("Goal: Ship the project view")).toBeInTheDocument();
  expect(screen.getByText("Created 2026-12-09")).toBeInTheDocument();
  expect(screen.getByText("1 of 2 tasks")).toBeInTheDocument();
  expect(
    screen.getByText("CLI 2.5.0 (supported >=2.5.0 <2.6.0)"),
  ).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: /Design/ })).toBeDisabled();
  expect(screen.getByRole("tab", { name: /Design/ })).toHaveAttribute(
    "title",
    "Design: pending",
  );
  expect(screen.getByRole("tab", { name: /Proposal.*done/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  expect(
    screen
      .getByRole("tab", { name: /Proposal.*done/ })
      .querySelector(".openspec-artifact-status-icon .material-symbol"),
  ).not.toBeNull();
  expect(
    screen.getByRole("tab", { name: /Proposal/ }).querySelector(".badge"),
  ).toBeNull();
  expect(
    screen.getByRole("tab", { name: /Design/ }).querySelector(".badge"),
  ).toHaveTextContent("pending");
  expect(
    await screen.findByRole("heading", { name: "Proposal body" }),
  ).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Copy change link" }));
  await waitFor(() => expect(writeText).toHaveBeenCalled());
  const copied = String(writeText.mock.calls[0][0]);
  const hash = copied.slice(copied.indexOf("#"));
  expect(resolveRoute(hash)).toEqual({
    name: "project-workspace",
    projectId,
    tab: "openspec",
    changeName,
  });
  expect(await screen.findByText("Change link copied.")).toBeInTheDocument();

  const proposalCalls = fetch.mock.calls.filter(
    ([request]) =>
      new URL(request.url).pathname === artifactPath(changePath, "proposal"),
  ).length;
  await user.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() =>
    expect(
      fetch.mock.calls.filter(
        ([request]) =>
          new URL(request.url).pathname ===
          artifactPath(changePath, "proposal"),
      ).length,
    ).toBeGreaterThan(proposalCalls),
  );

  await user.click(screen.getByRole("tab", { name: /Specs/ }));
  expect(
    await screen.findByRole("heading", { name: "Alpha spec" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "alpha" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await user.click(screen.getByRole("button", { name: "beta" }));
  expect(
    await screen.findByRole("heading", { name: "Beta spec" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "beta" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

it("preserves the selected delta capability across changes and falls back to the first", async () => {
  const user = userEvent.setup();
  const changeA = activePath("change-a");
  const changeB = activePath("change-b");
  const changeC = activePath("change-c");
  const { rerender } = setup({
    changeName: "change-a",
    responses: {
      [changeA]: detail({
        name: "change-a",
        delta_capabilities: ["alpha", "beta"],
      }),
      [changeB]: detail({
        name: "change-b",
        delta_capabilities: ["alpha", "beta"],
      }),
      [changeC]: detail({
        name: "change-c",
        delta_capabilities: ["alpha", "gamma"],
      }),
      [deltaPath(changeA, "alpha")]: {
        path: "specs/alpha/spec.md",
        text: "# Alpha A",
      },
      [deltaPath(changeA, "beta")]: {
        path: "specs/beta/spec.md",
        text: "# Beta A",
      },
      [deltaPath(changeB, "alpha")]: {
        path: "specs/alpha/spec.md",
        text: "# Alpha B",
      },
      [deltaPath(changeB, "beta")]: {
        path: "specs/beta/spec.md",
        text: "# Beta B",
      },
      [deltaPath(changeC, "alpha")]: {
        path: "specs/alpha/spec.md",
        text: "# Alpha C",
      },
      [deltaPath(changeC, "gamma")]: {
        path: "specs/gamma/spec.md",
        text: "# Gamma C",
      },
    },
  });
  expect(
    await screen.findByRole("heading", { name: "change-a" }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name: /Specs/ }));
  expect(
    await screen.findByRole("heading", { name: "Alpha A" }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "beta" }));
  expect(
    await screen.findByRole("heading", { name: "Beta A" }),
  ).toBeInTheDocument();

  rerender({ changeName: "change-b" });
  expect(
    await screen.findByRole("heading", { name: "change-b" }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", { name: "Beta B" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "beta" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: "alpha" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );

  rerender({ changeName: "change-c" });
  expect(
    await screen.findByRole("heading", { name: "change-c" }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", { name: "Alpha C" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "alpha" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: "gamma" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(screen.queryByText("Loading change…")).not.toBeInTheDocument();
});

it("shows skipped and missing artifacts without sending unavailable reads", async () => {
  const user = userEvent.setup();
  const changePath = activePath("change-a");
  const { fetch } = setup({
    responses: {
      [changePath]: detail({
        name: "change-a",
        skip_specs: true,
        artifacts: [
          { id: "proposal", present: false, status: "pending" },
          { id: "specs", present: false, status: "skipped" },
          { id: "design", present: false, status: "pending" },
          { id: "tasks", present: false, status: "pending" },
        ],
      }),
    },
    changeName: "change-a",
  });
  expect(
    await screen.findByRole("heading", { name: "change-a" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("tabpanel", { name: /Proposal/ })).toHaveTextContent(
    "pending",
  );
  const specsTab = screen.getByRole("tab", { name: /Specs.*skipped/ });
  expect(
    specsTab.querySelector(".openspec-artifact-status-icon .material-symbol"),
  ).not.toBeNull();
  expect(specsTab.querySelector(".badge")).toBeNull();
  await user.click(specsTab);
  expect(screen.getByRole("tabpanel", { name: /Specs/ })).toHaveTextContent(
    "skipped",
  );
  expect(
    fetch.mock.calls.some(([request]) =>
      new URL(request.url).pathname.includes("/artifacts/"),
    ),
  ).toBe(false);
});

it("renders readable safe Markdown and wide content in the reader", async () => {
  const changePath = activePath("change-a");
  setup({
    responses: {
      [changePath]: detail({ name: "change-a" }),
      [artifactPath(changePath, "proposal")]: {
        path: "proposal.md",
        text: [
          "# Safe",
          "",
          '<script>alert("x")</script>',
          "![remote](https://example.test/a.png)",
          "[bad](javascript:alert(1)) [good](https://example.test/path)",
          "",
          "| A | B |",
          "| --- | --- |",
          "| wide | table |",
          "",
          "~~~text",
          "long code line",
          "~~~",
        ].join("\n"),
      },
    },
    changeName: "change-a",
  });
  const heading = await screen.findByRole("heading", { name: "Safe" });
  const reader = heading.closest(".openspec-reader") as HTMLElement;
  expect(reader).not.toBeNull();
  expect(reader.querySelector("script, img")).toBeNull();
  expect(reader.querySelector('a[href^="javascript:"]')).toBeNull();
  expect(
    reader.querySelector("a[href='https://example.test/path']"),
  ).toHaveAttribute("target", "_blank");
  expect(reader.querySelector(".markdown-table table")).not.toBeNull();
  expect(reader.querySelector(".code-block pre")).toHaveTextContent(
    "long code line",
  );
});

it("normalizes paired task markers and renders tasks once with headings and nesting", async () => {
  const user = userEvent.setup();
  const changePath = activePath("change-a");
  const tasksText = [
    "# Implementation",
    "",
    "## Phase one",
    "",
    "- [~] Unknown marker",
    "  - [x] Nested done",
    "  - [ ] Nested open",
    "- [] Empty marker",
    "- Plain note",
  ].join("\n");
  expect(
    normalizeTaskMarkdown(tasksText, [
      { line: 5, completed: false },
      { line: 6, completed: true },
      { line: 7, completed: false },
      { line: 8, completed: false },
    ]),
  ).toContain("- [ ] Unknown marker");
  const { fetch } = setup({
    responses: {
      [changePath]: detail({
        name: "change-a",
        completed_tasks: 1,
        total_tasks: 4,
        delta_capabilities: ["alpha"],
        tasks: [
          { text: "Unknown marker", completed: false, line: 5 },
          { text: "Nested done", completed: true, line: 6 },
          { text: "Nested open", completed: false, line: 7 },
          { text: "Empty marker", completed: false, line: 8 },
        ],
      }),
      [artifactPath(changePath, "tasks")]: {
        path: "tasks.md",
        text: tasksText,
      },
      [artifactPath(changePath, "design")]: {
        path: "design.md",
        text: "# Design body",
      },
      [deltaPath(changePath, "alpha")]: {
        path: "specs/alpha/spec.md",
        text: "# Alpha delta",
      },
    },
    changeName: "change-a",
  });
  expect(await screen.findByText("1 of 4 tasks")).toBeInTheDocument();
  expect(screen.queryByText("Unknown marker")).not.toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name: /Tasks/ }));
  expect(
    await screen.findByRole("heading", { name: "Implementation" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Phase one" }),
  ).toBeInTheDocument();
  const checkboxes = Array.from(
    document.querySelectorAll<HTMLInputElement>(
      ".openspec-artifact input[type='checkbox']",
    ),
  );
  expect(checkboxes).toHaveLength(4);
  expect(checkboxes.map((box) => box.checked)).toEqual([
    false,
    true,
    false,
    false,
  ]);
  expect(checkboxes.every((box) => box.disabled)).toBe(true);
  expect(document.querySelector(".openspec-artifact ul ul")).not.toBeNull();
  expect(screen.getByText("Plain note")).toBeInTheDocument();

  await user.click(screen.getByRole("tab", { name: /Design/ }));
  expect(
    await screen.findByRole("heading", { name: "Design body" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("Unknown marker")).not.toBeInTheDocument();
  expect(
    document.querySelectorAll(".openspec-artifact input[type='checkbox']"),
  ).toHaveLength(0);

  await user.click(screen.getByRole("tab", { name: /Specs/ }));
  expect(
    await screen.findByRole("heading", { name: "Alpha delta" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("Unknown marker")).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalled();
});

it("lists linked board tasks with roles and navigates without a turn", async () => {
  const user = userEvent.setup();
  const cardHref = (id: string) =>
    routeHref({
      name: "project-workspace",
      projectId,
      tab: "board",
      cardId: id,
    });
  const { fetch } = setup({
    capabilities: [
      "projects",
      "openspec",
      "project-kanban-board",
      "task-artifact-references",
    ],
    cardHref,
    responses: {
      [activePath("add-greeting")]: detail({ name: "add-greeting" }),
      [artifactPath(activePath("add-greeting"), "proposal")]: {
        path: "proposal.md",
        text: "# Active proposal",
      },
      [`${boardBase}/openspec/tasks`]: {
        items: [
          {
            card_id: "card-1",
            title: "Verify greeting",
            column_id: "done",
            roles: ["input", "result"],
            result_ids: ["result-1", "result-2"],
          },
        ],
      },
    },
    changeName: "add-greeting",
  });

  await screen.findByRole("heading", { name: "Active proposal" });
  await user.click(
    await screen.findByRole("button", {
      name: ui.linkedBoardTasksCount(1),
    }),
  );
  const link = screen.getByRole("link", { name: "Verify greeting" });
  expect(link).toHaveAttribute(
    "href",
    routeHref({
      name: "project-workspace",
      projectId,
      tab: "board",
      cardId: "card-1",
    }),
  );
  expect(screen.getByText(ui.linkedBoardTaskRoleInput)).toBeInTheDocument();
  expect(screen.getByText(ui.linkedBoardTaskRoleResult)).toBeInTheDocument();
  expect(screen.getByText(ui.linkedBoardTaskResults(2))).toBeInTheDocument();
  expect(
    screen.getByText(ui.linkedBoardTaskColumn("done")),
  ).toBeInTheDocument();
  expect(
    fetch.mock.calls.some(
      ([request]) =>
        new URL(request.url).pathname === `${boardBase}/openspec/tasks`,
    ),
  ).toBe(true);
});

it("does not request reverse board tasks without the artifact capability", async () => {
  const { fetch } = setup({
    responses: {
      [activePath("add-greeting")]: detail({ name: "add-greeting" }),
      [artifactPath(activePath("add-greeting"), "proposal")]: {
        path: "proposal.md",
        text: "# Active proposal",
      },
    },
    changeName: "add-greeting",
    cardHref: (id: string) => `#/cards/${id}`,
  });

  await screen.findByRole("heading", { name: "Active proposal" });
  expect(
    fetch.mock.calls.some(
      ([request]) =>
        new URL(request.url).pathname === `${boardBase}/openspec/tasks`,
    ),
  ).toBe(false);
  expect(
    screen.queryByRole("button", { name: /Linked tasks/ }),
  ).not.toBeInTheDocument();
});
