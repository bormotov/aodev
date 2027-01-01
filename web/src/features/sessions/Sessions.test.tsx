// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import session from "../../../../api/examples/session.example.json";
import { text as ui } from "../../strings";
import { Sessions } from "./Sessions";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    PATCH: mocks.patch,
    DELETE: mocks.del,
  }),
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
};
function renderSessions(
  activeConnection: typeof connection = connection,
  selected = "",
  agentsAvailable = true,
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const onSelect = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={activeConnection}
        selected={selected}
        onSelect={onSelect}
        onUnauthorized={() => {}}
        agentsAvailable={agentsAvailable}
      />
    </QueryClientProvider>,
  );
  return { onSelect };
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) =>
      path === "/backends"
        ? { data: { backends: [{ id: "stub", kind: "stub" }] } }
        : {
            data: options?.params?.query?.cursor
              ? {
                  items: [
                    {
                      ...session,
                      updated_at: new Date().toISOString(),
                      id: "second",
                      title: "Second",
                    },
                  ],
                  next_cursor: null,
                }
              : { items: [session], next_cursor: "next" },
          },
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("loads subsequent pages and links to new chat", async () => {
  renderSessions();
  expect(await screen.findByText(session.title)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Second")).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "New chat" }).getAttribute("href"),
  ).toBe("#/new");
});

it("orders New chat, Sessions, search, and project-grouped session rows", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? { data: { items: [], next_cursor: null } }
      : { data: { items: [session], next_cursor: null } },
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const { container } = render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={projectConnection}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  await screen.findByText(session.title);
  const navigation = container.querySelector(".session-nav");
  expect(navigation).not.toBeNull();
  const children = Array.from(navigation?.children ?? []);
  expect(children[0]).toHaveTextContent("New chat");
  expect(children[1]).toHaveTextContent("Sessions");
  expect(children[2]).toHaveTextContent("Filter sessions");
  expect(children[3]).toHaveClass("session-groups");
  expect(children[children.length - 1]).toHaveClass("session-groups");
  expect(screen.queryByRole("link", { name: "Projects" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Agents" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Skills" })).toBeNull();
});

it("loads all sessions and every project page without a project filter", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) => {
      if (path === "/workspaces/{workspace_id}/projects")
        return options?.params?.query?.cursor === "next-projects"
          ? {
              data: {
                items: [{ id: "p2", name: "Second project" }],
                next_cursor: null,
              },
            }
          : {
              data: {
                items: [{ id: "p1", name: "First project" }],
                next_cursor: "next-projects",
              },
            };
      return {
        data: {
          items: [
            {
              ...session,
              updated_at: new Date().toISOString(),
              id: "project-session",
              title: "Project chat",
              project_id: "p1",
            },
          ],
          next_cursor: null,
        },
      };
    },
  );
  renderSessions(projectConnection);
  expect(await screen.findByText("Project chat")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "First project" })).toBeTruthy();
  expect(
    await screen.findByRole("heading", { name: "Second project" }),
  ).toBeTruthy();
  expect(mocks.get).toHaveBeenCalledWith("/sessions", {
    params: { query: {} },
  });
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects",
    expect.objectContaining({
      params: expect.objectContaining({ query: { cursor: "next-projects" } }),
    }),
  );
});

it("keeps loaded sessions navigable when project choices fail and retries", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  let projectsFail = true;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/workspaces/{workspace_id}/projects")
      return projectsFail
        ? { response: { ok: false, status: 500 } }
        : {
            data: {
              items: [{ id: "p1", name: "Research" }],
              next_cursor: null,
            },
          };
    return {
      data: {
        items: [
          {
            ...session,
            updated_at: new Date().toISOString(),
            id: "project-session",
            title: "Project chat",
            project_id: "p1",
          },
        ],
        next_cursor: null,
      },
    };
  });
  renderSessions(projectConnection);
  expect(await screen.findByText("Project chat")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "p1" })).toBeTruthy();
  await screen.findByText(ui.projectsLoadError);
  projectsFail = false;
  await userEvent
    .setup()
    .click(screen.getByRole("button", { name: /^Retry$/ }));
  expect(await screen.findByRole("heading", { name: "Research" })).toBeTruthy();
});

it("gates New chat on agent capability", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={connection}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
        agentsAvailable={false}
      />
    </QueryClientProvider>,
  );
  expect(screen.queryByRole("link", { name: "New chat" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Agents" })).toBeNull();
});

it("renames via the row overflow menu and explains busy deletion", async () => {
  const user = userEvent.setup();
  renderSessions();
  vi.spyOn(window, "prompt").mockReturnValue("New title");
  mocks.patch.mockResolvedValue({ response: { ok: true } });
  await user.click(await screen.findByRole("button", { name: /More actions/ }));
  await screen.findByRole("menuitem", { name: "Rename" });
  await user.click(screen.getByRole("menuitem", { name: "Rename" }));
  await waitFor(() => expect(mocks.patch).toHaveBeenCalled());
  mocks.del.mockResolvedValue({ response: { ok: false, status: 409 } });
  await user.click(await screen.findByRole("button", { name: /More actions/ }));
  await screen.findByRole("menuitem", { name: "Delete" });
  await user.click(screen.getByRole("menuitem", { name: "Delete" }));
  await user.click(screen.getByRole("button", { name: "Delete" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "running turn",
  );
});

it("cancels deletion without calling the API", async () => {
  const user = userEvent.setup();
  renderSessions();
  mocks.del.mockResolvedValue({ response: { ok: true } });
  await user.click(await screen.findByRole("button", { name: /More actions/ }));
  await screen.findByRole("menuitem", { name: "Delete" });
  await user.click(screen.getByRole("menuitem", { name: "Delete" }));
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(mocks.del).not.toHaveBeenCalled();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("shows an empty state", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { items: [], next_cursor: null },
  }));
  renderSessions();
  expect(await screen.findByText("No sessions yet.")).toBeTruthy();
});

it("groups loaded sessions by project, shows empty projects and filters rows", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  const alpha = {
    ...session,
    updated_at: new Date().toISOString(),
    id: "alpha",
    title: "Alpha chat",
    project_id: "p1",
  };
  const beta = {
    ...session,
    updated_at: new Date().toISOString(),
    id: "beta",
    title: "Beta chat",
    project_id: "p1",
  };
  const gamma = {
    ...session,
    updated_at: new Date().toISOString(),
    id: "gamma",
    title: "Gamma chat",
    project_id: null,
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? {
          data: {
            items: [
              { id: "p1", name: "Research" },
              { id: "p2", name: "Empty project" },
            ],
            next_cursor: null,
          },
        }
      : { data: { items: [alpha, beta, gamma], next_cursor: null } },
  );
  renderSessions(projectConnection);
  expect(await screen.findByText("Alpha chat")).toBeTruthy();
  expect(
    screen
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent),
  ).toEqual(["Research", "Empty project", "No project"]);
  expect(
    screen
      .getByRole("link", { name: "New session in Research" })
      .getAttribute("href"),
  ).toBe("#/new/p1");
  expect(
    screen
      .getByRole("link", { name: "New session in Empty project" })
      .getAttribute("href"),
  ).toBe("#/new/p2");
  const projectless = screen
    .getByRole("heading", { name: "No project" })
    .closest("section");
  expect(projectless).toHaveTextContent("Gamma chat");
  expect(projectless?.querySelector("a.project-new-chat")).toBeNull();

  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "Beta" },
  });
  expect(screen.getByText("Beta chat")).toBeTruthy();
  expect(screen.queryByText("Alpha chat")).toBeNull();
  expect(screen.getByRole("heading", { name: "Research" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Empty project" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "No project" })).toBeNull();
  expect(screen.getByText(/Only loaded sessions are searched/)).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "" },
  });
  expect(screen.getByRole("heading", { name: "Empty project" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "No project" })).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "no such session" },
  });
  expect(screen.getByText("No loaded sessions match.")).toBeTruthy();
});

it("keeps project disclosure, workspace, board and settings actions independent", async () => {
  const user = userEvent.setup();
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects", "project-kanban-board"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? {
          data: {
            items: [
              { id: "p1", name: "Alpha", board_enabled: true },
              { id: "p2", name: "Beta", board_enabled: false },
              { id: "p3", name: "Empty project", board_enabled: true },
            ],
            next_cursor: null,
          },
        }
      : {
          data: {
            items: [
              {
                ...session,
                id: "s1",
                title: "Alpha chat",
                project_id: "p1",
                updated_at: new Date().toISOString(),
              },
              {
                ...session,
                id: "s2",
                title: "Beta chat",
                project_id: "p2",
                updated_at: new Date().toISOString(),
              },
              {
                ...session,
                id: "s3",
                title: "Loose chat",
                project_id: null,
                updated_at: new Date().toISOString(),
              },
            ],
            next_cursor: null,
          },
        },
  );
  renderSessions(projectConnection);
  expect(await screen.findByText("Alpha chat")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Board for Beta" })).toBeNull();
  await user.click(screen.getByRole("link", { name: "Empty project" }));
  expect(window.location.hash).toBe("#/projects/p3/workspace");
  await user.click(
    screen.getByRole("link", { name: "Board for Empty project" }),
  );
  expect(window.location.hash).toBe("#/projects/p3/board");
  expect(
    screen.getByRole("button", { name: "Collapse Empty project" }),
  ).toHaveAttribute("aria-expanded", "true");
  expect(
    screen.getByRole("link", { name: "New session in Empty project" }),
  ).toHaveAttribute("href", "#/new/p3");
  await user.click(screen.getByRole("link", { name: "Board for Alpha" }));
  expect(window.location.hash).toBe("#/projects/p1/board");
  expect(
    screen.getByRole("button", { name: "Collapse Alpha" }),
  ).toHaveAttribute("aria-expanded", "true");
  await user.click(
    screen.getByRole("button", { name: "Project actions for Alpha" }),
  );
  await user.click(
    await screen.findByRole("menuitem", { name: /Project settings/ }),
  );
  expect(window.location.hash).toBe("#/projects/p1");

  await user.click(screen.getByRole("button", { name: "Collapse Alpha" }));
  expect(
    screen.getByText("Alpha chat").closest("#project-content-p1"),
  ).toHaveAttribute("hidden");
  expect(screen.getByText("Beta chat")).toBeInTheDocument();
  expect(screen.getByText("Loose chat")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Expand Alpha" }));
  expect(screen.getByText("Alpha chat")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Collapse Beta" }));
  expect(screen.getByText("Alpha chat")).toBeInTheDocument();
  expect(
    screen.getByText("Beta chat").closest("#project-content-p2"),
  ).toHaveAttribute("hidden");
});

it("does not offer session moves on legacy project connections", async () => {
  const user = userEvent.setup();
  const legacyProjects = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? { data: { items: [{ id: "p1", name: "Research" }], next_cursor: null } }
      : { data: { items: [session], next_cursor: null } },
  );
  renderSessions(legacyProjects);
  await screen.findByText(session.title);
  await user.click(screen.getByRole("button", { name: /More actions/ }));
  expect(screen.queryByRole("menuitem", { name: "Move to" })).toBeNull();
  expect(mocks.patch).not.toHaveBeenCalled();
});

it("temporarily reveals a collapsed match and keeps disclosure state per workspace", async () => {
  const user = userEvent.setup();
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? {
          data: {
            items: [
              {
                id: "p1",
                name: "Alpha",
                workspace_id: "workspace-a",
              },
            ],
            next_cursor: null,
          },
        }
      : {
          data: {
            items: [
              {
                ...session,
                id: "s1",
                title: "Alpha chat",
                project_id: "p1",
                updated_at: new Date().toISOString(),
              },
            ],
            next_cursor: null,
          },
        },
  );
  renderSessions(projectConnection);
  expect(await screen.findByText("Alpha chat")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Collapse Alpha" }));
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "Alpha" },
  });
  expect(screen.getByText("Alpha chat")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "" },
  });
  expect(
    screen.getByText("Alpha chat").closest("#project-content-p1"),
  ).toHaveAttribute("hidden");
});

it("restores each workspace's own collapsed project rows after switching", async () => {
  const user = userEvent.setup();
  const connectionFor = (workspaceId: string) => ({
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: workspaceId,
  });
  let activeWorkspace = "workspace-a";
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { path?: { workspace_id?: string } } },
    ) => {
      const workspaceId = options?.params?.path?.workspace_id;
      if (path === "/workspaces/{workspace_id}/projects") {
        activeWorkspace = workspaceId ?? activeWorkspace;
        return {
          data: {
            items: [
              {
                id: workspaceId === "workspace-a" ? "pA" : "pB",
                name: workspaceId === "workspace-a" ? "Alpha" : "Beta",
              },
            ],
            next_cursor: null,
          },
        };
      }
      const projectId = activeWorkspace === "workspace-a" ? "pA" : "pB";
      const name = activeWorkspace === "workspace-a" ? "Alpha" : "Beta";
      return {
        data: {
          items: [
            {
              ...session,
              id: `session-${projectId}`,
              title: `${name} chat`,
              project_id: projectId,
              updated_at: new Date().toISOString(),
            },
          ],
          next_cursor: null,
        },
      };
    },
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const props = {
    selected: "",
    onSelect: () => {},
    onUnauthorized: () => {},
  };
  const view = render(
    <QueryClientProvider client={client}>
      <Sessions connection={connectionFor("workspace-a")} {...props} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Alpha chat")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Collapse Alpha" }));
  view.rerender(
    <QueryClientProvider client={client}>
      <Sessions connection={connectionFor("workspace-b")} {...props} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Beta chat")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Collapse Beta" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  await user.click(screen.getByRole("button", { name: "Collapse Beta" }));
  view.rerender(
    <QueryClientProvider client={client}>
      <Sessions connection={connectionFor("workspace-a")} {...props} />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("button", { name: "Expand Alpha" }),
  ).toHaveAttribute("aria-expanded", "false");
  view.rerender(
    <QueryClientProvider client={client}>
      <Sessions connection={connectionFor("workspace-b")} {...props} />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("button", { name: "Expand Beta" }),
  ).toHaveAttribute("aria-expanded", "false");
});

it("moves sessions through the capability gated submenu and detaches them", async () => {
  const user = userEvent.setup();
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects", "session-project-move"],
    active_workspace_id: "workspace-a",
  };
  let storedProject: string | null = "p1";
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? {
          data: {
            items: [
              { id: "p1", name: "Alpha" },
              { id: "p2", name: "Beta" },
            ],
            next_cursor: null,
          },
        }
      : {
          data: {
            items: [
              {
                ...session,
                id: "movable",
                title: "Movable chat",
                project_id: storedProject,
                updated_at: new Date().toISOString(),
              },
            ],
            next_cursor: null,
          },
        },
  );
  mocks.patch.mockImplementation(async (_path, options) => {
    storedProject = options.body.project_id;
    return {
      response: { ok: true },
      data: { ...session, id: "movable", project_id: storedProject },
    };
  });
  renderSessions(projectConnection);
  await screen.findByText("Movable chat");
  await user.click(
    screen.getByRole("button", { name: /More actions Movable chat/ }),
  );
  await user.keyboard("m");
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("menuitem", { name: "✓ Alpha" })).toHaveAttribute(
    "aria-disabled",
    "true",
  );
  await user.keyboard("{Enter}");
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/sessions/{session_id}",
      expect.objectContaining({
        params: { path: { session_id: "movable" } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { project_id: "p2" },
      }),
    ),
  );
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: /More actions Movable chat/ }),
    ).toHaveFocus(),
  );

  await user.click(
    screen.getByRole("button", { name: /More actions Movable chat/ }),
  );
  await user.click(screen.getByRole("menuitem", { name: "Move to" }));
  await user.click(screen.getByRole("menuitem", { name: "No project" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/sessions/{session_id}",
      expect.objectContaining({ body: { project_id: null } }),
    ),
  );
});

it("retries a failed project catalogue from the Move to submenu", async () => {
  const user = userEvent.setup();
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects", "session-project-move"],
    active_workspace_id: "workspace-a",
  };
  let projectReadFails = true;
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? projectReadFails
        ? { response: { ok: false, status: 500 } }
        : {
            data: {
              items: [{ id: "p1", name: "Research" }],
              next_cursor: null,
            },
          }
      : { data: { items: [session], next_cursor: null } },
  );
  renderSessions(projectConnection);
  await screen.findByText(session.title);
  await user.click(screen.getByRole("button", { name: /More actions/ }));
  await user.click(screen.getByRole("menuitem", { name: "Move to" }));
  const retry = await screen.findByRole("menuitem", {
    name: /Could not load projects.*Retry/,
  });
  projectReadFails = false;
  await user.click(retry);
  await waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(
        ([path]) => path === "/workspaces/{workspace_id}/projects",
      ),
    ).toHaveLength(2),
  );
  await user.click(screen.getByRole("button", { name: /More actions/ }));
  await user.click(screen.getByRole("menuitem", { name: "Move to" }));
  expect(
    await screen.findByRole("menuitem", { name: "Research" }),
  ).toBeVisible();
});

it("shows recent lineage, searches hidden ancestors, and reveals older rows per project", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  const old = new Date(Date.now() - 3 * 86_400_000).toISOString();
  const fresh = new Date(Date.now() - 60_000).toISOString();
  const rows = [
    {
      ...session,
      id: "parent",
      title: "Old parent",
      project_id: "p1",
      updated_at: old,
    },
    {
      ...session,
      id: "recent-child",
      title: "Recent branch",
      project_id: "p1",
      updated_at: fresh,
      lineage: { parent_session_id: "parent" },
    },
    {
      ...session,
      id: "old-sibling",
      title: "Old sibling",
      project_id: "p1",
      updated_at: old,
      lineage: { parent_session_id: "parent" },
    },
    {
      ...session,
      id: "other-old",
      title: "Other project old",
      project_id: "p2",
      updated_at: old,
    },
  ];
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) => {
      if (path === "/workspaces/{workspace_id}/projects")
        return {
          data: {
            items: [
              { id: "p1", name: "One" },
              { id: "p2", name: "Two" },
            ],
            next_cursor: null,
          },
        };
      return options?.params?.query?.cursor
        ? {
            data: {
              items: [
                {
                  ...session,
                  id: "new-old-one",
                  title: "New old One",
                  project_id: "p1",
                  updated_at: old,
                },
                {
                  ...session,
                  id: "new-old-two",
                  title: "New old Two",
                  project_id: "p2",
                  updated_at: old,
                },
              ],
              next_cursor: null,
            },
          }
        : { data: { items: rows, next_cursor: "older-page" } };
    },
  );
  renderSessions(projectConnection, "recent-child");
  const child = await screen.findByRole("link", { name: /Recent branch/ });
  expect(child).toHaveAttribute("href", "#/sessions/recent-child");
  expect(child).toHaveAttribute("aria-current", "page");
  expect(child.closest("li")?.parentElement).toHaveClass(
    "session-tree-children",
  );
  expect(screen.getByText("Old parent")).toBeTruthy();
  expect(screen.queryByText("Old sibling")).toBeNull();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "Recent branch" },
  });
  expect(screen.getByText("Old parent")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Two" })).toBeNull();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "Old sibling" },
  });
  expect(screen.getByRole("link", { name: /Old sibling/ })).toBeTruthy();
  expect(screen.getByText("Old parent")).toBeTruthy();
  expect(screen.queryByText("Recent branch")).toBeNull();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "" },
  });
  const reveal = screen.getByRole("button", { name: "Older sessions in One" });
  const today = screen.getByRole("heading", { name: "Today" });
  expect(
    today.compareDocumentPosition(reveal) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  const user = userEvent.setup();
  reveal.focus();
  await user.keyboard("{Enter}");
  expect(await screen.findByText("Old sibling")).toBeTruthy();
  await waitFor(() =>
    expect(document.activeElement?.closest(".session-nav")).not.toBeNull(),
  );
  expect(
    screen.queryByRole("button", { name: "Older sessions in One" }),
  ).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("New old One")).toBeTruthy();
  expect(screen.queryByText("New old Two")).toBeNull();
  expect(
    screen.getByRole("button", { name: "Older sessions in Two" }),
  ).toBeTruthy();
});

it("renders a flat list when projects are unsupported", async () => {
  renderSessions();
  expect(await screen.findByText(session.title)).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "No project" })).toBeNull();
  expect(screen.getByRole("link", { name: /My conversation/ })).toBeTruthy();
});

it("hides project new chat actions when agents are unavailable", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/workspaces/{workspace_id}/projects"
      ? {
          data: { items: [{ id: "p1", name: "Research" }], next_cursor: null },
        }
      : {
          data: {
            items: [{ ...session, project_id: "p1" }],
            next_cursor: null,
          },
        },
  );
  renderSessions(projectConnection, "", false);
  expect(await screen.findByRole("heading", { name: "Research" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "New chat" })).toBeNull();
  expect(
    screen.queryByRole("link", { name: "New session in Research" }),
  ).toBeNull();
});

it("appends later session pages to their groups and keeps the selection", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) => {
      if (path === "/workspaces/{workspace_id}/projects")
        return {
          data: {
            items: [
              { id: "p1", name: "First project" },
              { id: "p2", name: "Second project" },
            ],
            next_cursor: null,
          },
        };
      return options?.params?.query?.cursor === "page-2"
        ? {
            data: {
              items: [
                {
                  ...session,
                  updated_at: new Date().toISOString(),
                  id: "second",
                  title: "Second chat",
                  project_id: "p2",
                },
              ],
              next_cursor: null,
            },
          }
        : {
            data: {
              items: [
                {
                  ...session,
                  updated_at: new Date().toISOString(),
                  id: "first",
                  title: "First chat",
                  project_id: "p1",
                },
              ],
              next_cursor: "page-2",
            },
          };
    },
  );
  renderSessions(projectConnection, "first");
  const first = await screen.findByRole("link", { name: /First chat/ });
  expect(first).toHaveAttribute("aria-current", "page");
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Second chat")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "First project" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Second project" })).toBeTruthy();
  expect(first).toHaveAttribute("aria-current", "page");
});

it("shows a loading state while sessions are pending", () => {
  mocks.get.mockImplementation(async () => new Promise(() => {}));
  renderSessions();
  expect(screen.getByText("Loading sessions…")).toBeTruthy();
});

it("renders a muted dash and an accessible fallback name for an empty title", async () => {
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [{ ...session, id: "empty", title: "", message_count: 0 }],
      next_cursor: null,
    },
  }));
  renderSessions();
  expect(await screen.findByText(ui.dash)).toBeTruthy();
  expect(screen.getByRole("link", { name: /Untitled/ })).toBeTruthy();
});

it("shows singular and plural message counts", async () => {
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [
        { ...session, id: "one", title: "One", message_count: 1 },
        { ...session, id: "many", title: "Many", message_count: 4 },
      ],
      next_cursor: null,
    },
  }));
  renderSessions();
  const one = await screen.findByRole("link", { name: /One, 1 message/ });
  const many = screen.getByRole("link", { name: /Many, 4 messages/ });
  expect(one.querySelector(".session-meta")).toHaveTextContent("[1]");
  expect(many.querySelector(".session-meta")).toHaveTextContent("[4]");
  expect(one.querySelector(".session-meta")).not.toHaveTextContent(/messages?/);
  expect(many.querySelector(".session-meta")).not.toHaveTextContent(
    /messages?/,
  );
});

it("shows the label for the participant matching the configured agent", async () => {
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [
        {
          ...session,
          id: "agent-label",
          title: "Agent label",
          message_count: 4,
          participants: [
            { kind: "agent", id: "another-agent", label: "Wrong agent" },
            { kind: "human", id: "local-human", label: "Human label" },
            { kind: "agent", id: session.agent_id, label: "Chosen agent" },
          ],
        },
      ],
      next_cursor: null,
    },
  }));
  renderSessions();
  const link = await screen.findByRole("link", { name: /Agent label/ });
  const metadata = link.querySelector(".session-meta")?.textContent ?? "";
  expect(metadata).toContain("Chosen agent");
  expect(metadata).not.toContain("Wrong agent");
  expect(metadata).not.toContain("Human label");
  expect(metadata.indexOf("Chosen agent")).toBeGreaterThan(0);
});

it("omits the agent name when no participant matches the session agent", async () => {
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [
        {
          ...session,
          id: "missing-agent-label",
          title: "No matching agent",
          participants: [
            { kind: "agent", id: "another-agent", label: "Other agent" },
            { kind: "human", id: "local-human", label: "Human label" },
          ],
        },
      ],
      next_cursor: null,
    },
  }));
  renderSessions();
  const link = await screen.findByRole("link", { name: /No matching agent/ });
  const metadata = link.querySelector(".session-meta")?.textContent ?? "";
  expect(metadata).not.toContain("Other agent");
  expect(metadata).not.toContain("Human label");
});

it("shows a running indicator for a session with an active turn", async () => {
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [
        {
          ...session,
          id: "running",
          title: "Running parent",
          active_turn_id: "t1",
        },
        {
          ...session,
          id: "running-untitled-child",
          title: "",
          active_turn_id: "t2",
          lineage: { parent_session_id: "running" },
        },
      ],
      next_cursor: null,
    },
  }));
  renderSessions();
  await screen.findByRole("link", { name: /Running parent/ });
  const link = screen.getByRole("link", { name: /Running parent/ });
  const heading = link.querySelector(".session-row-heading");
  expect(heading?.firstElementChild?.classList.contains("running")).toBe(true);
  expect(link.getAttribute("aria-label")).toMatch(/running/);
  expect(link.querySelector(".session-meta .running")).toBeNull();
  const child = await screen.findByRole("link", {
    name: /Untitled.*running/i,
  });
  expect(child.getAttribute("href")).toBe("#/sessions/running-untitled-child");
  expect(
    child
      .querySelector(".session-row-heading")
      ?.firstElementChild?.classList.contains("running"),
  ).toBe(true);
});

it("shows a waiting label in the activity position and the row name", async () => {
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [
        {
          ...session,
          id: "waiting",
          waiting_for_user: true,
          active_turn_id: "t1",
        },
      ],
      next_cursor: null,
    },
  }));
  renderSessions();
  const link = await screen.findByRole("link", { name: /waiting for answer/ });
  const meta = link.querySelector(".session-meta");
  expect(meta).toHaveTextContent("waiting for answer");
  // The active-turn indicator is replaced by the more specific wait state.
  expect(meta?.querySelector(".running")).toBeNull();
  expect(screen.queryByText(ui.running)).toBeNull();
});

it("returns to the running indicator and then idle when the wait ends", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  let waiting = true;
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [
        {
          ...session,
          id: "turn",
          waiting_for_user: waiting,
          active_turn_id: "t1",
        },
      ],
      next_cursor: null,
    },
  }));
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={connection}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  await screen.findByText("waiting for answer");

  // The wait ends but the turn keeps running: the running indicator returns.
  waiting = false;
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["sessions"] });
  });
  await screen.findByText(ui.running);
  expect(screen.queryByText("waiting for answer")).toBeNull();

  // The turn ends too: the row goes idle.
  mocks.get.mockImplementation(async () => ({
    data: {
      items: [{ ...session, id: "turn", waiting_for_user: false }],
      next_cursor: null,
    },
  }));
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["sessions"] });
  });
  await waitFor(() => expect(screen.queryByText(ui.running)).toBeNull());
  expect(screen.queryByText("waiting for answer")).toBeNull();
});

it("marks the selected session as active", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { items: [session], next_cursor: null },
  }));
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const onSelect = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={connection}
        selected={session.id}
        onSelect={onSelect}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  const link = await screen.findByRole("link", {
    name: new RegExp(session.title),
  });
  expect(link).toHaveAttribute("aria-current", "page");
  expect(onSelect).not.toHaveBeenCalled();
});

it("keeps Rename and Delete in the row overflow menu rather than inline", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { items: [session], next_cursor: null },
  }));
  renderSessions();
  expect(screen.queryByRole("button", { name: /^Rename/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Delete/ })).toBeNull();
  await userEvent
    .setup()
    .click(await screen.findByRole("button", { name: /More actions/ }));
  await screen.findByRole("menuitem", { name: "Rename" });
  await screen.findByRole("menuitem", { name: "Delete" });
});

it("shows no error dots on a healthy load", async () => {
  renderSessions();
  await screen.findByText(session.title);
  expect(screen.queryByText(ui.loadSessionsErrorStatus)).toBeNull();
  expect(screen.queryByText(ui.projectsLoadErrorStatus)).toBeNull();
  expect(screen.queryByText(ui.pendingChangePlansErrorStatus)).toBeNull();
});

it("shows one error dot for a failed sessions read and none for healthy reads", async () => {
  mocks.get.mockImplementation(async (path) =>
    path === "/backends"
      ? { data: { backends: [{ id: "stub", kind: "stub" }] } }
      : { response: { ok: false, status: 500 } },
  );
  renderSessions();
  await screen.findByText(ui.loadSessionsError);
  expect(screen.getByText(ui.loadSessionsErrorStatus)).toBeVisible();
  expect(screen.queryByText(ui.projectsLoadErrorStatus)).toBeNull();
  expect(screen.queryByText(ui.pendingChangePlansErrorStatus)).toBeNull();
});

it("removes the sessions error dot after a successful retry", async () => {
  mocks.get.mockImplementation(async (path) =>
    path === "/backends"
      ? { data: { backends: [{ id: "stub", kind: "stub" }] } }
      : { response: { ok: false, status: 500 } },
  );
  renderSessions();
  await screen.findByText(ui.loadSessionsError);
  expect(screen.getByText(ui.loadSessionsErrorStatus)).toBeVisible();

  // Recover before retrying so the refetch clears the error.
  mocks.get.mockImplementation(async () => ({
    data: { items: [session], next_cursor: null },
  }));
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: /^Retry$/ }));
  await waitFor(() =>
    expect(screen.queryByText(ui.loadSessionsErrorStatus)).toBeNull(),
  );
  expect(screen.queryByText(ui.loadSessionsError)).toBeNull();
});

it("keeps each failed read's dot independent of the others", async () => {
  const projectConnection = {
    ...connection,
    capabilities: ["sessions", "projects", "change-plan-review"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path) => {
    if (path === "/backends")
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    if (
      path === "/workspaces/{workspace_id}/projects" ||
      path === "/change-plans" ||
      path === "/sessions"
    )
      return { response: { ok: false, status: 500 } };
    return { data: { items: [], next_cursor: null } };
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={projectConnection}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  await screen.findByText(ui.projectsLoadError);
  for (const [message, status] of [
    [ui.projectsLoadError, ui.projectsLoadErrorStatus],
    [ui.loadSessionsError, ui.loadSessionsErrorStatus],
    [ui.loadPendingChangePlansError, ui.pendingChangePlansErrorStatus],
  ]) {
    const alert = screen
      .getAllByRole("alert")
      .find((candidate) => candidate.textContent?.includes(message));
    expect(alert).toBeTruthy();
    if (!alert) throw new Error(`Missing alert: ${message}`);
    expect(
      alert.firstElementChild?.classList.contains("status-dot-error"),
    ).toBe(true);
    expect(screen.getByText(status)).toBeVisible();
    expect(alert.textContent).toContain(message);
    expect(alert.querySelector("button")?.textContent).toBe(ui.retry);
  }

  // Recover the projects read before retrying so its dot is removed
  // independently of the still-failing sessions and plans reads.
  mocks.get.mockImplementation(async (path) => {
    if (path === "/backends")
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    if (path === "/workspaces/{workspace_id}/projects")
      return { data: { items: [], next_cursor: null } };
    if (path === "/change-plans")
      return { response: { ok: false, status: 500 } };
    return { response: { ok: false, status: 500 } };
  });
  const user = userEvent.setup();
  await user.click(screen.getAllByRole("button", { name: /^Retry$/ })[0]);
  await waitFor(() =>
    expect(screen.queryByText(ui.projectsLoadErrorStatus)).toBeNull(),
  );
  expect(screen.getByText(ui.loadSessionsErrorStatus)).toBeVisible();
  expect(screen.getByText(ui.pendingChangePlansErrorStatus)).toBeVisible();

  // Recover the sessions read on its own; the pending-plan check still fails.
  mocks.get.mockImplementation(async (path) => {
    if (path === "/backends")
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    if (path === "/workspaces/{workspace_id}/projects")
      return { data: { items: [], next_cursor: null } };
    if (path === "/sessions") return { data: { items: [], next_cursor: null } };
    if (path === "/change-plans")
      return { response: { ok: false, status: 500 } };
    return { data: { items: [], next_cursor: null } };
  });
  const sessionsAlert = screen
    .getAllByRole("alert")
    .find((alert) => alert.textContent?.includes(ui.loadSessionsError));
  if (!sessionsAlert) throw new Error("Missing sessions alert");
  await user.click(
    within(sessionsAlert).getByRole("button", { name: ui.retry }),
  );
  await waitFor(() =>
    expect(screen.queryByText(ui.loadSessionsErrorStatus)).toBeNull(),
  );
  expect(screen.getByText(ui.pendingChangePlansErrorStatus)).toBeVisible();

  // Recover the pending-plan check independently as well.
  mocks.get.mockImplementation(async (path) => {
    if (path === "/backends")
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    if (path === "/workspaces/{workspace_id}/projects" || path === "/sessions")
      return { data: { items: [], next_cursor: null } };
    if (path === "/change-plans")
      return { data: { items: [], next_cursor: null } };
    return { data: { items: [], next_cursor: null } };
  });
  const plansAlert = screen
    .getAllByRole("alert")
    .find((alert) =>
      alert.textContent?.includes(ui.loadPendingChangePlansError),
    );
  if (!plansAlert) throw new Error("Missing pending-plans alert");
  await user.click(within(plansAlert).getByRole("button", { name: ui.retry }));
  await waitFor(() =>
    expect(screen.queryByText(ui.pendingChangePlansErrorStatus)).toBeNull(),
  );
});
