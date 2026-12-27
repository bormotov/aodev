// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import session from "../../../../api/examples/session.example.json";
import { NewChat } from "./NewChat";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ GET: mocks.get, POST: mocks.post }),
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["agents"],
  active_workspace_id: null as string | null,
};
function renderNewChat(onCreated = vi.fn(), initialProjectId?: string) {
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <NewChat
        connection={connection}
        initialProjectId={initialProjectId}
        onCreated={onCreated}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  return onCreated;
}
beforeEach(() => {
  vi.clearAllMocks();
  connection.capabilities = ["agents"];
  connection.active_workspace_id = null;
  const data = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => data.set(key, value),
      removeItem: (key: string) => data.delete(key),
      clear: () => data.clear(),
    },
  });
});
afterEach(cleanup);

it("submits only the selected agent reference and remembers after success", async () => {
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  expect(
    window.localStorage.getItem("aodev.agent:http://localhost/v1"),
  ).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1" },
  });
  expect(window.localStorage.getItem("aodev.agent:http://localhost/v1")).toBe(
    "a1",
  );
});

it("creates an ordered group with repeated agents and distinct participant names", async () => {
  connection.capabilities = ["agents", "multi-agent-chats"];
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Add another agent" }));
  const participantAgents = screen.getAllByLabelText("Agent");
  fireEvent.change(participantAgents[1], { target: { value: "a1" } });
  const names = screen.getAllByLabelText("Display name");
  fireEvent.change(names[0], { target: { value: "First" } });
  fireEvent.change(names[1], { target: { value: "Second" } });
  const add = screen.getByRole("button", { name: "Add participant" });
  expect(add.closest(".inline-actions")).toBeTruthy();
  fireEvent.click(add);
  const remove = screen.getAllByRole("button", {
    name: "Remove participant",
  })[2];
  expect(remove.closest(".inline-actions")).toBeTruthy();
  fireEvent.click(remove);
  expect(
    screen
      .getAllByLabelText("Display name")
      .map((field) => (field as HTMLInputElement).value),
  ).toEqual(["First", "Second"]);
  expect(mocks.post).not.toHaveBeenCalled();
  expect(
    screen.getByRole("button", { name: "Create" }).closest(".final-actions"),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: {
      agent_participants: [
        { agent_id: "a1", display_name: "First" },
        { agent_id: "a1", display_name: "Second" },
      ],
    },
  });
});

it("defaults group participant names to the selected agent and preserves custom names", async () => {
  connection.capabilities = ["agents", "multi-agent-chats"];
  mocks.get.mockResolvedValue({
    data: {
      items: [
        { id: "a1", name: "First agent", archived: false },
        { id: "a2", name: "Second agent", archived: false },
      ],
      next_cursor: null,
    },
  });
  renderNewChat();
  await screen.findByRole("option", { name: "First agent" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Add another agent" }));

  const names = screen.getAllByLabelText("Display name");
  expect((names[0] as HTMLInputElement).value).toBe("First agent");
  expect((names[1] as HTMLInputElement).value).toBe("");
  const participantAgents = screen.getAllByLabelText("Agent");
  fireEvent.change(participantAgents[1], { target: { value: "a2" } });
  expect((names[1] as HTMLInputElement).value).toBe("Second agent");
  fireEvent.change(names[1], { target: { value: "Custom name" } });
  fireEvent.change(participantAgents[1], { target: { value: "a1" } });
  expect((names[1] as HTMLInputElement).value).toBe("Custom name");
});

it("blocks blank or duplicate group names and caps the group at four members", async () => {
  connection.capabilities = ["agents", "multi-agent-chats"];
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Add another agent" }));
  fireEvent.change(screen.getAllByLabelText("Agent")[1], {
    target: { value: "a1" },
  });
  const names = screen.getAllByLabelText("Display name");
  fireEvent.change(names[0], { target: { value: "Same" } });
  fireEvent.change(names[1], { target: { value: " same " } });
  expect(
    (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(names[1], { target: { value: "Second" } });
  fireEvent.change(screen.getAllByLabelText("Agent")[1], {
    target: { value: "a1" },
  });
  for (let size = 2; size < 4; size += 1)
    fireEvent.click(screen.getByRole("button", { name: "Add participant" }));
  expect(screen.getAllByLabelText("Display name")).toHaveLength(4);
  expect(screen.queryByRole("button", { name: "Add participant" })).toBeNull();
});

it("rejects reserved or non-mentionable group names before creation", async () => {
  connection.capabilities = ["agents", "multi-agent-chats"];
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Add another agent" }));
  fireEvent.change(screen.getAllByLabelText("Agent")[1], {
    target: { value: "a1" },
  });
  const names = screen.getAllByLabelText("Display name");
  fireEvent.change(names[0], { target: { value: "user" } });
  fireEvent.change(names[1], { target: { value: "Second" } });
  expect(
    (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(names[0], { target: { value: "First Name" } });
  expect(
    (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(names[0], { target: { value: "Fïrst_1" } });
  expect(
    (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
      .disabled,
  ).toBe(false);
});

it("finds active agents on later pages and excludes archived records", async () => {
  window.localStorage.setItem("aodev.agent:http://localhost/v1", "a2");
  mocks.get.mockImplementation(
    (_path: string, options: { params?: { query?: { cursor?: string } } }) =>
      Promise.resolve(
        options.params?.query?.cursor
          ? {
              data: {
                items: [{ id: "a2", name: "Later", archived: false }],
                next_cursor: null,
              },
            }
          : {
              data: {
                items: [{ id: "old", name: "Archived", archived: true }],
                next_cursor: "next",
              },
            },
      ),
  );
  renderNewChat();
  const select = await screen.findByRole("option", { name: "Later" });
  await waitFor(() =>
    expect((select.closest("select") as HTMLSelectElement).value).toBe("a2"),
  );
  expect(screen.queryByRole("option", { name: "Archived" })).toBeNull();
});

it("requires an explicit choice when the saved selection is absent", async () => {
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  window.localStorage.setItem("aodev.agent:http://localhost/v1", "missing");
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  expect(
    (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
});

it("distinguishes a completed empty list from a retryable load failure", async () => {
  mocks.get.mockResolvedValueOnce({ data: { items: [], next_cursor: null } });
  renderNewChat();
  expect(await screen.findByText(/No active agents/)).toBeTruthy();
  cleanup();
  mocks.get.mockRejectedValueOnce(new Error("offline"));
  renderNewChat();
  expect(await screen.findByText(/Could not load agents/)).toBeTruthy();
});

it("clears a stale agent selection after the server rejects creation", async () => {
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  mocks.post.mockResolvedValue({
    data: undefined,
    response: { status: 409 },
    error: { code: "agent_archived", title: "Archived" },
  });
  window.localStorage.setItem("aodev.agent:http://localhost/v1", "a1");
  renderNewChat();
  const select = await screen.findByLabelText("Agent");
  await waitFor(() => expect((select as HTMLSelectElement).value).toBe("a1"));
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect((select as HTMLSelectElement).value).toBe(""));
  expect(mocks.get).toHaveBeenCalledTimes(2);
});

it("uses a separate agent result set and clears remembered selection after workspace changes", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "workspace-a";
  window.localStorage.setItem("aodev.agent:http://localhost/v1", "a1");
  mocks.get.mockImplementation(() =>
    Promise.resolve({
      data: {
        items: [{ id: "a1", name: "Workspace A", archived: false }],
        next_cursor: null,
      },
    }),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const view = render(
    <QueryClientProvider client={client}>
      <NewChat
        connection={connection}
        onCreated={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  const select = await screen.findByLabelText("Agent");
  await waitFor(() => expect((select as HTMLSelectElement).value).toBe("a1"));
  connection.active_workspace_id = "workspace-b";
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "b1", name: "Workspace B", archived: false }],
      next_cursor: null,
    },
  });
  // Re-rendering in the new server context changes the shared query identity.
  view.rerender(
    <QueryClientProvider client={client}>
      <NewChat
        connection={connection}
        onCreated={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("option", { name: "Workspace B" }),
  ).toBeTruthy();
  expect(screen.queryByRole("option", { name: "Workspace A" })).toBeNull();
  await waitFor(() =>
    expect((screen.getByLabelText("Agent") as HTMLSelectElement).value).toBe(
      "",
    ),
  );
  expect(
    (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
});

it("offers projects from later pages and submits the selected project", async () => {
  connection.capabilities = ["agents", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) => {
      if (path === "/agents")
        return Promise.resolve({
          data: {
            items: [{ id: "a1", name: "Helper", archived: false }],
            next_cursor: null,
          },
        });
      return Promise.resolve(
        options?.params?.query?.cursor
          ? {
              data: {
                items: [{ id: "p2", name: "Later project" }],
                next_cursor: null,
              },
            }
          : {
              data: {
                items: [{ id: "p1", name: "First project" }],
                next_cursor: "opaque",
              },
            },
      );
    },
  );
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat();
  await screen.findByRole("option", { name: "First project" });
  fireEvent.click(screen.getByRole("button", { name: "Load more projects" }));
  await screen.findByRole("option", { name: "Later project" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.change(screen.getByLabelText("Project"), {
    target: { value: "p2" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1", project_id: "p2" },
  });
});

it("preselects a project supplied by the new chat route", async () => {
  connection.capabilities = ["agents", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [{ id: "a1", name: "Helper", archived: false }],
              next_cursor: null,
            }
          : {
              items: [{ id: "p1", name: "First project" }],
              next_cursor: null,
            },
    }),
  );
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat(vi.fn(), "p1");
  await screen.findByRole("option", { name: "First project" });
  await waitFor(() =>
    expect((screen.getByLabelText("Project") as HTMLSelectElement).value).toBe(
      "p1",
    ),
  );
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1", project_id: "p1" },
  });
});

it("resolves a route-selected project from a later project page", async () => {
  connection.capabilities = ["agents", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) => {
      if (path === "/agents")
        return Promise.resolve({
          data: {
            items: [{ id: "a1", name: "Helper", archived: false }],
            next_cursor: null,
          },
        });
      return Promise.resolve(
        options?.params?.query?.cursor
          ? {
              data: {
                items: [{ id: "p1", name: "Later project" }],
                next_cursor: null,
              },
            }
          : {
              data: {
                items: [{ id: "p2", name: "First project" }],
                next_cursor: "opaque",
              },
            },
      );
    },
  );
  renderNewChat(vi.fn(), "p1");
  const project = await screen.findByLabelText("Project");
  await screen.findByRole("option", { name: "Later project" });
  await waitFor(() => expect((project as HTMLSelectElement).value).toBe("p1"));
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects",
    expect.objectContaining({
      params: expect.objectContaining({ query: { cursor: "opaque" } }),
    }),
  );
});

it("falls back to no project when the route project is absent", async () => {
  connection.capabilities = ["agents", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [{ id: "a1", name: "Helper", archived: false }],
              next_cursor: null,
            }
          : { items: [], next_cursor: null },
    }),
  );
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  renderNewChat(vi.fn(), "missing-project");
  await screen.findByRole("option", { name: "No project" });
  await waitFor(() =>
    expect((screen.getByLabelText("Project") as HTMLSelectElement).value).toBe(
      "",
    ),
  );
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1" },
  });
});

it("does not carry a route-selected project into another workspace", async () => {
  connection.capabilities = ["agents", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation(
    (
      path: string,
      options?: {
        params?: { path?: { workspace_id?: string } };
      },
    ) =>
      Promise.resolve({
        data:
          path === "/agents"
            ? {
                items: [{ id: "a1", name: "Helper", archived: false }],
                next_cursor: null,
              }
            : {
                items: [
                  options?.params?.path?.workspace_id === "workspace-b"
                    ? { id: "p2", name: "Workspace B project" }
                    : { id: "p1", name: "Workspace A project" },
                ],
                next_cursor: null,
              },
      }),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const view = render(
    <QueryClientProvider client={client}>
      <NewChat
        connection={connection}
        initialProjectId="p1"
        onCreated={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  const project = await screen.findByLabelText("Project");
  await waitFor(() => expect((project as HTMLSelectElement).value).toBe("p1"));
  connection.active_workspace_id = "workspace-b";
  view.rerender(
    <QueryClientProvider client={client}>
      <NewChat
        connection={connection}
        initialProjectId="p1"
        onCreated={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  await screen.findByRole("option", { name: "Workspace B project" });
  await waitFor(() =>
    expect((screen.getByLabelText("Project") as HTMLSelectElement).value).toBe(
      "",
    ),
  );
});

it("keeps projectless creation and makes no project request when unsupported", async () => {
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [{ id: "a1", name: "Helper", archived: false }],
              next_cursor: null,
            }
          : undefined,
    }),
  );
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  expect(screen.queryByLabelText("Project")).toBeNull();
  expect(mocks.get).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1" },
  });
});

it("recovers from a deleted project without clearing the selected agent", async () => {
  connection.capabilities = ["agents", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [{ id: "a1", name: "Helper", archived: false }],
              next_cursor: null,
            }
          : { items: [{ id: "p1", name: "Project" }], next_cursor: null },
    }),
  );
  mocks.post.mockResolvedValue({
    data: undefined,
    response: { status: 404 },
    error: { code: "project_not_found", title: "Missing" },
  });
  renderNewChat();
  const agent = await screen.findByLabelText("Agent");
  await screen.findByRole("option", { name: "Project" });
  fireEvent.change(agent, { target: { value: "a1" } });
  fireEvent.change(screen.getByLabelText("Project"), {
    target: { value: "p1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect((agent as HTMLSelectElement).value).toBe("a1"));
  await waitFor(() =>
    expect((screen.getByLabelText("Project") as HTMLSelectElement).value).toBe(
      "",
    ),
  );
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects",
    expect.objectContaining({
      params: expect.objectContaining({
        path: { workspace_id: "workspace-a" },
      }),
    }),
  );
});

it("omits session role controls and role queries on older servers", async () => {
  mocks.get.mockResolvedValue({
    data: {
      items: [{ id: "a1", name: "Helper", archived: false }],
      next_cursor: null,
    },
  });
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  expect(screen.queryByText("Agent role in this chat")).toBeNull();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(mocks.get).toHaveBeenCalledTimes(1);
});

it("shows the inherited role read-only and submits selected extras", async () => {
  connection.capabilities = ["agents", "session-roles"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [
                {
                  id: "a1",
                  name: "Helper",
                  archived: false,
                  settings: { role_id: "r1", role_name: "Reviewer" },
                },
              ],
              next_cursor: null,
            }
          : {
              items: [
                { id: "r1", name: "Reviewer", archived: false },
                { id: "r2", name: "Writer", archived: false },
              ],
              next_cursor: null,
            },
    }),
  );
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  expect(await screen.findByText("Role: Reviewer")).toBeTruthy();
  expect(screen.queryByRole("checkbox", { name: "Reviewer" })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Writer" }));
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1", session_role_ids: ["r2"] },
  });
});

it("keeps group role controls with participants instead of showing the single-agent role panel", async () => {
  connection.capabilities = ["agents", "multi-agent-chats", "session-roles"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [{ id: "a1", name: "Helper", archived: false }],
              next_cursor: null,
            }
          : {
              items: [{ id: "r1", name: "Writer", archived: false }],
              next_cursor: null,
            },
    }),
  );
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(screen.getByRole("button", { name: "Add another agent" }));

  expect(screen.queryByText("Agent role in this chat")).toBeNull();
  expect(screen.getAllByRole("checkbox", { name: "Writer" })).toHaveLength(2);
});

it("drops a newly inherited selection when the agent changes", async () => {
  connection.capabilities = ["agents", "session-roles"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [
                {
                  id: "a1",
                  name: "First",
                  archived: false,
                  settings: { role_id: "r1", role_name: "Reviewer" },
                },
                {
                  id: "a2",
                  name: "Second",
                  archived: false,
                  settings: { role_id: "r2", role_name: "Writer" },
                },
              ],
              next_cursor: null,
            }
          : {
              items: [
                { id: "r1", name: "Reviewer", archived: false },
                { id: "r2", name: "Writer", archived: false },
                { id: "r3", name: "Tester", archived: false },
              ],
              next_cursor: null,
            },
    }),
  );
  renderNewChat();
  await screen.findByRole("option", { name: "First" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(await screen.findByRole("checkbox", { name: "Writer" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Tester" }));
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a2" } });
  expect(await screen.findByText("Role: Writer")).toBeTruthy();
  expect(screen.queryByRole("checkbox", { name: "Writer" })).toBeNull();
  await waitFor(() =>
    expect(
      (screen.getByRole("checkbox", { name: "Tester" }) as HTMLInputElement)
        .checked,
    ).toBe(true),
  );
});

it("reaches a remembered agent's later role page without carrying selections", async () => {
  connection.capabilities = ["agents", "session-roles"];
  window.localStorage.setItem("aodev.agent:http://localhost/v1", "a1");
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) =>
      Promise.resolve({
        data:
          path === "/agents"
            ? {
                items: [
                  {
                    id: "a1",
                    name: "Helper",
                    archived: false,
                    settings: { role_id: "r1", role_name: "Reviewer" },
                  },
                ],
                next_cursor: null,
              }
            : options?.params?.query?.cursor
              ? {
                  items: [{ id: "r3", name: "Later role", archived: false }],
                  next_cursor: null,
                }
              : {
                  items: [{ id: "r2", name: "First role", archived: false }],
                  next_cursor: "more",
                },
      }),
  );
  renderNewChat();
  expect(await screen.findByText("Role: Reviewer")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more roles" }));
  const later = await screen.findByRole("checkbox", { name: "Later role" });
  expect((later as HTMLInputElement).checked).toBe(false);
  expect(
    (screen.getByRole("checkbox", { name: "First role" }) as HTMLInputElement)
      .checked,
  ).toBe(false);
});

it("submits project and session role selections together", async () => {
  connection.capabilities = ["agents", "projects", "session-roles"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [{ id: "a1", name: "Helper", archived: false }],
              next_cursor: null,
            }
          : path === "/roles"
            ? {
                items: [{ id: "r1", name: "Reviewer", archived: false }],
                next_cursor: null,
              }
            : { items: [{ id: "p1", name: "Project" }], next_cursor: null },
    }),
  );
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(await screen.findByRole("checkbox", { name: "Reviewer" }));
  fireEvent.change(screen.getByLabelText("Project"), {
    target: { value: "p1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { agent_id: "a1", project_id: "p1", session_role_ids: ["r1"] },
  });
});

it("refreshes rejected roles, removes them and waits for resubmission", async () => {
  connection.capabilities = ["agents", "session-roles"];
  let roleReads = 0;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [{ id: "a1", name: "Helper", archived: false }],
          next_cursor: null,
        },
      });
    roleReads += 1;
    return Promise.resolve({
      data: {
        items:
          roleReads === 1
            ? [{ id: "r1", name: "Reviewer", archived: false }]
            : [],
        next_cursor: null,
      },
    });
  });
  mocks.post.mockResolvedValue({
    data: undefined,
    response: { status: 409 },
    error: { code: "role_archived", title: "Role archived" },
  });
  renderNewChat();
  await screen.findByRole("option", { name: "Helper" });
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "a1" } });
  fireEvent.click(await screen.findByRole("checkbox", { name: "Reviewer" }));
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  expect(await screen.findByText("Role archived")).toBeTruthy();
  await waitFor(() =>
    expect(screen.queryByRole("checkbox", { name: "Reviewer" })).toBeNull(),
  );
  expect(mocks.post).toHaveBeenCalledTimes(1);
});
