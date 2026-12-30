// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { type ProjectWorkspaceRoute, resolveRoute } from "../../app/routes";
import { ProjectWorkspace } from "./ProjectWorkspace";

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects", "project-kanban-board", "openspec"],
  active_workspace_id: "workspace-a",
};
const project = {
  id: "p",
  name: "Project Atlas",
  workspace_id: "workspace-a",
  directory: "atlas",
  board_enabled: true,
  openspec_enabled: true,
};

function setup(
  hash: string,
  options: {
    workspace?: string;
    boardEnabled?: boolean;
    unavailable?: boolean;
    openspecEnabled?: boolean;
    directory?: string | null;
    capabilities?: string[];
  } = {},
) {
  window.history.replaceState(null, "", hash);
  const workspace = options.workspace ?? project.workspace_id;
  const detailPath = `/v1/workspaces/${workspace}/projects/${project.id}`;
  const fetch = vi.fn(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === detailPath) {
      if (options.unavailable)
        return Response.json({ code: "project_not_found" }, { status: 404 });
      return Response.json({
        ...project,
        workspace_id: workspace,
        board_enabled: options.boardEnabled ?? true,
        openspec_enabled: options.openspecEnabled ?? true,
        directory:
          options.directory === undefined
            ? project.directory
            : options.directory,
      });
    }
    if (path === `${detailPath}/openspec`)
      return Response.json({
        compatibility: { supported: true, supported_range: ">=2.5.0 <2.6.0" },
        changes: [],
        actions: [
          {
            id: "apply",
            label: "Apply",
            command: "/opsx-apply",
            available: true,
          },
        ],
      });
    if (path === `${detailPath}/openspec/archive`)
      return Response.json({ changes: [] });
    if (path === `${detailPath}/openspec/changes/add-greeting`)
      return Response.json({
        name: "add-greeting",
        created: "2026-12-09",
        artifacts: [{ id: "proposal", status: "done", present: true }],
        tasks: [],
        delta_capabilities: [],
        completed_tasks: 0,
        total_tasks: 0,
        skip_specs: false,
      });
    if (
      path === `${detailPath}/openspec/changes/add-greeting/artifacts/proposal`
    )
      return Response.json({
        path: "proposal.md",
        text: "# Greeting proposal",
      });
    if (path.endsWith("/board"))
      return Response.json({
        project_id: project.id,
        columns: [{ id: "backlog", role: "backlog", label: "Backlog" }],
        cards: [
          {
            id: "card",
            title: "Deep-linked card",
            column_id: "backlog",
            description: null,
            taker: null,
          },
        ],
        transitions: [],
      });
    if (path === `${detailPath}/board/cards/card`)
      return Response.json({
        id: "card",
        title: "Deep-linked card",
        column_id: "backlog",
        taker: null,
      });
    return Response.json({ items: [], next_cursor: null });
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <ProjectWorkspace
        route={resolveRoute(hash) as ProjectWorkspaceRoute}
        connection={{
          ...connection,
          active_workspace_id: workspace,
          capabilities: options.capabilities ?? connection.capabilities,
        }}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  return fetch;
}

beforeEach(() => {
  const data = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value),
  });
});

it.each([
  { openspecEnabled: false },
  { directory: null },
  { capabilities: ["projects", "project-kanban-board"] },
])("gates direct OpenSpec links without sending reads (%j)", async (options) => {
  const fetch = setup("#/projects/p/openspec/changes/add-greeting", options);
  await screen.findByText(/OpenSpec support is unavailable/);
  expect(
    screen.queryByRole("link", { name: "OpenSpec" }),
  ).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("opens a project change directly and only reads project resources", async () => {
  const fetch = setup("#/projects/p/openspec/changes/add-greeting");
  expect(
    await screen.findByRole("heading", { name: "Greeting proposal" }),
  ).toBeInTheDocument();
  expect(screen.getByText("Created 2026-12-09")).toBeInTheDocument();
  expect(
    screen.getByRole("searchbox", { name: "Filter changes" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("complementary", { name: "Changes" }),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Apply" }),
  ).not.toBeInTheDocument();
  expect(
    fetch.mock.calls.every(
      ([request]) =>
        request.method === "GET" &&
        new URL(request.url).pathname.startsWith(
          "/v1/workspaces/workspace-a/projects/p",
        ),
    ),
  ).toBe(true);
});

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "#/");
  vi.unstubAllGlobals();
});

it("restores a successful visit after a reload and scopes it to the workspace", async () => {
  setup("#/projects/p/sessions");
  const tabs = await screen.findByRole("navigation", { name: "Project tabs" });
  expect(
    within(tabs)
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual(["Board", "Sessions", "OpenSpec"]);
  expect(within(tabs).getByRole("link", { name: "Sessions" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  cleanup();
  setup("#/projects/p/workspace");
  await waitFor(() =>
    expect(window.location.hash).toBe("#/projects/p/sessions"),
  );
  cleanup();
  setup("#/projects/p/workspace", { workspace: "workspace-b" });
  await waitFor(() => expect(window.location.hash).toBe("#/projects/p/board"));
});

it("falls back from a disabled saved tab without requesting the disabled board", async () => {
  setup("#/projects/p/board");
  await screen.findByRole("heading", { name: "Backlog" });
  cleanup();
  const fetch = setup("#/projects/p/workspace", { boardEnabled: false });
  await waitFor(() =>
    expect(window.location.hash).toBe("#/projects/p/sessions"),
  );
  expect(fetch).toHaveBeenCalledTimes(1);
  cleanup();
  const directFetch = setup("#/projects/p/board", { boardEnabled: false });
  expect(
    await screen.findByText("Project board unavailable."),
  ).toBeInTheDocument();
  expect(window.location.hash).toBe("#/projects/p/board");
  expect(directFetch).toHaveBeenCalledTimes(1);
});

it("resolves a card from a direct address and hides tabs for an inaccessible project", async () => {
  setup("#/projects/p/board/cards/card");
  expect(
    await screen.findByRole("heading", { name: "Deep-linked card" }),
  ).toBeInTheDocument();
  cleanup();
  const fetch = setup("#/projects/p/board/cards/card", { unavailable: true });
  expect(
    await screen.findByText(
      "This project is not available in the active workspace.",
    ),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("navigation", { name: "Project tabs" }),
  ).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(1);
});
