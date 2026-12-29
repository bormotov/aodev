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
import { afterEach, expect, it, vi } from "vitest";
import { Projects } from "./Projects";
import { projectDetailKey } from "./useProjects";

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects"],
  active_workspace_id: "workspace-a",
};
const research = {
  id: "p1",
  workspace_id: "workspace-a",
  name: "Research",
  directory: "src/research",
};
const design = { ...research, id: "p2", name: "Design", directory: null };

function problem(status: number, code: string, title: string) {
  return Response.json(
    { status, code, title },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );
}

function setup(
  fetch: (request: Request) => Promise<Response>,
  capabilities = connection.capabilities,
  selectedProjectId?: string,
) {
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <Projects
        connection={{ ...connection, capabilities }}
        onUnauthorized={vi.fn()}
        selectedProjectId={selectedProjectId}
      />
    </QueryClientProvider>,
  );
  return cache;
}

it("resolves a deep-linked project from a later page and filters by directory", async () => {
  const fetch = vi.fn(async (request: Request) => {
    const cursor = new URL(request.url).searchParams.get("cursor");
    return cursor
      ? Response.json({ items: [design], next_cursor: null })
      : Response.json({ items: [research], next_cursor: "next" });
  });
  setup(fetch, connection.capabilities, "p2");
  const detail = await screen.findByRole("textbox", { name: "Project name" });
  expect(detail).toHaveValue("Design");
  expect(
    fetch.mock.calls.map(([request]) =>
      new URL(request.url).searchParams.get("cursor"),
    ),
  ).toEqual([null, "next"]);

  fireEvent.change(screen.getByRole("searchbox", { name: "Filter projects" }), {
    target: { value: "src/research" },
  });
  expect(screen.getByRole("link", { name: /Research/ })).toBeVisible();
  expect(screen.queryByRole("link", { name: /Design/ })).toBeNull();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("distinguishes loading, list failure and empty results", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockImplementationOnce(async () =>
      Response.json({ items: [], next_cursor: null }),
    );
  setup(fetch);
  expect(screen.getByRole("status")).toHaveTextContent("Loading projects");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not load projects.",
  );
  expect(screen.queryByText("No projects yet.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No projects yet.")).toBeVisible();
});

it("keeps edit and delete controls in the selected project details", async () => {
  setup(async () => Response.json({ items: [research], next_cursor: null }));
  await screen.findByRole("link", { name: /Research/ });

  const list = screen.getByRole("list", { name: "Projects" });
  expect(within(list).queryByText("src/research")).toBeNull();
  expect(within(list).queryByRole("button")).toBeNull();
  expect(screen.queryByRole("button", { name: /Delete project/ })).toBeNull();

  fireEvent.click(within(list).getByRole("link", { name: /Research/ }));
  expect(screen.getByRole("textbox", { name: "Project name" })).toHaveValue(
    "Research",
  );
  expect(
    screen.getByRole("textbox", {
      name: /workspace-relative directory/i,
    }),
  ).toHaveValue("src/research");
  expect(
    screen.getByRole("button", { name: "Delete project “Research”" }),
  ).toBeVisible();
});

it("retries a failed next page using the same cursor and keeps existing rows", async () => {
  let pageAttempts = 0;
  const fetch = vi.fn(async (request: Request) => {
    const cursor = new URL(request.url).searchParams.get("cursor");
    if (!cursor)
      return Response.json({ items: [research], next_cursor: "next" });
    if (pageAttempts++ === 0) return new Response(null, { status: 503 });
    return Response.json({ items: [research, design], next_cursor: null });
  });
  setup(fetch);
  expect(await screen.findByText("Research")).toBeVisible();
  expect(screen.queryByText("src/research")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.getByText("Research")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Design")).toBeVisible();
  expect(screen.getAllByText("Research")).toHaveLength(1);
  expect(
    fetch.mock.calls.map(([request]) =>
      new URL(request.url).searchParams.get("cursor"),
    ),
  ).toEqual([null, "next", "next"]);
});

it("creates a directoryless project and refreshes the list using the returned data", async () => {
  let items: (typeof design)[] = [];
  const requests: unknown[] = [];
  const fetch = vi.fn(async (request: Request) => {
    if (request.method === "GET")
      return Response.json({ items, next_cursor: null });
    requests.push(await request.json());
    items = [design];
    return Response.json(design, { status: 201 });
  });
  const cache = setup(fetch);
  await screen.findByText("No projects yet.");
  const create = screen.getByRole("button", { name: "Create project" });
  fireEvent.click(create);
  const name = screen.getByRole("textbox", { name: "Project name" });
  expect(name).toHaveFocus();
  fireEvent.change(name, { target: { value: "  Design  " } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Design")).toBeVisible();
  await waitFor(() =>
    expect(document.activeElement).toHaveClass("project-detail"),
  );
  expect(requests).toEqual([{ name: "Design" }]);
  expect(
    fetch.mock.calls.filter(([request]) => request.method === "GET"),
  ).toHaveLength(2);
  expect(
    cache.getQueryData(
      projectDetailKey(connection.baseUrl, "workspace-a", "p2"),
    ),
  ).toEqual(design);
});

it("cancels project creation without sending a request", async () => {
  const fetch = vi.fn(async (_request: Request) =>
    Response.json({ items: [], next_cursor: null }),
  );
  setup(fetch);
  await screen.findByText("No projects yet.");
  fireEvent.click(screen.getByRole("button", { name: "Create project" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Project name" }), {
    target: { value: "Discarded" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(
    screen.getByText("Select a project from the list to see its settings."),
  ).toBeVisible();
  expect(fetch.mock.calls.map(([request]) => request.method)).toEqual(["GET"]);
});

it("patches only the changed name or the cleared directory", async () => {
  let item = { ...research, directory: research.directory as string | null };
  const patches: unknown[] = [];
  setup(async (request) => {
    if (request.method === "GET")
      return Response.json({ items: [item], next_cursor: null });
    expect(request.method).toBe("PATCH");
    expect(new URL(request.url).pathname).toBe(
      "/v1/workspaces/workspace-a/projects/p1",
    );
    expect(request.headers.get("content-type")).toBe(
      "application/merge-patch+json",
    );
    const patch = await request.json();
    patches.push(patch);
    item = { ...item, ...patch };
    return Response.json(item);
  });
  fireEvent.click(await screen.findByRole("link", { name: /Research/ }));
  fireEvent.change(screen.getByRole("textbox", { name: "Project name" }), {
    target: { value: "Research Lab" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByRole("link", { name: /Research Lab/ }),
  ).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("textbox", { name: "Project name" })).toBeEnabled(),
  );
  fireEvent.change(
    screen.getByRole("textbox", { name: /workspace-relative directory/i }),
    {
      target: { value: "" },
    },
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByText("src/research")).toBeNull());
  expect(patches).toEqual([{ name: "Research Lab" }, { directory: null }]);
});

it("shows all project sessions and only Skills scoped to the selected project", async () => {
  const capabilities = ["projects", "sessions", "project-skill-catalog"];
  setup(async (request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/sessions"))
      return Response.json({
        items: [
          { id: "old", title: "Older session", project_id: "p1" },
          { id: "untitled", title: "", project_id: "p1" },
        ],
        next_cursor: null,
      });
    if (url.pathname.endsWith("/skill-catalog"))
      return Response.json({
        items: [
          {
            id: "right",
            name: "Project guide",
            origin: "project",
            scope_id: "p1",
          },
          {
            id: "other",
            name: "Other project",
            origin: "project",
            scope_id: "p2",
          },
          {
            id: "workspace",
            name: "Workspace guide",
            origin: "workspace",
            scope_id: "workspace-a",
          },
        ],
        next_cursor: null,
      });
    return Response.json({ items: [research], next_cursor: null });
  }, capabilities);
  await screen.findByText("Research");
  fireEvent.click(await screen.findByRole("link", { name: /Research/ }));
  expect(await screen.findByText("Older session")).toBeVisible();
  expect(screen.getByText("Untitled")).toBeVisible();
  expect(screen.getByText("Project guide")).toBeVisible();
  expect(screen.queryByText("Other project")).toBeNull();
  expect(screen.queryByText("Workspace guide")).toBeNull();
});

it("retains entered values for an invalid directory and a duplicate name", async () => {
  const requests: unknown[] = [];
  setup(async (request) => {
    if (request.method === "GET")
      return Response.json({ items: [research], next_cursor: null });
    requests.push(await request.json());
    return requests.length === 1
      ? problem(
          400,
          "validation_error",
          "Directory must be inside the workspace",
        )
      : problem(409, "project_name_conflict", "Project name conflict");
  });
  await screen.findByText("Research");
  fireEvent.click(screen.getByRole("button", { name: "Create project" }));
  const name = screen.getByRole("textbox", { name: "Project name" });
  const directory = screen.getByRole("textbox", {
    name: /workspace-relative directory/i,
  });
  fireEvent.change(name, { target: { value: "Research" } });
  fireEvent.change(directory, { target: { value: "../outside" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Directory must be inside the workspace",
  );
  expect(name).toHaveValue("Research");
  expect(directory).toHaveValue("../outside");
  fireEvent.change(directory, { target: { value: "src/research" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Project name conflict",
    ),
  );
  expect(name).toHaveValue("Research");
  expect(directory).toHaveValue("src/research");
  expect(requests).toEqual([
    { name: "Research", directory: "../outside" },
    { name: "Research", directory: "src/research" },
  ]);
});

it("requires named confirmation, restores focus on cancel, and refreshes after deletion", async () => {
  let items = [research, design];
  const fetch = vi.fn(async (request: Request) => {
    if (request.method === "GET")
      return Response.json({ items, next_cursor: null });
    expect(request.method).toBe("DELETE");
    expect(new URL(request.url).pathname).toBe(
      "/v1/workspaces/workspace-a/projects/p1",
    );
    items = [design];
    return new Response(null, { status: 204 });
  });
  setup(fetch);
  fireEvent.click(await screen.findByRole("link", { name: /Research/ }));
  const trigger = await screen.findByRole("button", {
    name: "Delete project “Research”",
  });
  const actions = trigger.closest(".final-actions") as HTMLElement;
  expect(
    within(actions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Save", "Delete", "Cancel"]);
  expect(within(actions).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(trigger);
  const dialog = screen.getByRole("dialog", { name: "Delete project" });
  expect(dialog).toHaveAccessibleDescription(
    "Delete “Research” from this workspace?",
  );
  const cancel = within(dialog).getByRole("button", { name: "Cancel" });
  expect(cancel).toHaveFocus();
  fireEvent.click(cancel);
  await waitFor(() => expect(trigger).toHaveFocus());
  expect(fetch.mock.calls.map(([request]) => request.method)).toEqual(["GET"]);
  fireEvent.click(trigger);
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }),
  );
  await waitFor(() => expect(screen.queryByText("Research")).toBeNull());
  expect(screen.getByText("Design")).toBeVisible();
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: "Create project" }),
    ).toHaveFocus(),
  );
  expect(fetch.mock.calls.map(([request]) => request.method)).toEqual([
    "GET",
    "DELETE",
    "GET",
  ]);
});

it("keeps a project with sessions and explains why deletion failed", async () => {
  const fetch = vi.fn(async (request: Request) =>
    request.method === "DELETE"
      ? problem(409, "project_in_use", "Project still has sessions")
      : Response.json({ items: [research], next_cursor: null }),
  );
  setup(fetch);
  fireEvent.click(await screen.findByRole("link", { name: /Research/ }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Delete project “Research”" }),
  );
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This project still has sessions and cannot be deleted.",
  );
  expect(screen.getByText("Research")).toBeVisible();
  expect(fetch.mock.calls.map(([request]) => request.method)).toEqual([
    "GET",
    "DELETE",
  ]);
});

it("keeps settings available and hides board options on older servers", async () => {
  const fetch = vi.fn(async (_request: Request) =>
    Response.json({
      items: [{ ...research, board_enabled: true }],
      next_cursor: null,
    }),
  );
  setup(fetch);
  fireEvent.click(await screen.findByRole("link", { name: /Research/ }));
  expect(screen.getByRole("textbox", { name: "Project name" })).toBeEnabled();
  expect(
    screen.queryByRole("switch", { name: "Enable Kanban board" }),
  ).toBeNull();
  expect(screen.queryByRole("link", { name: /open board/i })).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("enables and disables OpenSpec through project settings", async () => {
  let project = {
    ...research,
    board_enabled: false,
    openspec_enabled: false,
  };
  const patches: unknown[] = [];
  const fetch = vi.fn(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (request.method === "GET" && path.endsWith("/openspec")) {
      return Response.json({
        compatibility: {
          supported: true,
          version: "2.5.0",
          install_scope: "standalone",
          supported_range: ">=2.5.0 <2.6.0",
        },
        changes: [],
        actions: [],
      });
    }
    if (request.method === "GET") {
      return Response.json({ items: [project], next_cursor: null });
    }
    expect(request.method).toBe("PATCH");
    const patch = await request.json();
    patches.push(patch);
    project = { ...project, ...patch };
    return Response.json(project);
  });
  setup(fetch, ["projects", "openspec"]);
  fireEvent.click(await screen.findByRole("link", { name: /Research/ }));
  const enabled = screen.getByRole("switch", {
    name: "Enable OpenSpec support",
  });
  expect(enabled).not.toBeChecked();
  fireEvent.click(enabled);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(enabled).toBeEnabled());
  expect(
    screen.getByRole("switch", { name: "Enable OpenSpec support" }),
  ).toBeChecked();
  expect(
    await screen.findByText("CLI 2.5.0 (supported >=2.5.0 <2.6.0)"),
  ).toBeVisible();
  fireEvent.click(
    screen.getByRole("switch", { name: "Enable OpenSpec support" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(patches).toEqual([
      { openspec_enabled: true },
      { openspec_enabled: false },
    ]),
  );
});

it("enables and disables a directoryless board through project settings", async () => {
  let project = { ...design, board_enabled: false };
  const patches: unknown[] = [];
  const fetch = vi.fn(async (request: Request) => {
    if (request.method === "GET") {
      return Response.json({ items: [project], next_cursor: null });
    }
    expect(request.method).toBe("PATCH");
    const patch = await request.json();
    patches.push(patch);
    project = { ...project, ...patch };
    return Response.json(project);
  });
  setup(fetch, ["projects", "project-kanban-board"]);
  const projectLink = await screen.findByRole("link", { name: /Design/ });
  expect(screen.queryByRole("link", { name: /open board/i })).toBeNull();
  fireEvent.click(projectLink);
  const enabled = screen.getByRole("switch", { name: "Enable Kanban board" });
  expect(enabled).not.toBeChecked();
  expect(screen.getByRole("textbox", { name: "Project name" })).toBeEnabled();
  fireEvent.click(enabled);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(enabled).toBeEnabled());
  expect(screen.queryByRole("link", { name: /open board/i })).toBeNull();
  expect(
    screen.getByRole("switch", { name: "Enable Kanban board" }),
  ).toBeChecked();
  fireEvent.click(screen.getByRole("switch", { name: "Enable Kanban board" }));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(patches).toEqual([
      { board_enabled: true },
      { board_enabled: false },
    ]),
  );
  expect(
    fetch.mock.calls.every(
      ([request]) => !new URL(request.url).pathname.endsWith("/board"),
    ),
  ).toBe(true);
});
