// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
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
function renderSessions() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const onSelect = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={connection}
        selected=""
        onSelect={onSelect}
        onUnauthorized={() => {}}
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
                  items: [{ ...session, id: "second", title: "Second" }],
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

it("shows the Projects link for a capable workspace and closes the drawer on navigation", async () => {
  const closeNavigation = vi.fn();
  const client = new QueryClient();
  const sidebar = (workspaceId: string | null) => (
    <QueryClientProvider client={client}>
      <Sessions
        connection={{
          ...connection,
          capabilities: ["sessions", "projects"],
          active_workspace_id: workspaceId,
        }}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
        closeNavigation={closeNavigation}
      />
    </QueryClientProvider>
  );
  const { rerender } = render(sidebar(null));
  expect(screen.queryByRole("link", { name: "Projects" })).toBeNull();
  rerender(sidebar("workspace-a"));
  await screen.findByText(session.title);
  const link = screen.getByRole("link", { name: "Projects" });
  expect(link).toHaveAttribute("href", "#/projects");
  fireEvent.click(link);
  expect(closeNavigation).toHaveBeenCalledOnce();
});

it("scopes first and later session pages by project and can restore all sessions", async () => {
  const scopedConnection = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  mocks.get.mockImplementation(async (path: string, options) => {
    if (path === "/workspaces/{workspace_id}/projects")
      return {
        data: { items: [{ id: "p1", name: "Research" }], next_cursor: null },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (options?.params?.query?.project_id)
      return {
        data: options.params.query.cursor
          ? {
              items: [
                { ...session, id: "project-later", title: "Project later" },
              ],
              next_cursor: null,
            }
          : {
              items: [
                { ...session, id: "project-first", title: "Project first" },
              ],
              next_cursor: "project-cursor",
            },
      };
    return {
      data: {
        items: [{ ...session, id: "all", title: "All projects" }],
        next_cursor: null,
      },
    };
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={scopedConnection}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  await screen.findByRole("option", { name: "Research" });
  fireEvent.change(screen.getByLabelText("Filter by project"), {
    target: { value: "p1" },
  });
  expect(await screen.findByText("Project first")).toBeTruthy();
  expect(mocks.get).toHaveBeenCalledWith("/sessions", {
    params: { query: { project_id: "p1" } },
  });
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Project later")).toBeTruthy();
  expect(mocks.get).toHaveBeenCalledWith("/sessions", {
    params: { query: { cursor: "project-cursor", project_id: "p1" } },
  });
  fireEvent.change(screen.getByLabelText("Filter by project"), {
    target: { value: "" },
  });
  expect(await screen.findByText("All projects")).toBeTruthy();
});

it("gates new chat and Agents links on capability and closes the drawer on navigation", async () => {
  const closeNavigation = vi.fn();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const { rerender } = render(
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
  rerender(
    <QueryClientProvider client={client}>
      <Sessions
        connection={connection}
        selected=""
        onSelect={() => {}}
        onUnauthorized={() => {}}
        agentsAvailable
        closeNavigation={closeNavigation}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("link", { name: "Agents" }));
  expect(
    screen.getByRole("link", { name: "Agents" }).getAttribute("href"),
  ).toBe("#/agents");
  expect(closeNavigation).toHaveBeenCalledOnce();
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

it("groups loaded sessions by local date and filters with a limitation notice", async () => {
  const now = new Date();
  const today = {
    ...session,
    id: "today",
    title: "Today chat",
    updated_at: now.toISOString(),
  };
  const earlier = {
    ...session,
    id: "earlier",
    title: "Earlier chat",
    updated_at: new Date(now.getTime() - 3 * 86_400_000).toISOString(),
  };
  mocks.get.mockImplementation(async () => ({
    data: { items: [today, earlier], next_cursor: null },
  }));
  renderSessions();
  expect(await screen.findByText("Today chat")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Today" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Previous 7 days" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "earlier" },
  });
  expect(screen.getByText("Earlier chat")).toBeTruthy();
  expect(screen.queryByText("Today chat")).toBeNull();
  expect(screen.getByText(/Only loaded sessions are searched/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "no such session" },
  });
  expect(screen.getByText("No loaded sessions match.")).toBeTruthy();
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
      items: [{ ...session, id: "running", active_turn_id: "t1" }],
      next_cursor: null,
    },
  }));
  renderSessions();
  expect(await screen.findByText(ui.running)).toBeTruthy();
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
