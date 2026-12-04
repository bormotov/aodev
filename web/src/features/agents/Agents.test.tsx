// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Agents } from "./Agents";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ GET: mocks.get, POST: mocks.post, PATCH: mocks.patch }),
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["agents"],
  active_workspace_id: null as string | null,
};

it("selects qualified global and project namesakes across catalog pages", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "project-skill-catalog",
  ];
  connection.active_workspace_id = "w";
  const managed = {
    id: "managed",
    name: "Review",
    description: "Global description",
    body: "",
    project_label: null,
    skill_ref: "/Review",
  };
  const workspace = {
    id: "disk-w",
    name: "Review",
    description: "Workspace description",
    origin: "workspace",
    scope_id: "w",
    scope_label: "Team",
    source_layout: "flat",
    file_path: "review.md",
    skill_ref: "/w/Review",
  };
  const project = {
    ...workspace,
    id: "disk-p",
    origin: "project",
    scope_id: "p",
    scope_label: "Service",
    description: "Project description",
    skill_ref: "/w/p/Review",
  };
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({ data: { items: [managed], next_cursor: null } });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? { items: [project], next_cursor: null }
          : { items: [workspace], next_cursor: "more" },
      });
    if (path === "/skill-catalog")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "live-project",
              name: "Review",
              description: "Live project description",
              origin: "project",
              scope_id: "p",
              scope_label: "Live Service",
              skill_ref: "/w/p/Review",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "created", name: "Created", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Reviewer" },
  });
  fireEvent.click(await screen.findByLabelText(/Review.*Global/));
  expect(await screen.findByLabelText(/Review.*Workspace · Team/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Workspace" }));
  fireEvent.click(screen.getByRole("button", { name: "Project" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Load more disk Skills" }),
  );
  fireEvent.click(
    await screen.findByLabelText(/Review.*Project · Live Service/),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: ["/Review", "/w/p/Review"] }),
    }),
  );
  expect(mocks.post.mock.calls[0][1].body).not.toHaveProperty("skill_ids");
  connection.active_workspace_id = null;
});

it("offers built-in references to workspace agents beside managed namesakes", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
    "agent-scope",
  ];
  connection.active_workspace_id = "w";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Guide",
              description: "User guide",
              body: "",
              project_label: null,
              skill_ref: "/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "builtin",
              name: "Guide",
              description: "Application guide",
              origin: "built-in",
              scope_label: "Built-in",
              source_layout: "flat",
              file_path: "guide.md",
              skill_ref: "/!/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "created", name: "Created", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Scoped reviewer" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  fireEvent.click(await screen.findByLabelText(/Guide.*Built-in/));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: ["/!/Guide"] }),
    }),
  );
  connection.active_workspace_id = null;
});

it("filters Skill namesakes by source and resets to All", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "m",
              name: "Guide",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "b",
              name: "Guide",
              description: "",
              origin: "built-in",
              scope_label: "Built-in",
              skill_ref: "/!/Guide",
            },
            {
              id: "w1",
              name: "Guide",
              description: "",
              origin: "workspace",
              scope_id: "w1",
              scope_label: "One",
              skill_ref: "/w1/Guide",
            },
            {
              id: "w2",
              name: "Guide",
              description: "",
              origin: "workspace",
              scope_id: "w2",
              scope_label: "Two",
              skill_ref: "/w2/Guide",
            },
            {
              id: "p",
              name: "Guide",
              description: "",
              origin: "project",
              scope_id: "p",
              scope_label: "Project",
              skill_ref: "/w1/p/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  for (const name of ["Built-in", "System", "Workspace", "Project"]) {
    expect(
      (await screen.findByRole("button", { name })).getAttribute(
        "aria-pressed",
      ),
    ).toBe("false");
  }
  fireEvent.click(screen.getByRole("button", { name: "Workspace" }));
  expect(await screen.findByLabelText(/Guide.*Workspace · One/)).toBeTruthy();
  expect(screen.getByLabelText(/Guide.*Workspace · Two/)).toBeTruthy();
  expect(screen.queryByLabelText(/Built-in/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Project" }));
  expect(screen.getByLabelText(/Guide.*Project/)).toBeTruthy();
  expect(screen.queryByLabelText(/Guide.*Global/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  expect(screen.getByLabelText(/Guide.*Global/)).toBeTruthy();
  expect(screen.getByLabelText(/Guide.*Built-in/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "System" }));
  expect(screen.getByLabelText(/Guide.*Global/)).toBeTruthy();
  expect(screen.queryByLabelText(/Guide.*Built-in/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
  expect(screen.getByLabelText(/Guide.*Built-in/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
  expect(screen.getByLabelText(/Guide.*Global/)).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed"),
  ).toBe("true");
});

it("retains saved missing paths during an unrelated edit on a managed-only qualified server", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
  ];
  const agent = {
    id: "saved",
    name: "Saved",
    backend_id: "stub",
    model: null,
    system_prompt: "",
    max_steps: 100,
    archived: false,
    skill_refs: ["/missing/project/Review"],
  };
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/backends"
          ? { backends: [{ id: "stub" }] }
          : path === "/disk-skills"
            ? { items: [], next_cursor: null }
            : { items: path === "/agents" ? [agent] : [], next_cursor: null },
    }),
  );
  mocks.patch.mockResolvedValue({ data: agent });
  renderAgents();
  await openEdit("Saved");
  const savedRef = await screen.findByRole<HTMLInputElement>("checkbox", {
    name: /missing\/project\/Review/,
  });
  expect(savedRef.checked).toBe(true);
  fireEvent.click(await screen.findByRole("button", { name: "Workspace" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Renamed" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { name: "Renamed" } }),
    ),
  );
  expect(mocks.get.mock.calls.some(([path]) => path === "/disk-skills")).toBe(
    true,
  );
});

it("loads later disk and project pages while source filters are active", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "project-skill-catalog",
  ];
  connection.active_workspace_id = "w";
  const laterDisk = {
    id: "late-disk",
    name: "Late disk",
    description: "",
    origin: "project",
    scope_id: "p",
    scope_label: "Project",
    skill_ref: "/w/p/Late-disk",
  };
  const laterProject = {
    id: "late-project",
    name: "Late project",
    description: "",
    origin: "project",
    scope_id: "p",
    scope_label: "Project",
    skill_ref: "/w/p/Late-project",
  };
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? { items: [laterDisk], next_cursor: null }
          : { items: [], next_cursor: "disk-next" },
      });
    if (path === "/skill-catalog")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? { items: [laterProject], next_cursor: null }
          : { items: [], next_cursor: "project-next" },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.click(screen.getByRole("button", { name: "Project" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Load more disk Skills" }),
  );
  expect(await screen.findByLabelText(/Late disk/)).toBeTruthy();
  fireEvent.click(
    await screen.findByRole("button", { name: "Load more project Skills" }),
  );
  expect(await screen.findByLabelText(/Late project/)).toBeTruthy();
  connection.active_workspace_id = null;
});

function renderAgents(initialSelectedId?: string) {
  function Harness() {
    const [selectedId, setSelectedId] = useState<string | undefined>(
      initialSelectedId,
    );
    return (
      <Agents
        connection={connection}
        onUnauthorized={() => {}}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onClearSelection={() => setSelectedId(undefined)}
      />
    );
  }
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <Harness />
    </QueryClientProvider>,
  );
}

function agentFixture(overrides: Record<string, unknown> = {}) {
  return {
    id: "a",
    name: "First",
    backend_id: "stub",
    model: null,
    system_prompt: "",
    max_steps: 8,
    archived: false,
    ...overrides,
  };
}

async function selectAgent(name: string) {
  fireEvent.click(await screen.findByRole("link", { name: new RegExp(name) }));
  await screen.findByRole("heading", { level: 2, name });
}

async function openEdit(name = "First") {
  await selectAgent(name);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
}
beforeEach(() => {
  vi.clearAllMocks();
  connection.capabilities = ["agents"];
  connection.active_workspace_id = null;
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) =>
      Promise.resolve(
        path === "/info"
          ? { data: { capabilities: ["agents"] } }
          : path === "/backends"
            ? {
                data: {
                  backends: [
                    { id: "stub", model: "tiny" },
                    { id: "other", model: "other-model" },
                  ],
                },
              }
            : options?.params?.query?.cursor
              ? {
                  data: {
                    items: [
                      {
                        id: "b",
                        name: "Second",
                        backend_id: "stub",
                        model: null,
                        system_prompt: "",
                        max_steps: 8,
                        archived: true,
                      },
                    ],
                    next_cursor: null,
                  },
                }
              : {
                  data: {
                    items: [
                      {
                        id: "a",
                        name: "First",
                        backend_id: "stub",
                        model: null,
                        system_prompt: "",
                        max_steps: 8,
                        archived: false,
                      },
                    ],
                    next_cursor: "next",
                  },
                },
      ),
  );
});
afterEach(cleanup);

it("loads multiple pages and shows active and archived records", async () => {
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  expect(screen.getByRole("link", { name: /First/ }).getAttribute("href")).toBe(
    "#/agents/a",
  );
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Second")).toBeTruthy();
  expect(screen.getAllByText("Archived").length).toBeGreaterThan(0);
  await selectAgent("Second");
  expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
  await selectAgent("First");
  expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
});

it("shows a complete affected-chat summary only on the edit form", async () => {
  mocks.get.mockImplementation(
    (
      path: string,
      options?: { params?: { query?: { cursor?: string; agent_id?: string } } },
    ) => {
      if (path === "/backends")
        return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
      if (path === "/sessions") {
        expect(options?.params?.query?.agent_id).toBe("a");
        return Promise.resolve({
          data: {
            items: [
              {
                id: "recent",
                agent_id: "a",
                title: "Recent chat",
                updated_at: new Date().toISOString(),
              },
              {
                id: "untitled",
                agent_id: "a",
                title: "",
                updated_at: new Date().toISOString(),
              },
              {
                id: "older",
                agent_id: "a",
                title: "Hidden older title",
                updated_at: "2000-01-01T00:00:00Z",
              },
            ],
            next_cursor: null,
          },
        });
      }
      return Promise.resolve({
        data: {
          items: [
            {
              id: "a",
              name: "First",
              backend_id: "stub",
              model: null,
              system_prompt: "",
              max_steps: 8,
              archived: false,
            },
          ],
          next_cursor: null,
        },
      });
    },
  );
  renderAgents();
  await openEdit("First");
  const summary = await screen.findByRole("heading", {
    name: "Chats affected by these settings",
  });
  expect(
    summary.compareDocumentPosition(
      screen.getByRole("button", { name: "Save" }),
    ) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(await screen.findByText("Recent chat")).toBeTruthy();
  expect(await screen.findByText("Untitled")).toBeTruthy();
  expect(await screen.findByText("Earlier: 1 chat")).toBeTruthy();
  expect(screen.queryByText("Hidden older title")).toBeNull();
  expect(
    screen.getByText("Changes apply from each chat’s next turn."),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  expect(
    screen.queryByRole("heading", { name: "Chats affected by these settings" }),
  ).toBeNull();
});

it("shows zero earlier chats when an agent has no sessions", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [] } });
    if (path === "/sessions")
      return Promise.resolve({ data: { items: [], next_cursor: null } });
    return Promise.resolve({
      data: {
        items: [
          {
            id: "a",
            name: "First",
            backend_id: "stub",
            model: null,
            system_prompt: "",
            max_steps: 8,
            archived: false,
          },
        ],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(await screen.findByText("Earlier: 0 chats")).toBeTruthy();
  expect(document.querySelector(".affected-chats ul")).toBeNull();
});

it("hides partial results on failure and retries the complete summary", async () => {
  let failed = false;
  mocks.patch.mockResolvedValue({
    data: { id: "a" },
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/sessions") {
      if (!failed) {
        failed = true;
        return Promise.reject(new Error("offline"));
      }
      return Promise.resolve({
        data: {
          items: [
            {
              id: "recent",
              agent_id: "a",
              title: "Recent",
              updated_at: new Date().toISOString(),
            },
          ],
          next_cursor: null,
        },
      });
    }
    return Promise.resolve({
      data: {
        items: [
          {
            id: "a",
            name: "First",
            backend_id: "stub",
            model: null,
            system_prompt: "",
            max_steps: 8,
            archived: false,
          },
        ],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(
    await screen.findByText(/Affected chats are unavailable/),
  ).toBeTruthy();
  expect(screen.queryByText(/Earlier:/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Recent")).toBeTruthy();
  expect(await screen.findByText("Earlier: 0 chats")).toBeTruthy();
});

it("keeps valid settings saveable when the affected-chat request fails", async () => {
  mocks.patch.mockResolvedValue({
    data: agentFixture({ name: "Still editable" }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/sessions") return Promise.reject(new Error("offline"));
    return Promise.resolve({
      data: {
        items: [
          {
            id: "a",
            name: "First",
            backend_id: "stub",
            model: null,
            system_prompt: "",
            max_steps: 8,
            archived: false,
          },
        ],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(
    await screen.findByText(/Affected chats are unavailable/),
  ).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Still editable" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { name: "Still editable" } }),
    ),
  );
});

it("does not show a late summary from the previously edited agent", async () => {
  let resolveFirst: ((value: unknown) => void) | undefined;
  mocks.get.mockImplementation(
    (
      path: string,
      options?: { params?: { query?: { agent_id?: string } } },
    ) => {
      if (path === "/backends")
        return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
      if (path === "/sessions" && options?.params?.query?.agent_id === "a")
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      if (path === "/sessions")
        return Promise.resolve({
          data: {
            items: [
              {
                id: "b-chat",
                agent_id: "b",
                title: "Second agent chat",
                updated_at: new Date().toISOString(),
              },
            ],
            next_cursor: null,
          },
        });
      return Promise.resolve({
        data: {
          items: [
            {
              id: "a",
              name: "First",
              backend_id: "stub",
              model: null,
              system_prompt: "",
              max_steps: 8,
              archived: false,
            },
            {
              id: "b",
              name: "Second",
              backend_id: "stub",
              model: null,
              system_prompt: "",
              max_steps: 8,
              archived: false,
            },
          ],
          next_cursor: null,
        },
      });
    },
  );
  renderAgents();
  await selectAgent("First");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(await screen.findByText("Loading affected chats…")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await selectAgent("Second");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(await screen.findByText("Second agent chat")).toBeTruthy();
  resolveFirst?.({
    data: {
      items: [
        {
          id: "a-chat",
          agent_id: "a",
          title: "First agent chat",
          updated_at: new Date().toISOString(),
        },
      ],
      next_cursor: null,
    },
  });
  await waitFor(() =>
    expect(screen.queryByText("First agent chat")).toBeNull(),
  );
  expect(screen.getByText("Second agent chat")).toBeTruthy();
});

it("offers a retry after the agent list fails", async () => {
  let failed = false;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [] } });
    if (!failed) {
      failed = true;
      return Promise.reject(new Error("offline"));
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  expect(await screen.findByText(/Could not load agents/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No agents yet.")).toBeTruthy();
});

it("creates with the backend default, empty prompt, and 100 steps", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  await screen.findByText("First");
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: " Writer " },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/agents", {
    body: {
      name: "Writer",
      backend_id: "stub",
      model: null,
      system_prompt: "",
      max_steps: 100,
    },
  });
});

it("creates workspace agents, reopens their scope, and clears scope with null", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "workspace-a";
  mocks.post.mockResolvedValue({
    data: agentFixture({
      id: "new",
      name: "Scoped",
      max_steps: 100,
      workspace_id: "workspace-a",
    }),
    response: { status: 201 },
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Scoped", max_steps: 100 }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/agents/{agent_id}"
          ? {
              data: agentFixture({
                id: "new",
                name: "Scoped",
                max_steps: 100,
                workspace_id: "workspace-a",
              }),
            }
          : {
              data: {
                items: [
                  {
                    id: "a",
                    name: "Bound",
                    backend_id: "stub",
                    model: null,
                    system_prompt: "",
                    max_steps: 8,
                    archived: false,
                    workspace_id: "workspace-a",
                  },
                ],
                next_cursor: null,
              },
            },
    ),
  );
  renderAgents();
  await screen.findByText("Bound");
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Scoped" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: {
        name: "Scoped",
        backend_id: "stub",
        model: null,
        system_prompt: "",
        max_steps: 100,
        workspace_id: "workspace-a",
      },
    }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  expect(
    ((await screen.findByLabelText("Availability")) as HTMLSelectElement).value,
  ).toBe("workspace");
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "global" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { workspace_id: null } }),
    ),
  );
});

it("keeps global scope control available without a workspace and omits it on older servers", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = null;
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(
    (screen.getByRole("option", { name: "Workspace" }) as HTMLOptionElement)
      .disabled,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  cleanup();
  connection.capabilities = ["agents"];
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(screen.queryByLabelText("Availability")).toBeNull();
});

it("creates an Agent with Skill selections kept in selection order across pages", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) => {
      if (path === "/backends")
        return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
      if (path === "/skills")
        return Promise.resolve(
          options?.params?.query?.cursor
            ? {
                data: {
                  items: [
                    {
                      id: "s2",
                      name: "Second skill",
                      description: "Two",
                      body: "",
                      project_label: null,
                    },
                  ],
                  next_cursor: null,
                },
              }
            : {
                data: {
                  items: [
                    {
                      id: "s1",
                      name: "First skill",
                      description: "One",
                      body: "",
                      project_label: null,
                    },
                  ],
                  next_cursor: "next",
                },
              },
        );
      return Promise.resolve({ data: { items: [], next_cursor: null } });
    },
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Skilled" },
  });
  fireEvent.click(await screen.findByLabelText(/First skill/));
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  fireEvent.click(await screen.findByLabelText(/Second skill/));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_ids: ["s1", "s2"] }),
    }),
  );
});

it("creates an Agent with ordered integrations and shows configuration status", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/integrations"
          ? {
              data: [
                {
                  id: "exa",
                  name: "Exa",
                  endpoint: "https://api.exa.ai",
                  skill_id: null,
                  has_api_key: true,
                  status: "ready",
                },
                {
                  id: "other",
                  name: "Other",
                  endpoint: "https://other.example",
                  skill_id: null,
                  has_api_key: false,
                  status: "needs_api_key",
                },
              ],
            }
          : { data: { items: [], next_cursor: null } },
    ),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Researcher" },
  });
  fireEvent.click(await screen.findByLabelText(/Exa/));
  fireEvent.click(await screen.findByLabelText(/Other/));
  expect(screen.getByText("needs_api_key")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa", "other"] }),
    }),
  );
});

it("edits an existing unavailable integration selection without losing status", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      id: "agent",
      name: "Researcher",
      max_steps: 10,
      integration_ids: ["exa", "other"],
    }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/integrations"
          ? {
              data: [
                {
                  id: "exa",
                  name: "Exa",
                  endpoint: "https://api.exa.ai",
                  skill_id: null,
                  has_api_key: true,
                  status: "credential_unavailable",
                },
                {
                  id: "other",
                  name: "Other",
                  endpoint: "https://other.example",
                  skill_id: null,
                  has_api_key: true,
                  status: "ready",
                },
              ],
            }
          : {
              data: {
                items: [
                  {
                    id: "agent",
                    name: "Researcher",
                    backend_id: "stub",
                    model: null,
                    system_prompt: "",
                    max_steps: 10,
                    archived: false,
                    integration_ids: ["exa"],
                  },
                ],
                next_cursor: null,
              },
            },
    ),
  );
  renderAgents();
  await openEdit("Researcher");
  const unavailable = await screen.findByLabelText<HTMLInputElement>(/Exa/);
  expect(unavailable.checked).toBe(true);
  expect(screen.getByText("credential_unavailable")).toBeTruthy();
  fireEvent.click(await screen.findByLabelText(/Other/));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { integration_ids: ["exa", "other"] } }),
    ),
  );
});

it("selects both catalog providers for an Agent", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/integrations"
          ? {
              data: [
                {
                  id: "exa",
                  name: "Exa",
                  endpoint: "https://api.exa.ai",
                  skill_id: null,
                  has_api_key: true,
                  status: "ready",
                },
                {
                  id: "tavily",
                  name: "Tavily",
                  endpoint: "https://api.tavily.com",
                  skill_id: "tavily-skill",
                  has_api_key: true,
                  status: "ready",
                },
              ],
            }
          : { data: { items: [], next_cursor: null } },
    ),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Researcher" },
  });
  fireEvent.click(await screen.findByLabelText(/Exa/));
  fireEvent.click(await screen.findByLabelText(/Tavily/));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa", "tavily"] }),
    }),
  );
});

it("omits integration controls and requests on servers without the capability", async () => {
  connection.capabilities = ["agents"];
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(screen.queryByText("Integrations", { selector: "legend" })).toBeNull();
  expect(mocks.get.mock.calls.some(([path]) => path === "/integrations")).toBe(
    false,
  );
});

it("creates and clears selected memory tools only when the capability is advertised", async () => {
  connection.capabilities = ["agents", "agent-memory-tools"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : { data: { items: [], next_cursor: null } },
    ),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Memory agent" },
  });
  fireEvent.click(await screen.findByLabelText("Search memory"));
  fireEvent.click(await screen.findByLabelText("Add memory entry"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({
        memory_tools: ["memory_search", "memory_add"],
      }),
    }),
  );

  mocks.post.mockClear();
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      id: "agent",
      name: "Memory agent",
      max_steps: 10,
      memory_tools: [],
    }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : {
            data: {
              items: [
                {
                  id: "agent",
                  name: "Memory agent",
                  backend_id: "stub",
                  model: null,
                  system_prompt: "",
                  max_steps: 10,
                  archived: false,
                  memory_tools: ["memory_search"],
                },
              ],
              next_cursor: null,
            },
          },
    ),
  );
  cleanup();
  renderAgents();
  await openEdit("Memory agent");
  const search =
    await screen.findByLabelText<HTMLInputElement>("Search memory");
  expect(search.checked).toBe(true);
  fireEvent.click(search);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { memory_tools: [] } }),
    ),
  );
});

it("resolves a saved Skill outside loaded pages and sends an explicit empty array when detached", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.patch.mockResolvedValue({
    data: agentFixture({ skill_ids: [] }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/skills/{skill_id}"
          ? {
              data: {
                id: "saved",
                name: "Saved skill",
                description: "Outside page",
                body: "",
                project_label: null,
              },
            }
          : path === "/skills"
            ? { data: { items: [], next_cursor: null } }
            : {
                data: {
                  items: [
                    {
                      id: "a",
                      name: "First",
                      backend_id: "stub",
                      model: null,
                      system_prompt: "",
                      max_steps: 8,
                      archived: false,
                      skill_ids: ["saved"],
                    },
                  ],
                  next_cursor: null,
                },
              },
    ),
  );
  renderAgents();
  await openEdit("First");
  const saved = await screen.findByLabelText(/Saved skill/);
  expect((saved as HTMLInputElement).checked).toBe(true);
  fireEvent.click(saved);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { skill_ids: [] } }),
    ),
  );
});

it("keeps unrelated edits saveable when the Skill catalogue fails", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.patch.mockResolvedValue({
    data: agentFixture({ name: "Still editable", skill_ids: ["saved"] }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills") return Promise.reject(new Error("offline"));
    return Promise.resolve({
      data: {
        items: [
          {
            id: "a",
            name: "First",
            backend_id: "stub",
            model: null,
            system_prompt: "",
            max_steps: 8,
            archived: false,
            skill_ids: ["saved"],
          },
        ],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(await screen.findByText(/Could not load Skills/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Still editable" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { name: "Still editable" } }),
    ),
  );
});

it("retains a missing attachment until the user explicitly removes it", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/skills/{skill_id}"
          ? {
              data: undefined,
              error: { title: "Not found", code: "skill_not_found" },
              response: { status: 404 },
            }
          : path === "/skills"
            ? { data: { items: [], next_cursor: null } }
            : {
                data: {
                  items: [
                    {
                      id: "a",
                      name: "First",
                      backend_id: "stub",
                      model: null,
                      system_prompt: "",
                      max_steps: 8,
                      archived: false,
                      skill_ids: ["missing"],
                    },
                  ],
                  next_cursor: null,
                },
              },
    ),
  );
  renderAgents();
  await openEdit("First");
  expect(
    await screen.findByText(/Selected Skill “missing” could not be loaded/),
  ).toBeTruthy();
  expect(
    (await screen.findByLabelText(/missing/)) as HTMLInputElement,
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove selection" }));
  await waitFor(() => expect(screen.queryByLabelText("missing")).toBeNull());
});

it("creates an Agent with the exact selected catalog identifier", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["agents", "backend-model-catalog"] },
      });
    if (path === "/backends")
      return Promise.resolve({
        data: {
          backends: [
            { id: "ollama", kind: "ollama", supports_model_catalog: true },
          ],
        },
      });
    if (path === "/backends/{backend_id}/models")
      return Promise.resolve({
        data: { models: [{ id: "org/model:Q4_K_M" }] },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Catalog agent" },
  });
  await screen.findByRole("option", { name: "org/model:Q4_K_M" });
  fireEvent.change(screen.getByLabelText("Model"), {
    target: { value: "org/model:Q4_K_M" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: {
        name: "Catalog agent",
        backend_id: "ollama",
        model: "org/model:Q4_K_M",
        system_prompt: "",
        max_steps: 100,
      },
    }),
  );
});

it("requires a new choice when a refreshed catalog removes the selected model", async () => {
  let refreshes = 0;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["agents", "backend-model-catalog"] },
      });
    if (path === "/backends")
      return Promise.resolve({
        data: {
          backends: [
            { id: "ollama", kind: "ollama", supports_model_catalog: true },
          ],
        },
      });
    if (path === "/backends/{backend_id}/models") {
      refreshes += 1;
      return Promise.resolve({
        data: {
          models: refreshes === 1 ? [{ id: "model-a" }] : [{ id: "model-b" }],
        },
      });
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Catalog agent" },
  });
  await screen.findByRole("option", { name: "model-a" });
  fireEvent.change(screen.getByLabelText("Model"), {
    target: { value: "model-a" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /saved model is no longer listed/i,
  );
  expect(
    (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(mocks.post).not.toHaveBeenCalled();
});

it("sends changed edit fields as merge patch and archives after confirmation", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "workspace-a";
  let listed = agentFixture({ workspace_id: "workspace-a" });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : { data: { items: [listed], next_cursor: null } },
    ),
  );
  mocks.patch.mockImplementation((_path: string, options) => {
    listed = { ...listed, ...options.body };
    return Promise.resolve({ data: listed, response: { status: 200 } });
  });
  mocks.post.mockImplementation(() => {
    listed = { ...listed, archived: true };
    return Promise.resolve({ data: listed, response: { status: 200 } });
  });
  renderAgents();
  await openEdit("First");
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Renamed" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { name: "Renamed" },
      }),
    ),
  );
  expect(
    await screen.findByRole("heading", { level: 2, name: "Renamed" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  expect(await screen.findByRole("dialog")).toBeTruthy();
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", {
      name: "Archive",
    }),
  );
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents/{agent_id}/archive", {
      params: { path: { agent_id: "a" } },
    }),
  );
  expect(await screen.findByText("Archived", { selector: "p" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
});

it("clears an old explicit model when the backend changes", async () => {
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      backend_id: "other",
      model: null,
      system_prompt: "prompt",
    }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? {
            data: {
              backends: [
                { id: "stub", model: "tiny" },
                { id: "other", model: "other-model" },
              ],
            },
          }
        : {
            data: {
              items: [
                {
                  id: "a",
                  name: "First",
                  backend_id: "stub",
                  model: "legacy-model",
                  system_prompt: "prompt",
                  max_steps: 8,
                  archived: false,
                },
              ],
              next_cursor: null,
            },
          },
    ),
  );
  renderAgents();
  await openEdit("First");
  fireEvent.change(screen.getByLabelText("Backend"), {
    target: { value: "other" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { backend_id: "other", model: null } }),
    ),
  );
});

it("cancels archive without mutation and keeps the row active after a failed archive", async () => {
  mocks.post.mockResolvedValue({ response: { status: 500 } });
  renderAgents();
  await selectAgent("First");
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(mocks.post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }),
  );
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
});

it("offers the system information opt-in only when the capability is advertised", async () => {
  connection.capabilities = ["agents", "agent-system-information"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      id: "agent",
      name: "System agent",
      max_steps: 10,
      system_information_enabled: false,
    }),
    response: { status: 200 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "System agent" },
  });
  const toggle = await screen.findByLabelText<HTMLInputElement>(
    /Read-only system inspection/,
  );
  expect(toggle.checked).toBe(false);
  fireEvent.click(toggle);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ system_information_enabled: true }),
    }),
  );

  mocks.post.mockClear();
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : {
            data: {
              items: [
                {
                  id: "agent",
                  name: "System agent",
                  backend_id: "stub",
                  model: null,
                  system_prompt: "",
                  max_steps: 10,
                  archived: false,
                  system_information_enabled: true,
                },
              ],
              next_cursor: null,
            },
          },
    ),
  );
  cleanup();
  renderAgents();
  await openEdit("System agent");
  const saved = await screen.findByLabelText<HTMLInputElement>(
    /Read-only system inspection/,
  );
  expect(saved.checked).toBe(true);
  fireEvent.click(saved);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: { system_information_enabled: false },
      }),
    ),
  );
});

it("omits the system information control and field without the capability", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(screen.queryByLabelText(/Read-only system inspection/)).toBeNull();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Plain agent" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post.mock.calls[0][1].body).not.toHaveProperty(
    "system_information_enabled",
  );
});

it("distinguishes loading and an empty catalog", async () => {
  let resolveAgents: ((value: unknown) => void) | undefined;
  mocks.get.mockImplementation((path: string) =>
    path === "/backends"
      ? Promise.resolve({ data: { backends: [{ id: "stub" }] } })
      : new Promise((resolve) => {
          resolveAgents = resolve;
        }),
  );
  renderAgents();
  expect(screen.getByText("Loading agents…")).toBeTruthy();
  resolveAgents?.({ data: { items: [], next_cursor: null } });
  expect(await screen.findByText("No agents yet.")).toBeTruthy();
  expect(
    screen.queryByText("Select an agent from the list to see its settings."),
  ).toBeNull();
});

it("filters loaded agents, preserves the selection, and reveals later matches", async () => {
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    return Promise.resolve({
      data: options?.params?.query?.cursor
        ? {
            items: [agentFixture({ id: "b", name: "Second" })],
            next_cursor: null,
          }
        : {
            items: [agentFixture({ id: "a", name: "First" })],
            next_cursor: "next",
          },
    });
  });
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  const filter = screen.getByLabelText("Filter agents");
  fireEvent.change(filter, { target: { value: "second" } });
  expect(screen.getByText(/No loaded agents match the filter/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  const second = await screen.findByRole("link", { name: /Second/ });
  fireEvent.click(second);
  expect(
    await screen.findByRole("heading", { level: 2, name: "Second" }),
  ).toBeTruthy();
  expect(second.getAttribute("aria-current")).toBe("true");
  fireEvent.change(filter, { target: { value: "first" } });
  expect(screen.queryByRole("link", { name: /Second/ })).toBeNull();
  expect(
    screen.getByRole("heading", { level: 2, name: "Second" }),
  ).toBeTruthy();
  fireEvent.change(filter, { target: { value: "" } });
  expect(
    (await screen.findByRole("link", { name: /Second/ })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
});

it("resolves a linked agent beyond the loaded pages", async () => {
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({
        data: agentFixture({ id: "b", name: "Second", backend_id: "other" }),
      });
    return Promise.resolve({
      data: options?.params?.query?.cursor
        ? {
            items: [agentFixture({ id: "b", name: "Second" })],
            next_cursor: null,
          }
        : {
            items: [agentFixture({ id: "a", name: "First" })],
            next_cursor: "next",
          },
    });
  });
  renderAgents("b");
  expect(
    await screen.findByRole("heading", { level: 2, name: "Second" }),
  ).toBeTruthy();
  expect(screen.queryByRole("link", { name: /Second/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(
    (await screen.findByRole("link", { name: /Second/ })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
});

it("keeps the list usable when the selected agent is missing", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({
        data: undefined,
        error: { title: "Not found", code: "agent_not_found" },
        response: { status: 404 },
      });
    return Promise.resolve({
      data: {
        items: [agentFixture({ id: "a", name: "First" })],
        next_cursor: null,
      },
    });
  });
  renderAgents("missing");
  expect(await screen.findByText("Agent not found")).toBeTruthy();
  expect(screen.getByRole("link", { name: /First/ })).toBeTruthy();
});

it("retries a failed agent detail read", async () => {
  let failed = false;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}") {
      if (!failed) {
        failed = true;
        return Promise.reject(new Error("offline"));
      }
      return Promise.resolve({
        data: agentFixture({ id: "b", name: "Recovered" }),
      });
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents("b");
  expect(await screen.findByText(/Could not load the agent/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(
    await screen.findByRole("heading", { level: 2, name: "Recovered" }),
  ).toBeTruthy();
});

it("hides an ineligible detail and shows it after a workspace change", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "w1";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({
        data: agentFixture({
          id: "b",
          name: "Elsewhere",
          workspace_id: "w2",
        }),
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents("b");
  expect(await screen.findByText("Agent unavailable")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Elsewhere" })).toBeNull();
  cleanup();
  connection.active_workspace_id = "w2";
  renderAgents("b");
  expect(
    await screen.findByRole("heading", { level: 2, name: "Elsewhere" }),
  ).toBeTruthy();
});

it("deduplicates an agent that appears on two loaded pages", async () => {
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    return Promise.resolve({
      data: options?.params?.query?.cursor
        ? {
            items: [
              agentFixture({ id: "a", name: "Renamed" }),
              agentFixture({ id: "b", name: "Second" }),
            ],
            next_cursor: null,
          }
        : {
            items: [agentFixture({ id: "a", name: "First" })],
            next_cursor: "next",
          },
    });
  });
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Renamed")).toBeTruthy();
  expect(screen.getAllByRole("link", { name: /Renamed/ })).toHaveLength(1);
  expect(screen.queryByText("First")).toBeNull();
  expect(screen.getByRole("link", { name: /Second/ })).toBeTruthy();
});

it("keeps loaded rows and retries after a later page fails", async () => {
  let failed = false;
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (!options?.params?.query?.cursor)
      return Promise.resolve({
        data: {
          items: [agentFixture({ id: "a", name: "First" })],
          next_cursor: "next",
        },
      });
    if (!failed) {
      failed = true;
      return Promise.reject(new Error("offline"));
    }
    return Promise.resolve({
      data: {
        items: [agentFixture({ id: "b", name: "Second" })],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText(/Could not load agents/)).toBeTruthy();
  expect(screen.getByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Second")).toBeTruthy();
});

it("keeps a failed save draft in the detail pane", async () => {
  mocks.patch.mockResolvedValue({
    data: undefined,
    error: { title: "Name conflict", code: "agent_name_conflict" },
    response: { status: 409 },
  });
  renderAgents();
  await openEdit("First");
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Draft name" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Name conflict")).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Draft name",
  );
});

it("reconciles a created agent with the detail and loaded list", async () => {
  let listed = [agentFixture()];
  mocks.post.mockImplementation(() => {
    const saved = agentFixture({ id: "new", name: "Created", max_steps: 100 });
    listed = [...listed, saved];
    return Promise.resolve({ data: saved, response: { status: 201 } });
  });
  mocks.get.mockImplementation((path: string) =>
    path === "/backends"
      ? Promise.resolve({ data: { backends: [{ id: "stub" }] } })
      : path === "/agents/{agent_id}"
        ? Promise.resolve({
            data: agentFixture({
              id: "new",
              name: "Created",
              max_steps: 100,
            }),
          })
        : Promise.resolve({
            data: { items: listed, next_cursor: null },
          }),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Created" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByRole("heading", { level: 2, name: "Created" }),
  ).toBeTruthy();
  expect(
    (await screen.findByRole("link", { name: /Created/ })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
});
