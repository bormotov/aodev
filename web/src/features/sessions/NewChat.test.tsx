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
function renderNewChat(onCreated = vi.fn()) {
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
