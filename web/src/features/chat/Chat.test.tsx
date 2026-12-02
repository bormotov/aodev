// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import example from "../../../../api/examples/message.example.json";
import { Chat, ConversationDetails } from "./Chat";
import type { Event } from "./turnReducer";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
  stream: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    POST: mocks.post,
    PATCH: mocks.patch,
    DELETE: mocks.del,
  }),
}));
vi.mock("../../api/stream", () => ({ streamTurn: mocks.stream }));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
  active_workspace_id: null as string | null,
};
function renderChat() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const tree = (
    <QueryClientProvider client={client}>
      <Chat connection={connection} sessionId="s1" onUnauthorized={() => {}} />
    </QueryClientProvider>
  );
  const view = render(tree);
  return { ...view, rerenderChat: () => view.rerender(tree) };
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) => {
      if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
      if (path === "/sessions/{session_id}")
        return { data: { id: "s1", title: "", active_turn_id: null } };
      if (path.endsWith("/messages"))
        return {
          data: options?.params?.query?.cursor
            ? {
                items: [
                  {
                    ...example,
                    id: "second",
                    content: [{ type: "text", text: "Second page" }],
                  },
                ],
                next_cursor: null,
              }
            : { items: [example], next_cursor: "next" },
        };
      return { data: { id: "t1", status: "finished" } };
    },
  );
  mocks.stream.mockResolvedValue(undefined);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("resolves a deep-linked session's current project name by stored project ID", async () => {
  connection.capabilities = ["sessions", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "Chat", project_id: "p1" } };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      return { data: { id: "p1", name: "Renamed project", directory: null } };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { items: [], next_cursor: null } };
  });
  renderChat();
  expect(await screen.findByText("Project Renamed project")).toBeTruthy();
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects/{project_id}",
    expect.objectContaining({
      params: { path: { workspace_id: "workspace-a", project_id: "p1" } },
    }),
  );
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
});

it("keeps the composer usable when a session project cannot be resolved", async () => {
  connection.capabilities = ["sessions", "projects"];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "Chat", project_id: "missing" } };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      throw new Error("offline");
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { items: [], next_cursor: null } };
  });
  renderChat();
  expect(await screen.findByText("Project unavailable")).toBeTruthy();
  expect(
    (screen.getByLabelText("Message") as HTMLTextAreaElement).disabled,
  ).toBe(false);
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
});

it("shows a missing session view with a link back", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) =>
    path === "/sessions/{session_id}"
      ? {
          response: { status: 404 },
          error: { code: "session_not_found", title: "Not found" },
        }
      : original(path, options),
  );
  renderChat();
  expect(await screen.findByText("Session not found")).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "Back to sessions" }).getAttribute("href"),
  ).toBe("#/");
  expect(screen.queryByLabelText("Message")).toBeNull();
});

it("shows the current agent identity and model in Details", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          agent_id: "agent-1",
          agent: {
            backend_id: "stub",
            system_prompt: "current prompt",
            max_steps: 4,
            model: "model-v1",
          },
          participants: [{ kind: "agent", id: "agent-1", label: "Writer" }],
        },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { items: [], next_cursor: null } };
  });
  renderChat();
  expect(await screen.findByText("Agent Writer")).toBeTruthy();
  render(
    <ConversationDetails
      session={
        {
          id: "s1",
          title: "",
          agent_id: "agent-1",
          agent: {
            backend_id: "stub",
            system_prompt: "current prompt",
            max_steps: 4,
            model: "model-v1",
          },
          participants: [{ kind: "agent", id: "agent-1", label: "Writer" }],
        } as never
      }
      onCopySessionId={() => {}}
    />,
  );
  expect(await screen.findByText("agent-1")).toBeTruthy();
  expect(screen.getByText("model-v1")).toBeTruthy();
  expect(screen.getByText("current prompt")).toBeTruthy();
});

it("refreshes Details from the current agent while a turn is active", async () => {
  const user = userEvent.setup();
  let sessionReads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}") {
      sessionReads += 1;
      return {
        data: {
          id: "s1",
          title: "",
          agent_id: "agent-1",
          active_turn_id: "turn-1",
          agent: {
            backend_id: "stub",
            system_prompt: sessionReads === 1 ? "before edit" : "after edit",
            max_steps: sessionReads === 1 ? 4 : 19,
            skills: [],
          },
          participants: [{ kind: "agent", id: "agent-1", label: "Writer" }],
        },
      };
    }
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { items: [], next_cursor: null } };
  });
  renderChat();
  await screen.findByText("Agent Writer");
  await user.click(screen.getByRole("button", { name: "More actions" }));
  await user.click(await screen.findByRole("menuitem", { name: "Details" }));
  expect(await screen.findByText("after edit")).toBeTruthy();
  expect(screen.getByText("19")).toBeTruthy();
  expect(sessionReads).toBe(2);
});

it("opens Conversation Details from the header menu", async () => {
  const user = userEvent.setup();
  renderChat();
  await screen.findByText("Second page");
  await user.click(screen.getByRole("button", { name: "More actions" }));
  await user.click(await screen.findByRole("menuitem", { name: "Details" }));
  const details = await screen.findByRole("dialog", { name: "Details" });
  expect(details).toBeTruthy();
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "Close details" }),
  );
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "Details" })).toBeNull(),
  );
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "More actions" }),
  );
});

it("uses the agent ID as the header fallback and keeps legacy sessions valid", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          agent_id: "agent-fallback",
          agent: null,
          participants: [],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    return { data: { items: [], next_cursor: null } };
  });
  renderChat();
  expect(await screen.findByText("Agent agent-fallback")).toBeTruthy();
});

it("shows the current attached Skill values with the safe Markdown renderer", () => {
  render(
    <ConversationDetails
      session={
        {
          id: "s-captured",
          title: "",
          agent_id: "agent-1",
          agent: {
            backend_id: "stub",
            system_prompt: "",
            max_steps: 8,
            skills: [
              {
                id: "skill-1",
                name: "Captured name",
                description: "Captured description",
                body: "# Captured body\n\n<script>unsafe()</script>\n\n![remote](https://example.invalid/x.png)\n\n[safe](https://example.com)",
              },
            ],
          },
        } as never
      }
      onCopySessionId={() => {}}
    />,
  );
  expect(screen.getByText("Captured name")).toBeTruthy();
  expect(screen.getByText("Captured description")).toBeTruthy();
  fireEvent.click(screen.getByText("Captured name"));
  expect(screen.getByRole("heading", { name: "Captured body" })).toBeTruthy();
  expect(document.querySelector("script")).toBeNull();
  expect(document.querySelector("img")).toBeNull();
  expect(
    document.querySelector(".session-skill-body a")?.getAttribute("rel"),
  ).toBe("noopener noreferrer");
  expect(mocks.get).not.toHaveBeenCalledWith("/skills", expect.anything());
});

it("distinguishes no attached Skills from unavailable Skill data", () => {
  const empty = render(
    <ConversationDetails
      session={
        {
          id: "s-empty",
          title: "",
          agent: {
            backend_id: "stub",
            system_prompt: "",
            max_steps: 8,
            skills: [],
          },
        } as never
      }
      onCopySessionId={() => {}}
    />,
  );
  expect(
    screen.getByText("No Skills are attached to this agent."),
  ).toBeTruthy();
  empty.unmount();
  render(
    <ConversationDetails
      session={
        {
          id: "s-legacy",
          title: "",
          agent: { backend_id: "stub", system_prompt: "", max_steps: 8 },
        } as never
      }
      onCopySessionId={() => {}}
    />,
  );
  expect(screen.getAllByText("not available").length).toBeGreaterThan(0);
});

it("renders the composer in the page footer and keeps its draft", async () => {
  const { container, rerenderChat } = renderChat();
  await screen.findByText("Second page");
  expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
  const composer = screen.getByLabelText("Message");
  expect(container.querySelector(".page-footer")?.contains(composer)).toBe(
    true,
  );
  fireEvent.change(composer, { target: { value: "unfinished draft" } });
  rerenderChat();
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe(
    "unfinished draft",
  );
});

it("scrolls the page content when the transcript grows", async () => {
  const { container } = renderChat();
  await screen.findByText("Second page");
  const content = container.querySelector(".page-content") as HTMLElement;
  Object.defineProperty(content, "scrollHeight", {
    configurable: true,
    value: 640,
  });
  mocks.post.mockResolvedValue({
    data: { id: "t1", user_message_id: "new" },
    response: { ok: true },
  });
  const composer = screen.getByLabelText("Message");
  fireEvent.change(composer, { target: { value: "hello" } });
  fireEvent.keyDown(composer, { key: "Enter" });
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(content.scrollTop).toBe(640));
});

it("keeps the transcript pinned to the bottom as a reply grows within a step", async () => {
  let streamOptions: {
    onFrame: (frame: object) => boolean;
  } | null = null;
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) =>
    path === "/sessions/{session_id}"
      ? { data: { id: "s1", title: "", active_turn_id: "active" } }
      : original(path, options),
  );
  mocks.stream.mockImplementation(async (options: object) => {
    streamOptions = options as { onFrame: (frame: object) => boolean };
  });
  const { container } = renderChat();
  await waitFor(() => expect(streamOptions).not.toBeNull());
  await screen.findByText("Second page");
  const content = container.querySelector(".page-content") as HTMLElement;
  Object.defineProperty(content, "scrollHeight", {
    configurable: true,
    value: 800,
  });
  // A first delta for the step scrolls the region.
  content.scrollTop = 0;
  await act(async () => {
    streamOptions?.onFrame({
      id: "1",
      data: JSON.stringify({
        type: "model.delta",
        step: 1,
        part: "text",
        text: "Hello",
      }),
    });
  });
  expect(content.scrollTop).toBe(800);
  // Further text growth within the same step keeps it pinned to the bottom.
  content.scrollTop = 0;
  await act(async () => {
    streamOptions?.onFrame({
      id: "2",
      data: JSON.stringify({
        type: "model.delta",
        step: 1,
        part: "text",
        text: " world",
      }),
    });
  });
  expect(content.scrollTop).toBe(800);
});

it("loads all transcript pages and sends on Enter but not Shift+Enter", async () => {
  renderChat();
  expect(await screen.findByText("Second page")).toBeTruthy();
  const composer = screen.getByLabelText("Message");
  fireEvent.change(composer, { target: { value: "hello" } });
  fireEvent.keyDown(composer, { key: "Enter", shiftKey: true });
  expect(mocks.post).not.toHaveBeenCalled();
  mocks.post.mockResolvedValue({
    data: { id: "t1", user_message_id: "new" },
    response: { ok: true },
  });
  fireEvent.keyDown(composer, { key: "Enter" });
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  expect(await screen.findByText("hello")).toBeTruthy();
});

it("does not automatically resend an uncertain submission", async () => {
  mocks.post.mockRejectedValue(new TypeError("offline"));
  renderChat();
  await screen.findByText("Second page");
  const composer = screen.getByLabelText("Message");
  fireEvent.change(composer, { target: { value: "hello" } });
  fireEvent.keyDown(composer, { key: "Enter" });
  expect((await screen.findByRole("alert")).textContent).toContain(
    "avoid sending twice",
  );
  expect(mocks.post).toHaveBeenCalledTimes(1);
});

it("attaches to the active turn after a busy response", async () => {
  let sessionReads = 0;
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}" && ++sessionReads > 1)
      return { data: { id: "s1", title: "", active_turn_id: "active" } };
    return original(path, options);
  });
  mocks.post.mockResolvedValue({
    response: { status: 409, ok: false },
    error: { code: "session_busy" },
  });
  renderChat();
  await screen.findByText("Second page");
  fireEvent.change(screen.getByLabelText("Message"), {
    target: { value: "unsent" },
  });
  fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
  await waitFor(() => expect(mocks.stream).toHaveBeenCalled());
  expect(document.querySelector("article")?.textContent).not.toContain(
    "unsent",
  );
});

it("renders interleaved producers in order and replaces drafts with persisted messages", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  const first = { kind: "agent", id: "first" };
  const second = { kind: "agent", id: "second" };
  let finished = false;
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}") {
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: finished ? null : "active",
        },
      };
    }
    if (finished && path.endsWith("/messages")) {
      return {
        data: {
          items: [
            {
              id: "stored",
              role: "assistant",
              author: first,
              content: [{ type: "text", text: "Persisted response" }],
            },
          ],
          next_cursor: null,
        },
      };
    }
    return original(path, options);
  });
  mocks.stream.mockImplementation(
    async (options: { onFrame: NonNullable<typeof onFrame> }) => {
      onFrame = options.onFrame;
    },
  );
  async function emit(id: number, event: Event) {
    await act(async () => {
      if (!onFrame) throw new Error("Stream has not attached");
      onFrame({ id: String(id), data: JSON.stringify(event) });
    });
  }
  renderChat();
  await waitFor(() => expect(onFrame).toBeDefined());
  await screen.findByText("Second page");
  const delta = { type: "model.delta", step: 1, part: "text" } as const;
  await emit(1, { ...delta, author: first, text: "First draft" });
  await emit(2, { ...delta, author: second, text: "Second draft" });
  await emit(2, { ...delta, author: second, text: "Replay duplicate" });
  await emit(3, {
    type: "model.responded",
    step: 1,
    author: first,
    message: {
      id: "m1",
      role: "assistant",
      author: first,
      content: [{ type: "text", text: "First response" }],
    },
  });
  const response = screen.getByText("First response");
  const other = screen.getByText("Second draft");
  expect(
    response.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.queryByText("First draft")).toBeNull();
  expect(screen.queryByText(/Replay duplicate/)).toBeNull();

  finished = true;
  await emit(4, {
    type: "turn.finished",
    turn: {
      id: "active",
      session_id: "s1",
      status: "finished",
      started_at: "2026-01-01T00:00:00Z",
    },
  });
  expect(await screen.findByText("Persisted response")).toBeTruthy();
  expect(await screen.findByText("Assistant reply completed.")).toBeTruthy();
  expect(screen.queryByText("First response")).toBeNull();
  expect(screen.queryByText("Second draft")).toBeNull();
});

it("shows one author heading across consecutive steps by the same agent", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  const author = { kind: "agent", id: "agent-1" };
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: "active",
          participants: [{ kind: "agent", id: "agent-1", label: "Writer" }],
        },
      };
    return original(path, options);
  });
  mocks.stream.mockImplementation(
    async (options: { onFrame: NonNullable<typeof onFrame> }) => {
      onFrame = options.onFrame;
    },
  );
  async function emit(id: number, event: Event) {
    await act(async () => {
      if (!onFrame) throw new Error("Stream has not attached");
      onFrame({ id: String(id), data: JSON.stringify(event) });
    });
  }
  renderChat();
  await waitFor(() => expect(onFrame).toBeDefined());
  await emit(1, {
    type: "model.delta",
    step: 1,
    part: "reasoning",
    author,
    text: "Working it out",
  });
  const thinking = screen.getByTitle("Thinking");
  expect(thinking.getAttribute("data-pulsing")).toBe("true");
  await emit(2, {
    type: "model.delta",
    step: 1,
    part: "text",
    author,
    text: "First draft",
  });
  expect(thinking.hasAttribute("data-pulsing")).toBe(false);
  await emit(3, {
    type: "model.delta",
    step: 2,
    part: "text",
    author,
    text: "Second draft",
  });
  const headings = document.querySelectorAll(".transcript-author-heading");
  expect(headings).toHaveLength(1);
  expect(headings[0].textContent).toContain("Writer");
  expect(screen.getByText("First draft")).toBeTruthy();
  expect(screen.getByText("Second draft")).toBeTruthy();
});

it("starts a new author heading when the agent author changes", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  const first = { kind: "agent", id: "agent-1" };
  const second = { kind: "agent", id: "agent-2" };
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: "active",
          participants: [
            { kind: "agent", id: "agent-1", label: "Writer" },
            { kind: "agent", id: "agent-2", label: "Editor" },
          ],
        },
      };
    return original(path, options);
  });
  mocks.stream.mockImplementation(
    async (options: { onFrame: NonNullable<typeof onFrame> }) => {
      onFrame = options.onFrame;
    },
  );
  async function emit(id: number, event: Event) {
    await act(async () => {
      if (!onFrame) throw new Error("Stream has not attached");
      onFrame({ id: String(id), data: JSON.stringify(event) });
    });
  }
  renderChat();
  await waitFor(() => expect(onFrame).toBeDefined());
  await emit(1, {
    type: "model.delta",
    step: 1,
    part: "text",
    author: first,
    text: "First draft",
  });
  await emit(2, {
    type: "model.delta",
    step: 2,
    part: "text",
    author: second,
    text: "Second draft",
  });
  const headings = document.querySelectorAll(".transcript-author-heading");
  expect(headings).toHaveLength(2);
  expect(headings[0].textContent).toContain("Writer");
  expect(headings[1].textContent).toContain("Editor");
});

it("renders the user role accessibly without a visible heading", async () => {
  renderChat();
  await screen.findByText("Hello, how are you?");
  const userMessage = screen
    .getByText("Hello, how are you?")
    .closest("article");
  expect(userMessage?.getAttribute("aria-label")).toBe("human:local-human");
  // No visible role heading is rendered for any message.
  expect(document.querySelectorAll("article strong")).toHaveLength(0);
});

it("polls and refreshes when replay events have expired", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "", active_turn_id: "active" } };
    if (path.endsWith("/{turn_id}"))
      return {
        data: {
          id: "active",
          session_id: "s1",
          status: "failed",
          reason: "backend_error",
          detail: "failed",
          started_at: "2026-01-01T00:00:00Z",
        },
      };
    return original(path, options);
  });
  mocks.stream.mockImplementation(
    async (options: { onExpired: () => Promise<void> }) => {
      await options.onExpired();
    },
  );
  renderChat();
  expect((await screen.findByRole("alert")).textContent).toContain(
    "backend_error",
  );
  expect(
    mocks.get.mock.calls.some(([path]) => path.endsWith("/{turn_id}")),
  ).toBe(true);
});

it("shows reconnecting after a dropped event stream", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) =>
    path === "/sessions/{session_id}"
      ? { data: { id: "s1", title: "", active_turn_id: "active" } }
      : original(path, options),
  );
  mocks.stream.mockImplementation(
    async (options: { onDisconnect: () => void }) => options.onDisconnect(),
  );
  renderChat();
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Reconnecting",
  );
});

it("deletes the session through the header overflow confirmation", async () => {
  const user = userEvent.setup();
  mocks.del.mockResolvedValue({ response: { ok: true } });
  renderChat();
  await user.click(await screen.findByRole("button", { name: /More actions/ }));
  await screen.findByRole("menuitem", { name: "Delete" });
  await user.click(screen.getByRole("menuitem", { name: "Delete" }));
  await user.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(mocks.del).toHaveBeenCalled());
  expect(
    mocks.del.mock.calls.some(([path]) => path === "/sessions/{session_id}"),
  ).toBe(true);
});

it("applies the backend override once and clears it after acceptance", async () => {
  const user = userEvent.setup();
  let sends = 0;
  mocks.post.mockImplementation(async () => ({
    data: { id: `t${++sends}`, user_message_id: `u${sends}` },
    response: { ok: true },
  }));
  // Finish each turn immediately so the composer re-enables between sends.
  mocks.stream.mockImplementation(
    async (options: { onFrame: (frame: object) => boolean }) => {
      options.onFrame({
        id: "1",
        data: JSON.stringify({
          type: "turn.finished",
          turn: {
            id: "t1",
            session_id: "s1",
            status: "finished",
            started_at: "2026-01-01T00:00:00Z",
          },
        }),
      });
      return true;
    },
  );
  renderChat();
  await screen.findByText("Second page");
  // Pick an explicit backend for this turn from the composer chip.
  await user.click(
    await screen.findByRole("button", { name: /Session default/ }),
  );
  await user.click(await screen.findByRole("menuitem", { name: "stub" }));
  // First send carries the override.
  const composer = screen.getByLabelText("Message");
  await user.type(composer, "first");
  await user.keyboard("{Enter}");
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  expect(mocks.post.mock.calls[0][1].body.overrides).toEqual({
    backend_id: "stub",
  });
  // The override is cleared after acceptance, so the second send has none.
  // Wait for the turn to finish so the Send button returns (not Stop).
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Send" })).toBeTruthy(),
  );
  await user.type(screen.getByLabelText("Message"), "second");
  await user.keyboard("{Enter}");
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(2));
  expect(mocks.post.mock.calls[1][1].body.overrides).toBeUndefined();
});
