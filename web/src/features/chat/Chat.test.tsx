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
import example from "../../../../api/examples/message.example.json";
import type { components } from "../../api/schema";
import { Chat, ConversationDetails } from "./Chat";
import type { Event } from "./turnReducer";

type BackendErrorQueryOptions = {
  params?: {
    path: { session_id: string };
    query?: { cursor?: string; limit?: number };
  };
};

const mocks = vi.hoisted(() => ({
  createApi: vi.fn(),
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
  stream: vi.fn(),
  sessionStream: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: (baseUrl: string) => {
    mocks.createApi(baseUrl);
    return {
      GET: mocks.get,
      POST: mocks.post,
      PATCH: mocks.patch,
      DELETE: mocks.del,
    };
  },
}));
vi.mock("../../api/stream", () => ({
  streamTurn: mocks.stream,
  streamEvents: mocks.sessionStream,
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
  active_workspace_id: null as string | null,
};
function renderChat(
  chatConnection = connection,
  panelTab?: string,
  cardId?: string,
  cardProjectId?: string,
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const tree = (
    sessionId: string,
    tab: string | undefined = panelTab,
    card: string | undefined = cardId,
    cardProject: string | undefined = cardProjectId,
  ) => (
    <QueryClientProvider client={client}>
      <Chat
        key={sessionId}
        connection={chatConnection}
        sessionId={sessionId}
        panelTab={tab}
        cardId={card}
        cardProjectId={cardProject}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>
  );
  const view = render(tree("s1"));
  return {
    ...view,
    client,
    rerenderChat: (
      sessionId = "s1",
      tab: string | undefined = panelTab,
      card: string | undefined = cardId,
      cardProject: string | undefined = cardProjectId,
    ) => view.rerender(tree(sessionId, tab, card, cardProject)),
  };
}

async function openResponders() {
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "More actions" }));
  await user.click(await screen.findByRole("menuitem", { name: "Responders" }));
  return screen.findByRole("dialog", { name: "Responders" });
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
      if (path.endsWith("/commands/invocations"))
        return { data: { items: [], next_cursor: null } };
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
  mocks.sessionStream.mockResolvedValue(undefined);
  mocks.patch.mockResolvedValue({ data: undefined });
});
afterEach(() => {
  cleanup();
  document.body.removeAttribute("tabindex");
  vi.restoreAllMocks();
});

const commandConnection = {
  ...connection,
  capabilities: ["sessions", "session-commands"],
};
const systemHelp = {
  name: "help",
  kind: "system",
  source: "system",
  description: "List commands",
  argument_hint: null,
};
const templateReview = {
  name: "team/Review",
  kind: "template",
  source: "project",
  description: "Review a file",
  argument_hint: "[file]",
};

it("loads every backend error page only for capable, scoped sessions", async () => {
  const capableConnection = {
    ...connection,
    capabilities: ["sessions", "session-backend-errors"],
  };
  const calls: { session: string; cursor?: string }[] = [];
  mocks.get.mockImplementation(
    async (path: string, options: BackendErrorQueryOptions) => {
      if (path.endsWith("/backend-errors")) {
        const session = options.params?.path.session_id;
        const cursor = options.params?.query?.cursor;
        if (!session)
          throw new Error("Missing session ID for backend error history");
        calls.push({ session, cursor });
        return {
          data: {
            items: [],
            next_cursor: !cursor && session === "s1" ? "page-2" : null,
          },
        };
      }
      return { data: { items: [example], next_cursor: null } };
    },
  );
  const { rerenderChat } = renderChat(capableConnection);
  await waitFor(() =>
    expect(calls).toEqual([
      { session: "s1", cursor: undefined },
      { session: "s1", cursor: "page-2" },
    ]),
  );
  rerenderChat("s2");
  await waitFor(() =>
    expect(calls.at(-1)).toEqual({ session: "s2", cursor: undefined }),
  );

  cleanup();
  vi.clearAllMocks();
  mocks.get.mockImplementation(async (path: string) =>
    path.endsWith("/messages")
      ? { data: { items: [example], next_cursor: null } }
      : { data: { id: "s1", title: "", active_turn_id: null } },
  );
  renderChat(connection);
  await screen.findByText("Hello, how are you?");
  expect(mocks.get).not.toHaveBeenCalledWith(
    "/sessions/{session_id}/backend-errors",
    expect.anything(),
  );
});

it("recovers pending tool approvals, answers them, and lists revocation controls", async () => {
  const capable = {
    ...connection,
    capabilities: ["sessions", "tool-approvals", "multi-agent-chats"],
  };
  const request = {
    id: "approval-request-1",
    turn_id: "turn-1",
    participant_id: "participant-1",
    tool_call_id: "call-1",
    tool_id: "tool-1",
    tool_name: "read_file",
    eligible_for_reuse: true,
    status: "pending",
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: [request] } };
    if (path.endsWith("/tool-approvals"))
      return {
        data: {
          items: [
            {
              id: "approval-1",
              participant_id: "participant-1",
              tool_id: "tool-1",
              tool_name: "read_file",
              created_at: "2026-01-01T00:00:00Z",
            },
          ],
        },
      };
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: "turn-1",
          session_participants: [
            { id: "user", kind: "user" },
            { id: "participant-1", kind: "agent", display_name: "First" },
            { id: "participant-2", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "", active_turn_id: null } };
    if (path.endsWith("/messages"))
      return { data: { items: [example], next_cursor: null } };
    if (path.endsWith("/commands/invocations"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  mocks.post.mockResolvedValue({
    data: {
      request_id: request.id,
      turn_id: request.turn_id,
      outcome: "allow_in_session",
      approval_id: "approval-1",
    },
  });
  renderChat(capable);
  expect(await screen.findByText("Allow read_file?")).toBeInTheDocument();
  expect(screen.getByText(/Requested by First/)).toBeInTheDocument();
  expect(screen.getByText("Active approvals")).toBeInTheDocument();
  await userEvent.click(
    screen.getByRole("button", { name: "Allow in this chat" }),
  );
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      "/sessions/{session_id}/tool-approvals/{request_id}/answer",
      expect.objectContaining({ body: { decision: "allow_in_session" } }),
    ),
  );
  await userEvent.click(screen.getByRole("button", { name: "Revoke" }));
  expect(mocks.del).toHaveBeenCalledWith(
    "/sessions/{session_id}/tool-approvals/{approval_id}",
    expect.objectContaining({
      params: { path: { session_id: "s1", approval_id: "approval-1" } },
    }),
  );
});

it("keeps histories scoped during session changes and retries a failed read", async () => {
  const capableConnection = {
    ...connection,
    capabilities: ["sessions", "session-backend-errors"],
  };
  let releaseFirst!: (result: unknown) => void;
  const firstPage = new Promise((resolve) => {
    releaseFirst = resolve;
  });
  let secondSessionReads = 0;
  const failure = (turn_id: string, detail: string) => ({
    turn_id,
    reason: "backend_error",
    detail,
    finished_at: "2026-12-13T10:00:00Z",
    after_message_id: example.id,
  });
  mocks.get.mockImplementation(
    async (path: string, options: BackendErrorQueryOptions) => {
      if (path.endsWith("/backend-errors")) {
        const session = options.params?.path.session_id;
        if (session === "s1") return firstPage;
        secondSessionReads += 1;
        if (secondSessionReads === 1)
          return { data: undefined, response: { ok: false, status: 503 } };
        return {
          data: {
            items: [failure("turn-s2", "Session two failure")],
            next_cursor: null,
          },
        };
      }
      if (path.endsWith("/messages"))
        return { data: { items: [example], next_cursor: null } };
      if (path === "/sessions/{session_id}")
        return {
          data: {
            id: options.params?.path.session_id ?? "s2",
            title: "",
            active_turn_id: null,
          },
        };
      return { data: { backends: [{ id: "stub" }] } };
    },
  );

  const { rerenderChat } = renderChat(capableConnection);
  rerenderChat("s2");
  const historyAlert = await screen.findByText(
    "Could not load backend errors.",
  );
  fireEvent.click(
    within(historyAlert.parentElement as HTMLElement).getByRole("button"),
  );
  expect(await screen.findByText("Session two failure")).toBeInTheDocument();

  await act(async () => {
    releaseFirst({
      data: {
        items: [failure("turn-s1", "Stale session one failure")],
        next_cursor: null,
      },
    });
  });
  expect(
    screen.queryByText("Stale session one failure"),
  ).not.toBeInTheDocument();
  expect(screen.getByText("Session two failure")).toBeInTheDocument();
});

it("renders repeated historical failures at their message boundary and labels unknown positions", async () => {
  const capableConnection = {
    ...connection,
    capabilities: ["sessions", "session-backend-errors"],
  };
  const nextMessage = {
    ...example,
    id: "answer",
    role: "assistant",
    content: [{ type: "text", text: "Later successful reply" }],
  };
  const history = [
    {
      turn_id: "failed-one",
      reason: "backend_error",
      detail: "Same safe detail",
      finished_at: "2026-12-13T10:00:00Z",
      after_message_id: example.id,
    },
    {
      turn_id: "failed-two",
      reason: "backend_error",
      detail: "Same safe detail",
      finished_at: "2026-12-13T10:01:00Z",
      after_message_id: example.id,
    },
    {
      turn_id: "legacy-unplaced",
      reason: "backend_error",
      detail: "Legacy safe detail",
      finished_at: "2026-12-13T10:02:00Z",
      after_message_id: null,
    },
  ];
  mocks.get.mockImplementation(async (path: string) => {
    if (path.endsWith("/backend-errors"))
      return { data: { items: history, next_cursor: null } };
    if (path.endsWith("/messages"))
      return { data: { items: [example, nextMessage], next_cursor: null } };
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "", active_turn_id: null } };
    return { data: { backends: [] } };
  });

  renderChat(capableConnection);
  await screen.findByText("Later successful reply");
  const errors = await screen.findAllByRole("alert");
  expect(errors).toHaveLength(3);
  expect(screen.getAllByText("Same safe detail")).toHaveLength(2);
  const inputRow = screen.getByText("Hello, how are you?").closest("article");
  const answerRow = screen
    .getByText("Later successful reply")
    .closest("article");
  if (!inputRow) throw new Error("Missing first message row");
  if (!answerRow) throw new Error("Missing later reply row");
  const [firstError, secondError, unplacedError] = errors;
  if (!firstError || !secondError || !unplacedError)
    throw new Error("Missing historical backend error rows");
  expect(
    inputRow.compareDocumentPosition(firstError) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(
    secondError.compareDocumentPosition(answerRow) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(unplacedError.textContent).toContain("Position unknown.");
  expect(unplacedError.querySelector("time")?.dateTime).toBe(
    "2026-12-13T10:02:00Z",
  );
});

it("reconciles a live failure with history once across remount and a later success", async () => {
  const capableConnection = {
    ...connection,
    capabilities: ["sessions", "session-backend-errors"],
  };
  const failure = {
    turn_id: "turn-live",
    reason: "backend_error",
    detail: "The inference backend could not complete the request.",
    finished_at: "2026-12-13T10:00:00Z",
    after_message_id: example.id,
    error_kind: "server_error",
    source: { kind: "agent", id: "agent-1" },
  };
  const reply = {
    ...example,
    id: "later-reply",
    role: "assistant",
    content: [{ type: "text", text: "Recovered after retry" }],
  };
  let finished = false;
  let historyReads = 0;
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.get.mockImplementation(async (path: string) => {
    if (path.endsWith("/backend-errors")) {
      historyReads += 1;
      return {
        data: { items: historyReads === 1 ? [] : [failure], next_cursor: null },
      };
    }
    if (path.endsWith("/messages"))
      return {
        data: {
          items: [example, ...(finished ? [reply] : [])],
          next_cursor: null,
        },
      };
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: finished ? null : "turn-live",
        },
      };
    return { data: { backends: [] } };
  });
  mocks.stream.mockImplementation(
    async (options: { onFrame: NonNullable<typeof onFrame> }) => {
      onFrame = options.onFrame;
    },
  );

  const firstView = renderChat(capableConnection);
  await waitFor(() => expect(onFrame).toBeDefined());
  await act(async () => {
    onFrame?.({
      id: "1",
      data: JSON.stringify({
        type: "turn.failed",
        turn: {
          id: "turn-live",
          session_id: "s1",
          status: "failed",
          reason: "backend_error",
          detail: "Unsafe live provider detail",
          error_kind: "server_error",
          finished_at: failure.finished_at,
          user_message_id: example.id,
          source: failure.source,
          started_at: "2026-12-13T09:59:00Z",
        },
      }),
    });
  });
  expect(await screen.findByText(failure.detail)).toBeInTheDocument();
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(
    screen.queryByText("Unsafe live provider detail"),
  ).not.toBeInTheDocument();
  finished = true;
  await waitFor(() => expect(historyReads).toBeGreaterThan(1));
  expect(screen.getAllByRole("alert")).toHaveLength(1);

  firstView.unmount();
  renderChat(capableConnection);
  expect(await screen.findByText("Recovered after retry")).toBeInTheDocument();
  await screen.findByText(failure.detail);
  expect(screen.getAllByRole("alert")).toHaveLength(1);
});

it("keeps the accessible send icon visible for empty and nonempty drafts", async () => {
  const user = userEvent.setup();
  renderChat();

  const send = screen.getByRole("button", { name: "Send" });
  const composer = screen.getByRole("textbox", { name: "Message" });
  expect(send.querySelector("svg")).not.toBeNull();
  expect(send).toBeDisabled();
  expect(
    screen.queryByRole("button", { name: "Send in new branch" }),
  ).not.toBeInTheDocument();

  await user.type(composer, "hello");
  expect(send.querySelector("svg")).not.toBeNull();
  expect(send).toBeEnabled();
});

const branchingConnection = {
  ...commandConnection,
  capabilities: [...commandConnection.capabilities, "session-branching"],
};

function mockBranchBoundary() {
  const get = mocks.get.getMockImplementation();
  mocks.get.mockImplementation((path, options) =>
    path === "/sessions/{session_id}"
      ? Promise.resolve({
          data: { id: "s1", active_turn_id: null, branch_boundary: "boundary" },
        })
      : path.endsWith("/commands")
        ? Promise.resolve({ data: { items: [], next_cursor: null } })
        : get?.(path, options),
  );
}

it.each([
  "click",
  "Enter",
])("sends ordinary text in the source via %s with branching enabled", async (activation) => {
  mockBranchBoundary();
  let acceptRequest: (value: unknown) => void = () => {};
  mocks.post.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        acceptRequest = resolve;
      }),
  );
  renderChat(branchingConnection);
  await screen.findByText("Second page");
  const composer = screen.getByRole("textbox", { name: "Message" });
  fireEvent.change(composer, { target: { value: "ordinary reply" } });
  if (activation === "click")
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
  else fireEvent.keyDown(composer, { key: "Enter" });
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  expect(mocks.post).toHaveBeenCalledWith("/v2/sessions/{session_id}/turns", {
    params: { path: { session_id: "s1" } },
    body: { text: "ordinary reply" },
  });
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(
    screen.getByRole("button", { name: "Send in new branch" }),
  ).toBeDisabled();
  act(() => acceptRequest({ data: { kind: "turn", turn: { id: "t1" } } }));
  expect(
    await screen.findByRole("button", { name: "Stop" }),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Send" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Send in new branch" }),
  ).not.toBeInTheDocument();
});

it.each([
  "Enter",
  " ",
])("branches literal text with %s and retries the same operation after failure", async (key) => {
  mockBranchBoundary();
  let rejectRequest: (error: Error) => void = () => {};
  mocks.post
    .mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          rejectRequest = reject;
        }),
    )
    .mockResolvedValueOnce({ data: { session: { id: "child" } } });
  const user = userEvent.setup();
  renderChat(branchingConnection);
  await screen.findByText("Second page");
  const composer = screen.getByRole("textbox", { name: "Message" });
  const send = screen.getByRole("button", { name: "Send" });
  const branch = screen.getByRole("button", { name: "Send in new branch" });
  expect(send).toHaveClass("btn-primary");
  expect(branch).toHaveClass("btn-secondary");
  expect(
    screen.queryByRole("switch", { name: "New session" }),
  ).not.toBeInTheDocument();
  fireEvent.change(composer, { target: { value: "   " } });
  expect(send).toBeDisabled();
  expect(branch).toBeDisabled();
  fireEvent.change(composer, { target: { value: "/help  " } });
  await user.hover(send);
  expect(await screen.findByRole("tooltip")).toHaveTextContent("Send");
  await user.unhover(send);
  act(() => branch.focus());
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "Send in new branch",
  );
  await user.keyboard(key === "Enter" ? "{Enter}" : " ");
  expect(mocks.post).toHaveBeenCalledTimes(1);
  expect(mocks.post).toHaveBeenCalledWith("/sessions/{session_id}/branches", {
    params: { path: { session_id: "s1" } },
    body: {
      kind: "text",
      text: "/help  ",
      operation_id: expect.any(String),
      expected_boundary: "boundary",
    },
  });
  expect(send).toBeDisabled();
  expect(branch).toBeDisabled();
  fireEvent.click(send);
  fireEvent.click(branch);
  fireEvent.keyDown(composer, { key: "Enter" });
  expect(mocks.post).toHaveBeenCalledTimes(1);
  act(() => rejectRequest(new TypeError("offline")));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "avoid sending twice",
  );
  expect(composer).toHaveValue("/help  ");
  expect(send).toBeEnabled();
  expect(branch).toBeEnabled();
  await user.click(branch);
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(2));
  expect(mocks.post.mock.calls[1]).toEqual(mocks.post.mock.calls[0]);
  expect(window.location.hash).toBe("#/sessions/child");
  window.history.replaceState(null, "", "/");
});

it("loads and filters paginated session commands with keyboard completion", async () => {
  const get = mocks.get.getMockImplementation();
  mocks.get.mockImplementation((path, options) => {
    if (path !== "/sessions/{session_id}/commands") return get?.(path, options);
    return options.params.query.cursor
      ? { data: { items: [templateReview], next_cursor: null } }
      : { data: { items: [systemHelp], next_cursor: "commands-next" } };
  });
  const user = userEvent.setup();
  renderChat(commandConnection);
  const composer = screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Message",
  });
  await user.type(composer, "/");
  const help = await screen.findByRole("option", { name: /\/help/ });
  const review = await screen.findByRole("option", { name: /\/team\/Review/ });
  expect(help.getAttribute("aria-selected")).toBe("true");
  expect(review.textContent).toContain("[file]");
  expect(review.textContent).toContain("Project");
  expect(review.textContent).toContain("Review a file");
  expect(screen.getByRole("img", { name: "System command" })).toBeTruthy();
  expect(screen.getByRole("img", { name: "Template command" })).toBeTruthy();
  await user.keyboard("{ArrowDown}");
  expect(composer.getAttribute("aria-activedescendant")).toBe(review.id);
  await user.keyboard("{ArrowUp}");
  expect(composer.getAttribute("aria-activedescendant")).toBe(help.id);
  await user.keyboard("TEAM/r");
  expect(screen.queryByRole("option", { name: /\/help/ })).toBeNull();
  await user.keyboard("{Tab}");
  expect(composer.value).toBe("/team/Review ");
  expect(document.activeElement).toBe(composer);
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(mocks.post).not.toHaveBeenCalled();
});

it("dismisses command completion on Escape, literal slashes, and multiline input", async () => {
  const get = mocks.get.getMockImplementation();
  mocks.get.mockImplementation((path, options) =>
    path === "/sessions/{session_id}/commands"
      ? { data: { items: [systemHelp], next_cursor: null } }
      : get?.(path, options),
  );
  const user = userEvent.setup();
  renderChat(commandConnection);
  const composer = screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Message",
  });
  await user.type(composer, "/");
  await screen.findByRole("listbox");
  fireEvent.keyDown(composer, { key: "Enter", isComposing: true });
  expect(composer.value).toBe("/");
  expect(mocks.post).not.toHaveBeenCalled();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(composer.value).toBe("/");
  await user.keyboard("/");
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(composer.value).toBe("//");
  await user.clear(composer);
  await user.type(composer, "/");
  await screen.findByRole("listbox");
  await user.keyboard("{Shift>}{Enter}{/Shift}");
  expect(composer.value).toBe("/\n");
  expect(screen.queryByRole("listbox")).toBeNull();
  await user.clear(composer);
  await user.type(composer, "/");
  await user.click(await screen.findByRole("option", { name: /\/help/ }));
  expect(composer.value).toBe("/help ");
  expect(document.activeElement).toBe(composer);
});

it("uses the new session's command catalog and reports empty and failed results", async () => {
  const get = mocks.get.getMockImplementation();
  mocks.get.mockImplementation((path, options) => {
    if (path !== "/sessions/{session_id}/commands") return get?.(path, options);
    if (options.params.path.session_id === "s2")
      return { response: { status: 503 } };
    return { data: { items: [systemHelp], next_cursor: null } };
  });
  const user = userEvent.setup();
  const view = renderChat(commandConnection);
  await user.type(screen.getByRole("textbox", { name: "Message" }), "/other");
  expect(await screen.findByText("No matching commands.")).toBeTruthy();
  view.rerenderChat("s2");
  await user.type(screen.getByRole("textbox", { name: "Message" }), "/");
  expect(await screen.findByText("Could not load commands.")).toBeTruthy();
  expect(screen.queryByRole("option", { name: /\/help/ })).toBeNull();
});

it("accepts a system command independently and preserves the selected turn backend", async () => {
  mocks.post.mockResolvedValueOnce({
    data: {
      kind: "system",
      invocation_id: "action",
      name: "help",
      source: "system",
    },
  });
  const user = userEvent.setup();
  renderChat(commandConnection);
  await user.click(
    screen.getByRole("button", {
      name: "Backend for this turn: Session default",
    }),
  );
  await user.click(await screen.findByRole("menuitem", { name: "stub" }));
  const composer = screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Message",
  });
  fireEvent.change(composer, { target: { value: "/help  " } });
  await user.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Command /help accepted.")).toBeTruthy();
  expect(mocks.createApi).toHaveBeenCalledWith("http://localhost");
  expect(mocks.post).toHaveBeenCalledWith("/v2/sessions/{session_id}/turns", {
    params: { path: { session_id: "s1" } },
    body: { text: "/help  " },
  });
  expect(composer.value).toBe("");
  expect(mocks.stream).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  expect(
    screen.getByRole("button", { name: "Backend for this turn: stub" }),
  ).toBeTruthy();

  mocks.post.mockResolvedValueOnce({
    data: { id: "ordinary", user_message_id: "ordinary-input" },
  });
  await user.type(composer, "//help{Enter}");
  expect(mocks.post).toHaveBeenLastCalledWith(
    "/v2/sessions/{session_id}/turns",
    {
      params: { path: { session_id: "s1" } },
      body: { text: "//help", overrides: { backend_id: "stub" } },
    },
  );
  expect(
    await screen.findByText("/help", {
      selector: "[data-message-role='user'] p",
    }),
  ).toBeTruthy();
  expect(screen.queryByText("//help")).toBeNull();
  await waitFor(() => expect(mocks.stream).toHaveBeenCalled());
});

it("streams the turn linked to a template receipt and immediately reads its expanded message", async () => {
  const get = mocks.get.getMockImplementation();
  const line = '/team/Review  "file with spaces"';
  const expanded = "Review file with spaces";
  let accepted = false;
  mocks.get.mockImplementation((path, options) =>
    accepted && path.endsWith("/messages")
      ? {
          data: {
            items: [
              {
                ...example,
                id: "template-input",
                role: "user",
                content: [{ type: "text", text: expanded }],
              },
            ],
            next_cursor: null,
          },
        }
      : get?.(path, options),
  );
  mocks.post.mockImplementationOnce(async () => {
    accepted = true;
    return {
      data: {
        kind: "template",
        invocation_id: "invocation",
        source: "project",
        name: "team/Review",
        turn: { id: "template-turn", user_message_id: "template-input" },
      },
    };
  });
  const user = userEvent.setup();
  renderChat(commandConnection);
  const composer = screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Message",
  });
  await user.type(composer, line);
  await user.keyboard("{Enter}");
  expect(await screen.findByText(expanded)).toBeTruthy();
  expect(mocks.post).toHaveBeenCalledWith("/v2/sessions/{session_id}/turns", {
    params: { path: { session_id: "s1" } },
    body: { text: line },
  });
  expect(mocks.stream).toHaveBeenCalledWith(
    expect.objectContaining({
      url: "http://localhost/v1/sessions/s1/turns/template-turn/events",
    }),
  );
});

it.each([
  [404, "command_not_found", "Unknown command"],
  [400, "validation_error", "Invalid arguments"],
  [409, "session_busy", "Compaction is running"],
])("preserves a draft when command submission returns %s", async (status, code, detail) => {
  mocks.post.mockResolvedValueOnce({
    response: { status },
    error: { status, code, detail, title: "Command rejected" },
  });
  const user = userEvent.setup();
  renderChat(commandConnection);
  const composer = screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Message",
  });
  await user.type(composer, "/example with arguments{Enter}");
  expect(await screen.findByText(detail)).toBeTruthy();
  expect(composer.value).toBe("/example with arguments");
  expect(
    screen.queryByText("/example with arguments", { ignore: "textarea" }),
  ).toBeNull();
  expect(mocks.stream).not.toHaveBeenCalled();
});

it("keeps a rejected multiline command draft at its expanded height", async () => {
  mocks.post.mockResolvedValueOnce({
    response: { status: 404 },
    error: {
      status: 404,
      code: "command_not_found",
      detail: "Unknown command",
      title: "Command rejected",
    },
  });
  renderChat(commandConnection);
  const input = screen.getByLabelText("Message") as HTMLTextAreaElement;
  Object.defineProperty(input, "scrollHeight", {
    configurable: true,
    get: () => (input.value.match(/\n/g)?.length ?? 0) * 24 + 40,
  });
  fireEvent.change(input, {
    target: { value: "/unknown\npasted continuation" },
  });
  fireEvent.keyDown(input, { key: "Enter" });
  await screen.findByText("Unknown command");
  expect(input.value).toBe("/unknown\npasted continuation");
  expect(input.disabled).toBe(false);
  expect(input.style.height).toBe("64px");
});

it("uses literal v1 turn submission on servers without command support", async () => {
  mocks.post.mockResolvedValueOnce({
    data: { id: "legacy", user_message_id: "legacy-input" },
  });
  const user = userEvent.setup();
  renderChat();
  await user.type(
    screen.getByRole("textbox", { name: "Message" }),
    "//help{Enter}",
  );
  expect(await screen.findByText("//help")).toBeTruthy();
  expect(mocks.post).toHaveBeenCalledWith("/sessions/{session_id}/turns", {
    params: { path: { session_id: "s1" } },
    body: { text: "//help" },
  });
  expect(mocks.get.mock.calls.map(([path]) => path)).not.toContain(
    "/sessions/{session_id}/commands",
  );
});

it("sends the selected group recipients in membership order", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          recipient_ids: ["member-a", "member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  mocks.post.mockResolvedValueOnce({
    data: { id: "t1", user_message_id: "question-1" },
    response: { status: 202 },
  });
  renderChat(groupConnection);
  await screen.findByText("First");
  const input = screen.getByRole("textbox", { name: "Message" });
  const dialog = await openResponders();
  fireEvent.click(within(dialog).getByLabelText("First"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  fireEvent.change(input, { target: { value: "compare" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/sessions/{session_id}/turns", {
    params: { path: { session_id: "s1" } },
    body: { text: "compare", recipient_ids: ["member-b"] },
  });
});

it("completes known group mentions and sends with mention parsing enabled", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats", "group-chat-mentions"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          mentions_enabled: true,
          recipient_ids: ["member-a", "member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Rëviewer" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  mocks.post.mockResolvedValueOnce({
    data: { id: "t1", user_message_id: "question-1" },
    response: { status: 202 },
  });
  renderChat(groupConnection);
  await screen.findByText("First");
  const input = screen.getByRole("textbox", { name: "Message" });
  fireEvent.change(input, {
    target: { value: "hello @Rëv", selectionStart: "hello @Rëv".length },
  });
  fireEvent.keyDown(input, { key: "Escape" });
  expect(
    screen.queryByRole("listbox", { name: "Mention participants" }),
  ).toBeNull();
  fireEvent.change(input, {
    target: { value: "hello @Rëvx", selectionStart: "hello @Rëvx".length },
  });
  fireEvent.change(input, {
    target: { value: "hello @Rëv", selectionStart: "hello @Rëv".length },
  });
  expect(
    screen.getByRole("listbox", { name: "Mention participants" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("option", { name: "@Rëviewer" }));
  expect((input as HTMLTextAreaElement).value).toBe("hello @Rëviewer ");
  fireEvent.change(input, {
    target: { value: "hello @Rëv", selectionStart: "hello @Rëv".length },
  });
  fireEvent.keyDown(input, { key: "Tab" });
  expect((input as HTMLTextAreaElement).value).toBe("hello @Rëviewer ");
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/sessions/{session_id}/turns", {
    params: { path: { session_id: "s1" } },
    body: {
      text: "hello @Rëviewer ",
      group_mentions: true,
      recipient_ids: ["member-a", "member-b"],
    },
  });
});

it("shows system agent names in the header and manages responders from the first menu item", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          recipient_ids: ["member-a"],
          participants: [
            { kind: "agent", id: "a1", label: "Nemotron3" },
            { kind: "agent", id: "a2", label: "Nemotron35" },
          ],
          session_participants: [
            { id: "user", kind: "user" },
            {
              id: "member-a",
              kind: "agent",
              agent_id: "a1",
              display_name: "Nm3",
            },
            {
              id: "member-b",
              kind: "agent",
              agent_id: "a2",
              display_name: "Nm35",
            },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  renderChat(groupConnection);

  const disabledAgent = await screen.findByTitle("Agent: Nm35 (off)");
  expect(screen.getByTitle("Agent: Nm3")).toBeTruthy();
  expect(disabledAgent).toHaveClass("agent-chip-disabled");
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "More actions" }));
  expect(screen.getAllByRole("menuitem")[0]).toHaveTextContent("Responders");
  await user.click(screen.getByRole("menuitem", { name: "Responders" }));
  const dialog = await screen.findByRole("dialog", { name: "Responders" });
  fireEvent.click(within(dialog).getByLabelText("Nm35"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  await waitFor(() =>
    expect(screen.getByTitle("Agent: Nm35")).not.toHaveClass(
      "agent-chip-disabled",
    ),
  );
});

it("prevents a group send with an empty recipient selection", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          recipient_ids: ["member-a", "member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  renderChat(groupConnection);
  const dialog = await openResponders();
  fireEvent.click(within(dialog).getByLabelText("First"));
  fireEvent.click(within(dialog).getByLabelText("Second"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
});

it("restores the last accepted group recipient subset from session state", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          recipient_ids: ["member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  renderChat(groupConnection);
  const dialog = await openResponders();
  const first = within(dialog).getByLabelText("First") as HTMLInputElement;
  const second = within(dialog).getByLabelText("Second") as HTMLInputElement;
  await waitFor(() => {
    expect(first).not.toBeChecked();
    expect(second).toBeChecked();
  });
});

it("keeps a group draft editable and exposes both stop controls while busy", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: "turn-a",
          recipient_ids: ["member-a", "member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return {
      data: {
        id: "turn-a",
        status: "running",
        user_message_id: "question-1",
        participant_id: "member-a",
      },
    };
  });
  renderChat(groupConnection);
  const input = screen.getByRole("textbox", { name: "Message" });
  await waitFor(() => expect(input).toBeEnabled());
  fireEvent.change(input, { target: { value: "follow up draft" } });
  expect(input).toHaveValue("follow up draft");
  expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Stop all" })).toBeEnabled(),
  );
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(mocks.post).not.toHaveBeenCalled();
  expect(input).toHaveValue("follow up draft");
});

it("preserves edits made while a group submission is in flight", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          recipient_ids: ["member-a", "member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  let resolvePost: ((value: unknown) => void) | undefined;
  mocks.post.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        resolvePost = resolve;
      }),
  );
  renderChat(groupConnection);
  const input = screen.getByRole("textbox", { name: "Message" });
  await screen.findByTitle("Agent: First");
  fireEvent.change(input, { target: { value: "submitted draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.change(input, { target: { value: "later edit" } });
  resolvePost?.({
    data: { id: "t1", user_message_id: "question-1" },
    response: { status: 202 },
  });
  await waitFor(() => expect(input).toHaveValue("later edit"));
});

it("retains a group draft when the server reports answers pending", async () => {
  const groupConnection = {
    ...connection,
    capabilities: ["sessions", "multi-agent-chats"],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Group chat",
          active_turn_id: null,
          recipient_ids: ["member-a", "member-b"],
          session_participants: [
            { id: "user", kind: "user" },
            { id: "member-a", kind: "agent", display_name: "First" },
            { id: "member-b", kind: "agent", display_name: "Second" },
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
  mocks.post.mockResolvedValueOnce({
    response: { status: 409 },
    error: {
      status: 409,
      code: "answers_pending",
      detail: "Group answers are still running.",
      title: "Answers pending",
    },
  });
  renderChat(groupConnection);
  const input = screen.getByRole("textbox", { name: "Message" });
  await screen.findByTitle("Agent: First");
  fireEvent.change(input, { target: { value: "keep this draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Answers pending");
  expect(input).toHaveValue("keep this draft");
});

it("places a system action at admission and updates the same row in place", async () => {
  const get = mocks.get.getMockImplementation();
  const at = (time: string) => `2026-12-05T12:00:00.${time}Z`;
  const entry = {
    invocation_id: "compact-1",
    kind: "system",
    source: "system",
    name: "compact",
    session_id: "s1",
    created_at: at("000002"),
    status: "running",
  };
  mocks.get.mockImplementation((path, options) => {
    if (path.endsWith("/commands/invocations"))
      return { data: { items: [entry], next_cursor: null } };
    if (path.endsWith("/messages"))
      return {
        data: {
          items: [
            {
              ...example,
              id: "before",
              created_at: at("000001"),
              content: [{ type: "text", text: "Before compact" }],
            },
            {
              ...example,
              id: "after",
              created_at: at("000003"),
              content: [{ type: "text", text: "After compact" }],
            },
          ],
          next_cursor: null,
        },
      };
    return get?.(path, options);
  });
  renderChat(commandConnection);
  const name = await screen.findByText("/compact", { exact: true });
  const row = name.closest("article");
  expect(row?.textContent).toContain("System");
  expect(row?.textContent).toContain("Running");
  expect(screen.getByRole("img", { name: "System command" })).toBeTruthy();
  const timeline = Array.from(
    document.querySelectorAll(".transcript article"),
    (node) => node.textContent,
  );
  expect(timeline).toEqual([
    "Before compact",
    expect.stringContaining("/compact"),
    "After compact",
  ]);
  act(() => {
    const frame = mocks.sessionStream.mock.calls[0][0].onFrame;
    const event = {
      ...entry,
      type: "command.completed",
      status: "done",
      result: {
        code: "ok",
        detail: "Context compacted.",
        data: {
          compaction: {
            removed_messages: 4,
            retained_messages: 2,
            boundary_message_id: "before",
            summary_bytes: 120,
            redacted: false,
          },
          memory: { write: "created" },
        },
      },
    };
    frame({ id: "1", event: event.type, data: JSON.stringify(event) });
  });
  expect(await screen.findByText("Context compacted.")).toBeTruthy();
  expect(
    screen.getByText(/4 messages summarized.*Saved to memory/),
  ).toBeTruthy();
  expect(screen.getByText("/compact", { exact: true }).closest("article")).toBe(
    row,
  );
  expect(row?.textContent).toContain("Done");
});

it("renders help, search excerpts, and distinct command outcomes as literal text", async () => {
  const get = mocks.get.getMockImplementation();
  const outcome = (
    invocation_id: string,
    name: string,
    status: string,
    result: object,
  ) => ({
    invocation_id,
    name,
    status,
    result,
    session_id: "s1",
    source: "system",
    kind: "system",
    created_at: "2026-12-05T12:00:00Z",
  });
  const history = [
    outcome("hit", "search", "done", {
      code: "ok",
      detail: "Search results.",
      data: {
        hits: [
          {
            source: "memory",
            id: "record",
            scope: { kind: "project", binding_id: "p" },
            text: "<b>literal excerpt</b>",
            truncated: true,
          },
        ],
      },
    }),
    outcome("empty", "search", "done", {
      code: "empty",
      detail: "No matches found.",
      data: { hits: [] },
    }),
    outcome("unavailable", "search", "failed", {
      code: "unavailable",
      detail: "Memory search is unavailable.",
    }),
    outcome("failure", "search", "failed", {
      code: "failed",
      detail: "Memory search failed.",
    }),
    outcome("noop", "compact", "done", {
      code: "noop",
      detail: "No older context to summarize.",
      data: {
        compaction: null,
        memory: { write: "skipped" },
      },
    }),
    outcome("help", "help", "done", {
      code: "ok",
      detail: "Commands available.",
      data: { commands: [templateReview] },
    }),
  ];
  mocks.get.mockImplementation((path, options) =>
    path.endsWith("/commands/invocations")
      ? { data: { items: history, next_cursor: null } }
      : get?.(path, options),
  );
  renderChat(commandConnection);
  expect(await screen.findByText("<b>literal excerpt</b>")).toBeTruthy();
  expect(screen.getByText("Memory · Project · Excerpt shortened")).toBeTruthy();
  expect(screen.getByText("No matches found.")).toBeTruthy();
  expect(
    screen.getByText("Memory search is unavailable.").closest("article")
      ?.textContent,
  ).toContain("Failed");
  expect(screen.getByText("Memory search failed.")).toBeTruthy();
  expect(
    screen.getByText("No older context to summarize.").closest("article")
      ?.textContent,
  ).toContain("Done");
  expect(screen.getByText("/team/Review")).toBeTruthy();
});

it("renders template commands in place and discloses Unicode spans, defaults, and legacy prompts", async () => {
  const get = mocks.get.getMockImplementation();
  const command = {
    invocation_id: "invocation",
    name: "review",
    source: "project",
  };
  const line = '/review  "café 😀"\nnext';
  const seed = (id: string, text: string) => ({
    ...example,
    id,
    role: "user",
    content: [{ type: "text", text }],
  });
  mocks.get.mockImplementation((path, options) => {
    if (path.endsWith("/messages"))
      return {
        data: {
          items: [
            {
              ...seed("annotated", "🔎 café 😀\nnext <i>"),
              command: {
                ...command,
                display: {
                  command_line: line,
                  argument_ranges: [{ start: 2, end: 8 }],
                  default_positions: [],
                },
              },
            },
            {
              ...seed("defaults", "Review from ."),
              command: {
                ...command,
                name: "defaulted",
                invocation_id: "defaulted",
                display: {
                  command_line: "/defaulted",
                  argument_ranges: [],
                  default_positions: [12, 12],
                },
              },
            },
            seed("legacy", "Legacy expansion"),
            { ...seed("ordinary", "/literal") },
          ],
          next_cursor: null,
        },
      };
    if (path.endsWith("/commands/invocations"))
      return {
        data: {
          items: [
            {
              invocation_id: "legacy",
              name: "old",
              kind: "template",
              source: "workspace",
              user_message_id: "legacy",
              turn_id: "old-turn",
              session_id: "s1",
              created_at: "2026-12-05T12:00:00Z",
            },
          ],
          next_cursor: null,
        },
      };
    return get?.(path, options);
  });
  renderChat(commandConnection);
  await screen.findByText("/old");
  const [first, second, legacy] = document.querySelectorAll(
    ".transcript-template-command",
  );
  expect(document.querySelectorAll(".transcript article")).toHaveLength(4);
  expect(first.querySelector(".transcript-command-line")?.textContent).toBe(
    line,
  );
  expect(first.querySelector(".transcript-command-source")?.textContent).toBe(
    "Project",
  );
  expect(first.querySelector(".transcript-command-prompt")?.textContent).toBe(
    "🔎 café 😀\nnext <i>",
  );
  expect(first.hasAttribute("open")).toBe(false);
  const user = userEvent.setup();
  const summary = first.querySelector("summary");
  if (!summary) throw new Error("Missing template disclosure");
  await user.click(summary);
  expect(first.hasAttribute("open")).toBe(true);
  expect(
    first.querySelector(".transcript-command-prompt strong")?.textContent,
  ).toBe("café 😀");
  expect(first.querySelector(".transcript-command-prompt i")).toBeNull();
  expect(second.querySelector(".transcript-command-prompt")?.textContent).toBe(
    "Review from <default><default>.",
  );
  expect(legacy.querySelector(".transcript-command-prompt strong")).toBeNull();
  expect(legacy.querySelector(".transcript-command-prompt")?.textContent).toBe(
    "Legacy expansion",
  );
  expect(legacy.querySelector(".transcript-command-source")?.textContent).toBe(
    "Workspace",
  );
  expect(
    screen
      .getByText("/literal")
      .closest("article")
      ?.hasAttribute("data-command-kind"),
  ).toBe(false);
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
  const projectChip = await screen.findByText("Renamed project");
  expect(projectChip.getAttribute("title")).toBe("Project");
  expect(screen.queryByRole("button", { name: "Open panel" })).toBeNull();
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects/{project_id}",
    expect.objectContaining({
      params: { path: { workspace_id: "workspace-a", project_id: "p1" } },
    }),
  );
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
});

function mockPanelProject(
  boardEnabled = true,
  panel: { open: boolean; tab: string | null } = { open: false, tab: null },
) {
  connection.capabilities = [
    "sessions",
    "projects",
    "project-kanban-board",
    "session-panel",
  ];
  connection.active_workspace_id = "workspace-a";
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: { id: "s1", title: "Chat", project_id: "p1", panel },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      return {
        data: {
          id: "p1",
          workspace_id: "workspace-a",
          name: "Alpha",
          directory: null,
          board_enabled: boardEnabled,
        },
      };
    if (path.endsWith("/board"))
      return {
        data: {
          project_id: "p1",
          columns: [],
          cards: [],
          transitions: [],
        },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { items: [], next_cursor: null } };
  });
}

it("opens and closes the session panel from the header", async () => {
  mockPanelProject();
  const view = renderChat();
  const toggle = await screen.findByRole("button", { name: "Open panel" });
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(toggle);
  await waitFor(() =>
    expect(window.location.hash).toBe("#/sessions/s1/panel/board"),
  );
  expect(mocks.patch).toHaveBeenCalledWith(
    "/sessions/{session_id}",
    expect.objectContaining({
      body: { panel: { open: true, tab: "board" } },
    }),
  );
  view.rerenderChat("s1", "board");
  expect(await screen.findByRole("tab", { name: "Board" })).toBeTruthy();
  const push = vi.spyOn(window.history, "pushState");
  fireEvent.click(screen.getAllByRole("button", { name: "Close panel" })[1]);
  expect(push).not.toHaveBeenCalled();
  await waitFor(() => expect(window.location.hash).toBe("#/sessions/s1"));
  expect(mocks.patch).toHaveBeenCalledWith(
    "/sessions/{session_id}",
    expect.objectContaining({
      body: { panel: { open: false, tab: "board" } },
    }),
  );
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
});

it("omits the panel control when the board is disabled", async () => {
  mockPanelProject(false);
  renderChat();
  expect(await screen.findByText("Alpha")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Open panel" })).toBeNull();
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
});

it("restores a stored open panel and treats an unknown stored tab as closed", async () => {
  mockPanelProject(true, { open: true, tab: "board" });
  renderChat();
  expect(await screen.findByRole("tab", { name: "Board" })).toBeTruthy();
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
  cleanup();

  mockPanelProject(true, { open: true, tab: "retired" });
  renderChat();
  expect(
    await screen.findByRole("button", { name: "Open panel" }),
  ).toBeTruthy();
  expect(screen.queryByRole("tab", { name: "Board" })).toBeNull();
  connection.capabilities = ["sessions"];
  connection.active_workspace_id = null;
});

it("keeps a linked panel usable when storing its tab fails", async () => {
  mockPanelProject();
  mocks.patch.mockRejectedValue(new Error("offline"));
  renderChat(connection, "board");
  expect(await screen.findByRole("tab", { name: "Board" })).toBeTruthy();
  await waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch).toHaveBeenCalledWith(
    "/sessions/{session_id}",
    expect.objectContaining({
      body: { panel: { open: true, tab: "board" } },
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
  const agentChip = await screen.findByText("Writer");
  expect(agentChip.getAttribute("title")).toBe("Agent: Writer");
  expect(screen.queryByText("Backend stub")).toBeNull();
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
  await screen.findByText("Writer");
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
  expect(await screen.findByText("agent-fallback")).toBeTruthy();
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

it("shrinks a pasted multiline composer after an accepted turn", async () => {
  mocks.post.mockResolvedValueOnce({
    data: { id: "t1", user_message_id: "new" },
  });
  const { container } = renderChat();
  await screen.findByText("Second page");
  const input = screen.getByLabelText("Message") as HTMLTextAreaElement;
  Object.defineProperty(input, "scrollHeight", {
    configurable: true,
    get: () => (input.value.match(/\n/g)?.length ?? 0) * 24 + 40,
  });
  fireEvent.change(input, { target: { value: "first\nsecond\nthird" } });
  expect(input.style.height).toBe("88px");
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  await waitFor(() => {
    expect(input.value).toBe("");
    expect(input.disabled).toBe(true);
    expect(input.style.height).toBe("var(--composer-line)");
  });
  expect(container.querySelector(".composer textarea")).toBe(input);
});

it("shrinks a pasted multiline composer after an accepted chat command", async () => {
  mocks.post.mockResolvedValueOnce({
    data: {
      kind: "system",
      invocation_id: "action",
      name: "help",
      source: "system",
    },
  });
  const user = userEvent.setup();
  renderChat(commandConnection);
  const input = screen.getByLabelText("Message") as HTMLTextAreaElement;
  Object.defineProperty(input, "scrollHeight", {
    configurable: true,
    get: () => (input.value.match(/\n/g)?.length ?? 0) * 24 + 40,
  });
  fireEvent.change(input, {
    target: { value: "/help\nadditional pasted text" },
  });
  expect(input.style.height).toBe("64px");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => {
    expect(input.value).toBe("");
    expect(input.style.height).toBe("var(--composer-line)");
  });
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

it("follows streaming growth until the reader scrolls away and returns", async () => {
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
  const { container, rerenderChat } = renderChat();
  await waitFor(() => expect(streamOptions).not.toBeNull());
  await screen.findByText("Second page");
  const controls = container.querySelector(".composer-chip") as HTMLElement;
  expect(
    controls.firstElementChild?.classList.contains("chat-follow-status"),
  ).toBe(true);
  expect(screen.getByText("Auto-scroll on")).toBeTruthy();
  expect(
    screen.getByRole("button", {
      name: "Backend for this turn: Session default",
    }),
  ).toBeTruthy();
  const content = container.querySelector(".page-content") as HTMLElement;
  let height = 800;
  Object.defineProperty(content, "scrollHeight", { get: () => height });
  async function delta(id: string, text: string) {
    await act(async () => {
      streamOptions?.onFrame({
        id,
        data: JSON.stringify({
          type: "model.delta",
          step: 1,
          part: "text",
          text,
        }),
      });
    });
  }
  await delta("1", "Hello");
  expect(content.scrollTop).toBe(800);
  height = 900;
  await delta("2", " world");
  expect(content.scrollTop).toBe(900);

  content.scrollTop = 200;
  fireEvent.scroll(content);
  expect(screen.getByText("Auto-scroll paused")).toBeTruthy();
  expect(
    controls.firstElementChild?.classList.contains("chat-follow-status"),
  ).toBe(true);
  height = 1000;
  await delta("3", " from the stream");
  expect(content.scrollTop).toBe(200);
  expect(screen.getByText("Hello world from the stream")).toBeTruthy();
  expect(
    Array.from(
      content.querySelectorAll(".transcript p, .chat-new-messages"),
      (node) => node.textContent,
    ).slice(-3),
  ).toEqual(["Second page", "New messages", "Hello world from the stream"]);

  content.scrollTop = height;
  fireEvent.scroll(content);
  expect(screen.getByText("Auto-scroll on")).toBeTruthy();
  height = 1100;
  await delta("4", " again");
  expect(content.scrollTop).toBe(1100);
  expect(screen.queryByText("New messages")).toBeNull();

  // The scroll event can arrive after a render triggered by the stream.
  content.scrollTop = 150;
  await delta("5", " now");
  expect(content.scrollTop).toBe(150);
  expect(screen.getByText("Auto-scroll paused")).toBeTruthy();
  expect(content.closest(".page")?.classList.contains("chat-following")).toBe(
    false,
  );
  rerenderChat("s2");
  await screen.findByText("Second page");
  expect(
    container.querySelector(".page")?.classList.contains("chat-following"),
  ).toBe(true);
});

it("marks the settled transcript tail before any more messages arrive", async () => {
  const { container } = renderChat();
  const last = await screen.findByText("Second page");
  const content = container.querySelector(".page-content") as HTMLElement;
  Object.defineProperty(content, "scrollHeight", { get: () => 800 });
  fireEvent.change(screen.getByLabelText("Message"), {
    target: { value: "draft" },
  });
  expect(content.scrollTop).toBe(800);
  content.scrollTop = 50;
  fireEvent.scroll(content);
  expect(last.closest("article")?.nextElementSibling?.textContent).toBe(
    "New messages",
  );
});

it("keeps the divider after a tool call as the reasoning draft settles", async () => {
  const get = mocks.get.getMockImplementation();
  const author = { kind: "agent", id: "writer" };
  const user = {
    ...example,
    id: "user-1",
    role: "user",
    content: [{ type: "text", text: "Question" }],
  };
  const toolCall = { id: "call-1", name: "search" };
  const toolMessage = {
    id: "call-message",
    role: "assistant",
    author,
    content: [],
    tool_calls: [toolCall],
  };
  const reply = {
    id: "reply",
    role: "assistant",
    author,
    content: [
      { type: "reasoning", text: "Thinking in progress" },
      { type: "text", text: "**One paragraph**" },
    ],
  };
  let items: (typeof user | typeof toolMessage | typeof reply)[] = [user];
  let finished = false;
  mocks.get.mockImplementation(async (path, options) => {
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", active_turn_id: finished ? null : "active" } };
    if (path.endsWith("/messages")) return { data: { items } };
    return get?.(path, options);
  });
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.stream.mockImplementation(
    async (options: { onFrame: NonNullable<typeof onFrame> }) => {
      onFrame = options.onFrame;
    },
  );
  let eventId = 0;
  async function emit(event: object) {
    await act(async () => {
      if (!onFrame) throw new Error("Stream has not attached");
      onFrame({ id: String(++eventId), data: JSON.stringify(event) });
    });
  }
  const { container } = renderChat();
  await screen.findByText("Question");
  const content = container.querySelector(".page-content") as HTMLElement;
  Object.defineProperty(content, "scrollHeight", { get: () => 800 });
  await waitFor(() => expect(onFrame).toBeDefined());
  await emit({ type: "tool.called", author, tool_call: toolCall });
  await emit({
    type: "model.delta",
    step: 2,
    author,
    part: "reasoning",
    text: "Thinking",
  });

  content.scrollTop = 40;
  fireEvent.scroll(content);
  function expectBoundary() {
    expect(
      Array.from(
        container.querySelectorAll(".chat-new-messages, .transcript summary"),
        (node) => node.getAttribute("title") ?? node.textContent,
      ),
    ).toEqual(["Tool", "New messages", "Thinking"]);
    expect(content.scrollTop).toBe(40);
  }
  expectBoundary();
  await emit({
    type: "model.delta",
    step: 2,
    author,
    part: "reasoning",
    text: " in progress",
  });
  await emit({
    type: "model.delta",
    step: 2,
    author,
    part: "text",
    text: "**One",
  });
  await emit({
    type: "model.delta",
    step: 2,
    author,
    part: "text",
    text: " paragraph**",
  });
  expect(screen.getByText("One paragraph").tagName).toBe("STRONG");
  expectBoundary();

  finished = true;
  items = [user, toolMessage, reply];
  await emit({
    type: "turn.finished",
    turn: {
      id: "active",
      session_id: "s1",
      status: "finished",
      started_at: "2026-01-01T00:00:00Z",
    },
  });
  await screen.findByText("Assistant reply completed.");
  expectBoundary();
  expect(screen.getByText("One paragraph").tagName).toBe("STRONG");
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

it("keeps authoritative transcript rows in order across live and stored data", async () => {
  const original = mocks.get.getMockImplementation();
  const author = { kind: "agent", id: "writer" };
  const toolCall = { id: "c1", name: "exec" };
  const assistant = {
    id: "m1",
    role: "assistant" as const,
    author,
    content: [{ type: "text" as const, text: "Authoritative response" }],
    tool_calls: [toolCall],
    generation: { backend_id: "stub" },
  };
  const result = {
    id: "r1",
    role: "tool" as const,
    author: { kind: "tool", id: "tool-registry-id" },
    tool_call_id: toolCall.id,
    content: [{ type: "text" as const, text: "done" }],
  };
  const followup = {
    id: "m2",
    role: "assistant" as const,
    author,
    content: [{ type: "text" as const, text: "Follow-up" }],
  };
  let stored: (typeof assistant | typeof result | typeof followup)[] = [];
  let finished = false;
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: finished ? null : "active",
        },
      };
    if (path.endsWith("/messages")) return { data: { items: stored } };
    return original?.(path, options);
  });
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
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

  const { client, container } = renderChat();
  await waitFor(() => expect(onFrame).toBeDefined());
  await emit(1, {
    type: "model.delta",
    step: 1,
    author,
    part: "text",
    text: "Draft",
  });
  await emit(2, {
    type: "model.responded",
    step: 1,
    author,
    message: assistant,
  });
  expect(screen.queryByText("Draft")).toBeNull();
  const call = screen.getByTitle("Tool", { exact: true });
  await emit(3, { type: "tool.called", author, tool_call: toolCall });
  await emit(4, {
    type: "tool.returned",
    tool_call_id: toolCall.id,
    message: result,
  });
  await emit(5, {
    type: "model.responded",
    step: 2,
    author,
    message: followup,
  });

  const renderedOrder = () =>
    Array.from(
      container.querySelectorAll(
        ".transcript-block-assistant p, .transcript summary",
      ),
      (node) => node.getAttribute("title") ?? node.textContent,
    );
  const expected = [
    "Authoritative response",
    "Tool",
    "Generation details",
    "Tool result",
    "Follow-up",
  ];
  const resultRow = screen.getByTitle("Tool result");
  expect(resultRow.textContent).toContain("exec");
  expect(renderedOrder()).toEqual(expected);

  // A mid-turn fetch sees the first step and result while the last reply is
  // still supplied by the stream.
  stored = [assistant, result];
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["messages", "s1"] });
  });
  expect(renderedOrder()).toEqual(expected);
  expect(container.querySelectorAll(".transcript-author-heading")).toHaveLength(
    1,
  );

  stored = [assistant, result, followup];
  finished = true;
  await emit(6, {
    type: "turn.finished",
    turn: {
      id: "active",
      session_id: "s1",
      status: "finished",
      started_at: "2026-01-01T00:00:00Z",
    },
  });
  await screen.findByText("Assistant reply completed.");
  expect(renderedOrder()).toEqual(expected);
  expect(screen.getByTitle("Tool", { exact: true })).toBe(call);
  expect(screen.getByTitle("Tool result")).toBe(resultRow);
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
  expect(screen.queryByText(/Waiting for response/)).toBeNull();
  await emit(2, {
    type: "model.delta",
    step: 1,
    part: "text",
    author,
    text: "First draft",
  });
  expect(thinking.hasAttribute("data-pulsing")).toBe(false);
  expect(screen.getByText("First draft")).toBeTruthy();
  await emit(3, {
    type: "model.delta",
    step: 1,
    part: "text",
    author,
    text: " paragraph\n\nSecond paragraph",
  });
  await emit(4, {
    type: "model.delta",
    step: 1,
    part: "reasoning",
    author,
    text: "Checking the next point",
  });
  await emit(5, {
    type: "model.delta",
    step: 1,
    part: "text",
    author,
    text: "After thinking",
  });
  const step = screen.getByText("After thinking").closest("article");
  expect(
    Array.from(
      step?.querySelectorAll("p, summary") ?? [],
      (element) => element.getAttribute("title") ?? element.textContent,
    ),
  ).toEqual([
    "Thinking",
    "First draft paragraph",
    "Second paragraph",
    "Thinking",
    "After thinking",
  ]);
  expect(step?.querySelectorAll(".transcript-block-assistant")).toHaveLength(2);
  await emit(6, {
    type: "model.delta",
    step: 2,
    part: "text",
    author,
    text: "Second draft",
  });
  const headings = document.querySelectorAll(".transcript-author-heading");
  expect(headings).toHaveLength(1);
  expect(headings[0].textContent).toContain("Writer");
  expect(screen.getByText("Second draft").closest("article")).not.toBe(step);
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
    "The inference backend could not complete the request.",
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

it("restores composer focus when a turn re-enables it", async () => {
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.post.mockResolvedValue({
    data: { id: "t1", user_message_id: "u1" },
    response: { ok: true },
  });
  mocks.stream.mockImplementation(
    async (options: {
      onFrame: (frame: { id: string; data: string }) => boolean;
    }) => {
      onFrame = options.onFrame;
    },
  );
  renderChat();
  await screen.findByText("Second page");
  const composer = screen.getByLabelText("Message") as HTMLTextAreaElement;
  expect(document.activeElement).toBe(composer);
  fireEvent.change(composer, { target: { value: "hello" } });
  fireEvent.keyDown(composer, { key: "Enter" });
  await waitFor(() => expect(composer).toBeDisabled());
  await waitFor(() => expect(onFrame).toBeDefined());
  // A disabled control drops keyboard focus to the document body in browsers;
  // jsdom keeps it, so move focus there explicitly.
  document.body.tabIndex = -1;
  document.body.focus();
  expect(document.activeElement).toBe(document.body);
  await act(async () => {
    onFrame?.({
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
  });
  await waitFor(() => expect(composer).toBeEnabled());
  expect(document.activeElement).toBe(composer);
});

it("does not steal focus when a turn ends with another control focused", async () => {
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.post.mockResolvedValue({
    data: { id: "t1", user_message_id: "u1" },
    response: { ok: true },
  });
  mocks.stream.mockImplementation(
    async (options: {
      onFrame: (frame: { id: string; data: string }) => boolean;
    }) => {
      onFrame = options.onFrame;
    },
  );
  renderChat();
  await screen.findByText("Second page");
  const composer = screen.getByLabelText("Message") as HTMLTextAreaElement;
  fireEvent.change(composer, { target: { value: "hello" } });
  fireEvent.keyDown(composer, { key: "Enter" });
  await waitFor(() => expect(composer).toBeDisabled());
  await waitFor(() => expect(onFrame).toBeDefined());
  document.body.tabIndex = -1;
  document.body.focus();
  const other = screen.getByRole("button", { name: /More actions/ });
  other.focus();
  await act(async () => {
    onFrame?.({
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
  });
  await waitFor(() => expect(composer).toBeEnabled());
  expect(document.activeElement).toBe(other);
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

it("falls back to the raw name for a legacy system tool call and result", async () => {
  const original = mocks.get.getMockImplementation();
  const author = { kind: "agent", id: "agent-1" };
  const call = {
    id: "legacy-call",
    name: "system_list_models",
    arguments: { backend_id: "stub" },
  };
  const callMessage = {
    ...example,
    id: "legacy-call-message",
    role: "assistant",
    author,
    content: [],
    tool_calls: [call],
  };
  const resultMessage = {
    ...example,
    id: "legacy-result",
    role: "tool",
    author: { kind: "tool", id: "system_list_models" },
    content: [{ type: "text", text: "models" }],
    tool_call_id: "legacy-call",
  };
  mocks.get.mockImplementation(async (path, options) => {
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "", active_turn_id: null } };
    if (path.endsWith("/messages"))
      return {
        data: { items: [callMessage, resultMessage], next_cursor: null },
      };
    return original?.(path, options);
  });
  renderChat();
  const toolRow = await screen.findByTitle("Tool", { exact: true });
  expect(toolRow.textContent).toContain("system_list_models");
  const resultRow = await screen.findByTitle("Tool result");
  expect(resultRow.textContent).toContain("system_list_models");
});

const reviewConnection = {
  ...connection,
  capabilities: [
    "sessions",
    "projects",
    "project-kanban-board",
    "session-panel",
    "scenario-runs-review",
  ],
  active_workspace_id: "workspace-a",
  panel: { open: false, tab: "board" },
};
const reviewBoardPath =
  "/workspaces/{workspace_id}/projects/{project_id}/board";
const reviewProjectPath = "/workspaces/{workspace_id}/projects/{project_id}";
const reviewThreads = [
  {
    id: "open-blocker",
    author: {
      membership_id: "reviewer-1",
      agent_id: "helper",
      name: "Reviewer One",
    },
    round: 1,
    classification: "blocking",
    text: "Fix the fallback plan.",
    replies: [{ round: 1, text: "Added fallback steps." }],
  },
  {
    id: "accepted-blocker",
    author: {
      membership_id: "reviewer-2",
      agent_id: "helper",
      name: "Reviewer Two",
    },
    round: 2,
    classification: "blocking",
    text: "Tighten timeouts.",
    replies: [{ round: 2, text: "Kept the current timeout." }],
    decision: {
      outcome: "accepted_risk",
      actor_id: "local-human",
      actor_name: "User",
      round: 2,
    },
  },
  {
    id: "suggestion",
    author: {
      membership_id: "reviewer-2",
      agent_id: "helper",
      name: "Reviewer Two",
    },
    round: 2,
    classification: "suggestion",
    text: "Rename the heading.",
    replies: [{ round: 2, text: "Renamed it." }],
    decision: {
      outcome: "resolved",
      actor_id: "reviewer-2",
      actor_name: "Reviewer Two",
      round: 2,
    },
  },
];

function reviewScenario(
  overrides: Record<string, unknown> = {},
  reviewOverrides: Record<string, unknown> = {},
) {
  return {
    message_id: "message-1",
    phase: "revision",
    completed_steps: 2,
    total_steps: 4,
    failure_count: 1,
    status: "running",
    result_id: null,
    review: {
      holder: {
        membership_id: "holder",
        agent_id: "helper",
        name: "Holder",
      },
      round: 1,
      max_rounds: 3,
      draft: "Current draft text.",
      threads: reviewThreads,
      failures: ["Reviewer One missed a reply."],
      ...reviewOverrides,
    },
    ...overrides,
  };
}

function reviewSession(scenario: Record<string, unknown> = reviewScenario()) {
  return {
    id: "s1",
    title: "Review chat",
    active_turn_id: null,
    project_id: "p1",
    session_participants: [
      { kind: "user", id: "local-human" },
      {
        kind: "agent",
        id: "holder",
        agent_id: "helper",
        display_name: "Holder",
      },
      {
        kind: "agent",
        id: "reviewer-1",
        agent_id: "helper",
        display_name: "Reviewer One",
      },
      {
        kind: "agent",
        id: "reviewer-2",
        agent_id: "helper",
        display_name: "Reviewer Two",
      },
    ],
    scenario,
  };
}

function reviewBoard() {
  return {
    project_id: "p1",
    columns: [],
    cards: [
      {
        id: "card-1",
        column_id: "back",
        title: "Review card",
        description: "Current draft text.",
        taker: null,
        task_type: "review",
      },
    ],
    transitions: [],
  };
}

function mockReviewChat({
  session,
  result,
  onBoardRead,
  onSessionRead,
}: {
  session: () => Record<string, unknown>;
  result?: Record<string, unknown>;
  onBoardRead?: () => void;
  onSessionRead?: () => void;
}) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}") {
      onSessionRead?.();
      return { data: session() };
    }
    if (path === reviewProjectPath) {
      return {
        data: {
          id: "p1",
          workspace_id: "workspace-a",
          name: "Review project",
          directory: null,
          board_enabled: true,
        },
      };
    }
    if (path === reviewBoardPath) {
      onBoardRead?.();
      return { data: reviewBoard() };
    }
    if (path.endsWith("/board/cards/{card_id}/runs")) {
      return {
        data: {
          items: [
            {
              launch_id: "launch-1",
              session_id: "s1",
              task_type: "review",
              created_at: "2026-01-01T00:00:00Z",
              available: true,
              scenario_status: "running",
            },
          ],
        },
      };
    }
    if (path.endsWith("/board/results/{result_id}")) {
      return { data: result };
    }
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (path.endsWith("/commands/invocations"))
      return { data: { items: [], next_cursor: null } };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
}

it("shows Review progress, draft, failures, replies and blocker controls in chat", async () => {
  mockReviewChat({ session: () => reviewSession() });
  renderChat(reviewConnection);

  const region = await screen.findByRole("region", { name: "Review result" });
  expect(
    within(region).getByText(
      "Review · round 1 of 3 · Revision · 2/4 steps · 1 failures",
    ),
  ).toBeVisible();
  expect(within(region).getByText("Current draft text.")).toBeVisible();
  const failures = within(region).getByRole("region", { name: "Failures" });
  expect(
    within(failures).getByText("Reviewer One missed a reply."),
  ).toBeVisible();
  const comments = within(region).getByRole("region", { name: "Comments" });
  expect(
    within(comments).getByText("Reviewer One").closest(".review-thread-meta"),
  ).toHaveTextContent("Reviewer One · Blocking · Round 1");
  expect(within(comments).getByText("Fix the fallback plan.")).toBeVisible();
  expect(within(comments).getByText("Added fallback steps.")).toBeVisible();
  expect(
    within(comments).getByText("Accepted risk by User · round 2"),
  ).toBeVisible();
  expect(
    within(comments).getByText("Resolved by Reviewer Two · round 2"),
  ).toBeVisible();
  expect(
    within(comments).getByText(
      "Closing accepts the risk and records your decision.",
    ),
  ).toBeVisible();
  const closeButtons = within(comments).getAllByRole("button", {
    name: "Close",
  });
  expect(closeButtons).toHaveLength(1);
  await waitFor(() => expect(closeButtons[0]).toBeEnabled());
  expect(within(region).getByRole("button", { name: "Stop" })).toBeEnabled();
  expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();
});

it("closes an open blocker through its card run and refreshes the session", async () => {
  let sessionReads = 0;
  mockReviewChat({
    session: () => {
      sessionReads += 1;
      return reviewSession();
    },
  });
  mocks.post.mockResolvedValue({
    data: reviewSession(
      reviewScenario(
        {},
        {
          threads: reviewThreads.filter(
            (thread) => thread.id !== "open-blocker",
          ),
        },
      ),
    ),
  });
  renderChat(reviewConnection);
  const comments = await screen.findByRole("region", { name: "Comments" });
  const close = within(comments).getByRole("button", { name: "Close" });
  await waitFor(() => expect(close).toBeEnabled());
  const readsBeforeClose = sessionReads;
  fireEvent.click(close);
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      `${reviewBoardPath}/cards/{card_id}/runs/{launch_id}/comments/{comment_id}/close`,
      {
        params: {
          path: {
            workspace_id: "workspace-a",
            project_id: "p1",
            card_id: "card-1",
            launch_id: "launch-1",
            comment_id: "open-blocker",
          },
        },
      },
    ),
  );
  await waitFor(() => expect(sessionReads).toBeGreaterThan(readsBeforeClose));
});

it("explains a closure conflict and refreshes the changed blocker", async () => {
  let conflict = false;
  let sessionReads = 0;
  let boardReads = 0;
  mockReviewChat({
    session: () => {
      sessionReads += 1;
      return reviewSession(
        reviewScenario(
          {},
          conflict
            ? {
                round: 2,
                draft: "Refreshed draft after conflict.",
                threads: reviewThreads.slice(1),
              }
            : {},
        ),
      );
    },
    onBoardRead: () => {
      boardReads += 1;
    },
  });
  mocks.post.mockResolvedValue({
    data: undefined,
    response: { ok: false, status: 409 },
    error: {
      type: "about:blank",
      title: "Conflict",
      status: 409,
      detail: "The blocker changed.",
      code: "project_board_review_comment_conflict",
    },
  });
  renderChat(reviewConnection);
  const comments = await screen.findByRole("region", { name: "Comments" });
  const close = within(comments).getByRole("button", { name: "Close" });
  await waitFor(() => expect(close).toBeEnabled());
  const readsBeforeConflict = sessionReads;
  const boardsBeforeConflict = boardReads;
  conflict = true;
  fireEvent.click(close);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The blocker changed before it could be accepted. The review was refreshed.",
  );
  await waitFor(() =>
    expect(sessionReads).toBeGreaterThan(readsBeforeConflict),
  );
  expect(
    await screen.findByText("Refreshed draft after conflict."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
  expect(boardReads).toBe(boardsBeforeConflict);
});

it.each([
  "Ideas",
  "Review",
  "Debate",
] as const)("stops a %s run from the transcript and releases the composer", async (kind) => {
  let scenario: Record<string, unknown> =
    kind === "Review"
      ? reviewScenario()
      : kind === "Debate"
        ? debateScenario()
        : { ...reviewScenario(), review: undefined, phase: "proposal" };
  scenario.message_id = `message-${kind.toLowerCase()}`;
  mockReviewChat({ session: () => reviewSession(scenario) });
  const cancelled = reviewSession({ ...scenario, status: "cancelled" });
  mocks.post.mockResolvedValue({ data: cancelled });
  renderChat(kind === "Review" ? reviewConnection : debateConnection);
  const region = await screen.findByRole("region", { name: `${kind} result` });
  expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();
  const stop = within(region).getByRole("button", { name: "Stop" });
  expect(stop).toHaveAttribute("title", "Stop");
  expect(stop).toHaveClass("btn-danger", "chat-action-icon");
  expect(stop.querySelector("svg path")).toHaveAttribute(
    "d",
    "M240-240v-480h480v480H240Z",
  );
  expect(screen.queryByRole("button", { name: "Stop all" })).toBeNull();
  scenario = cancelled.scenario;
  fireEvent.click(stop);
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledExactlyOnceWith(
      "/sessions/{session_id}/messages/{message_id}/cancel",
      {
        params: {
          path: {
            session_id: "s1",
            message_id: `message-${kind.toLowerCase()}`,
          },
        },
      },
    ),
  );
  expect(await screen.findByText(`${kind} run stopped.`)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  await waitFor(() =>
    expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled(),
  );
});

it("refreshes Review progress after a session stream reconnect", async () => {
  let current = reviewSession();
  let streamOptions: {
    onOpen?: () => void;
    onFrame?: (frame: unknown) => boolean;
  } = {};
  mocks.sessionStream.mockImplementation(
    async (options: typeof streamOptions) => {
      streamOptions = options;
    },
  );
  mockReviewChat({ session: () => current });
  renderChat(reviewConnection);
  expect(
    await screen.findByText(
      "Review · round 1 of 3 · Revision · 2/4 steps · 1 failures",
    ),
  ).toBeVisible();
  await waitFor(() => expect(streamOptions.onOpen).toBeDefined());
  current = reviewSession(
    reviewScenario(
      {},
      {
        round: 2,
        draft: "Draft after reconnect.",
        threads: reviewThreads.slice(1),
      },
    ),
  );
  act(() => streamOptions.onOpen?.());
  expect(await screen.findByText("Draft after reconnect.")).toBeVisible();
  expect(
    screen.getByText(
      "Review · round 2 of 3 · Revision · 2/4 steps · 1 failures",
    ),
  ).toBeVisible();
});

it("renders a completed Review result in chat without active controls", async () => {
  mockReviewChat({
    session: () =>
      reviewSession(
        reviewScenario({
          status: "completed",
          phase: "publication",
          completed_steps: 4,
          result_id: "review-result",
        }),
      ),
    result: {
      id: "review-result",
      card_id: "card-1",
      launch_id: "launch-1",
      created_at: "2026-01-01T00:00:00Z",
      kind: "review",
      failures: [],
      options: [],
      unscored_option_ids: [],
      review: {
        holder: {
          membership_id: "holder",
          agent_id: "helper",
          name: "Holder",
        },
        rounds: 2,
        draft: "Published review draft.",
        open_disagreement_ids: ["open-blocker"],
        accepted_risk_ids: ["accepted-blocker"],
        threads: reviewThreads,
      },
    },
  });
  renderChat(reviewConnection);
  const region = await screen.findByRole("region", { name: "Review result" });
  expect(
    await within(region).findByText("Published review draft."),
  ).toBeVisible();
  expect(
    within(region).getByRole("region", { name: "Open disagreements" }),
  ).toHaveTextContent("Fix the fallback plan.");
  expect(
    within(region).getByRole("region", { name: "Accepted risks" }),
  ).toHaveTextContent("Tighten timeouts.");
  expect(within(region).queryByRole("button", { name: "Stop" })).toBeNull();
  expect(within(region).queryByRole("button", { name: "Close" })).toBeNull();
});

it("shows a failed Review without a result or active controls", async () => {
  mockReviewChat({
    session: () =>
      reviewSession(
        reviewScenario({
          status: "failed",
          completed_steps: 1,
          result_id: null,
        }),
      ),
  });
  renderChat(reviewConnection);
  expect(
    await screen.findByText("Review failed before publishing a result."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
  expect(
    screen.queryByRole("region", { name: "Open disagreements" }),
  ).toBeNull();
});

it("keeps Ideas results unchanged for Ideas-only servers", async () => {
  const ideasConnection = {
    ...connection,
    capabilities: ["sessions", "projects", "scenario-runs-ideas"],
    active_workspace_id: "workspace-a",
  };
  mockReviewChat({
    session: () =>
      reviewSession({
        message_id: "message-1",
        phase: "publication",
        completed_steps: 3,
        total_steps: 3,
        failure_count: 0,
        status: "completed",
        result_id: "ideas-result",
      }),
    result: {
      id: "ideas-result",
      card_id: "card-1",
      launch_id: "launch-1",
      created_at: "2026-01-01T00:00:00Z",
      failures: [],
      unscored_option_ids: [],
      options: [
        {
          id: "pilot",
          text: "Pilot the rollout",
          rank: 1,
          vote_count: 2,
          mean: 4,
          minimum: 3,
          maximum: 5,
          originals: [],
          authors: [
            { membership_id: "reviewer-1", agent_id: "helper", name: "Morgan" },
          ],
          objections: [],
        },
      ],
    },
  });
  renderChat(ideasConnection);
  expect(
    await screen.findByRole("heading", { name: "#1 · Pilot the rollout" }),
  ).toBeVisible();
  expect(screen.getByText("Morgan")).toBeVisible();
  expect(
    screen.queryByRole("region", { name: "Open disagreements" }),
  ).toBeNull();
  expect(screen.queryByRole("region", { name: "Accepted risks" })).toBeNull();
});

const debateConnection = {
  ...connection,
  capabilities: [
    "sessions",
    "projects",
    "project-kanban-board",
    "session-panel",
    "scenario-runs-ideas",
    "scenario-runs-debate",
  ],
  active_workspace_id: "workspace-a",
  panel: { open: false, tab: "board" },
};

function debateScenario(overrides: Record<string, unknown> = {}) {
  return {
    message_id: "message-1",
    phase: "waiting",
    completed_steps: 2,
    total_steps: 2,
    failure_count: 1,
    status: "running",
    result_id: null,
    debate: {
      round: 1,
      max_rounds: 3,
      ideas: [
        {
          id: "idea-1",
          author: { membership_id: "one", agent_id: "helper", name: "One" },
          original_text: "Pilot",
          text: "Pilot",
          introduced_round: 0,
          unexamined: false,
          status: "open",
          revisions: [],
        },
      ],
      objections: [
        {
          id: "objection-1",
          idea_id: "idea-1",
          critic: { membership_id: "two", agent_id: "helper", name: "Two" },
          round: 1,
          argument: "Cost risk",
          criterion: "Budget",
          status: "outstanding",
          exchanges: [
            {
              round: 1,
              actor: { membership_id: "one", agent_id: "helper", name: "One" },
              kind: "reply",
              reason: "Addressed",
              argument: "Reuse equipment",
            },
          ],
        },
      ],
      user_input: [],
      failures: ["Two seed failed."],
    },
    ...overrides,
  };
}

function debateSession(scenario: Record<string, unknown> = debateScenario()) {
  return {
    id: "s1",
    title: "Debate chat",
    active_turn_id: null,
    project_id: "p1",
    session_participants: [
      { kind: "user", id: "local-human" },
      { kind: "agent", id: "one", agent_id: "helper", display_name: "One" },
      { kind: "agent", id: "two", agent_id: "helper", display_name: "Two" },
    ],
    scenario,
  };
}

function mockDebateChat({
  session,
  result,
}: {
  session: () => Record<string, unknown>;
  result?: Record<string, unknown>;
}) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}") return { data: session() };
    if (path === reviewProjectPath) {
      return {
        data: {
          id: "p1",
          workspace_id: "workspace-a",
          name: "Debate project",
          directory: null,
          board_enabled: true,
        },
      };
    }
    if (path === reviewBoardPath) {
      return {
        data: {
          project_id: "p1",
          columns: [],
          cards: [
            {
              id: "card-1",
              column_id: "back",
              title: "Debate card",
              description: "Debate brief.",
              taker: null,
              task_type: "debate",
            },
          ],
          transitions: [],
        },
      };
    }
    if (path.endsWith("/board/cards/{card_id}/runs")) {
      return {
        data: {
          items: [
            {
              launch_id: "launch-1",
              session_id: "s1",
              task_type: "debate",
              created_at: "2026-01-01T00:00:00Z",
              available: true,
              scenario_status: "running",
            },
          ],
        },
      };
    }
    if (path.endsWith("/board/results/{result_id}")) return { data: result };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (path.endsWith("/commands/invocations"))
      return { data: { items: [], next_cursor: null } };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return { data: { id: "t1", status: "finished" } };
  });
}

it("shows Debate progress, attributed exchanges and waiting controls in chat", async () => {
  mockDebateChat({ session: () => debateSession() });
  renderChat(debateConnection);
  const region = await screen.findByRole("region", { name: "Debate result" });
  expect(
    await within(region).findByText(
      "Debate · round 1 of 3 · Waiting · 2/2 steps · 1 failures",
    ),
  ).toBeVisible();
  expect(within(region).getByText("Pilot")).toBeVisible();
  expect(within(region).getByText("Cost risk")).toBeVisible();
  expect(within(region).getByText(/Addressed — Reuse equipment/)).toBeVisible();
  expect(within(region).getByText("Two seed failed.")).toBeVisible();
  expect(
    within(region).getByText(
      "Edits are staged locally. Only Continue saves them.",
    ),
  ).toBeVisible();
  await waitFor(() =>
    expect(
      within(region).getByRole("button", { name: "Continue" }),
    ).toBeEnabled(),
  );
  expect(within(region).getByRole("button", { name: "Stop" })).toBeEnabled();
  expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();
});

it("renders a published Debate result in chat without active controls", async () => {
  mockDebateChat({
    session: () =>
      debateSession(
        debateScenario({
          status: "completed",
          phase: "publication",
          completed_steps: 2,
          result_id: "debate-result",
        }),
      ),
    result: {
      id: "debate-result",
      card_id: "card-1",
      launch_id: "launch-1",
      created_at: "2026-01-01T00:00:00Z",
      kind: "debate",
      title: "Debate outcome",
      failures: [],
      options: [],
      unscored_option_ids: [],
      debate: {
        rounds: 1,
        stop_reason: "no_new_arguments_or_ideas",
        survivors: [
          {
            id: "idea-1",
            author: { membership_id: "one", agent_id: "helper", name: "One" },
            original_text: "Pilot",
            text: "Pilot",
            introduced_round: 0,
            unexamined: false,
            status: "open",
            revisions: [],
          },
        ],
        withdrawals: [],
        disputes: [],
        objections: [],
        user_input: [],
      },
    },
  });
  renderChat(debateConnection);
  const region = await screen.findByRole("region", { name: "Debate result" });
  expect(await within(region).findByText("Debate outcome")).toBeVisible();
  expect(within(region).getByText("Pilot")).toBeVisible();
  expect(
    within(region).getByText(
      /Stopped because the round added no new arguments or ideas\./,
    ),
  ).toBeVisible();
  expect(within(region).queryByRole("button", { name: "Continue" })).toBeNull();
  expect(within(region).queryByRole("button", { name: "Stop" })).toBeNull();
});

type TaskSummary = components["schemas"]["LinkedTaskSummary"];

function linkedTask(overrides: Partial<TaskSummary> = {}): TaskSummary {
  return {
    card_id: "card-a",
    project_id: "p1",
    available: true,
    latest_at: "2026-12-27T12:00:00Z",
    origins: ["creation"],
    title: "Write notes",
    task_type: "task",
    column_id: "back",
    column_label: "Backlog",
    ...overrides,
  };
}

const linkedPanelConnection = {
  ...connection,
  capabilities: [
    "sessions",
    "projects",
    "project-kanban-board",
    "session-panel",
    "task-session-links",
  ],
  active_workspace_id: "workspace-a",
};

function mockPanelSession({
  projectId,
  owner,
  boardCardId = "card-a",
}: {
  projectId: string | null;
  owner?: { card_id: string; project_id: string } | "error";
  boardCardId?: string;
}) {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  const card = {
    id: boardCardId,
    column_id: "back",
    title: "Write notes",
    description: "Draft",
    taker: null,
    task_type: "task",
  };
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    const params = (
      options as { params?: { path?: { card_id?: string } } } | undefined
    )?.params?.path;
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Chat",
          project_id: projectId,
          active_turn_id: null,
          message_count: 0,
          updated_at: "2026-01-01T00:00:00Z",
        },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      return {
        data: {
          id: projectId,
          workspace_id: "workspace-a",
          name: "Same name",
          directory: null,
          board_enabled: true,
        },
      };
    if (path === "/workspaces/{workspace_id}/board-cards/{card_id}") {
      if (owner === "error")
        return {
          response: { status: 404 },
          error: { code: "project_board_card_not_found" },
        };
      return { data: owner };
    }
    if (path === "/workspaces/{workspace_id}/projects/{project_id}/board")
      return {
        data: {
          project_id: projectId,
          columns: [
            { id: "back", role: "backlog", label: "Backlog" },
            { id: "doing", role: "in_progress", label: "In progress" },
            { id: "done", role: "done", label: "Done" },
          ],
          cards: [card],
          transitions: [],
        },
      };
    if (
      path ===
      "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}"
    )
      return { data: { ...card, id: params?.card_id ?? boardCardId } };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return original(path, options);
  });
}

it("keeps task navigation hidden and makes no task requests without task-session-links", async () => {
  const withoutLinks = {
    ...connection,
    capabilities: ["sessions", "projects"],
    active_workspace_id: "workspace-a",
  };
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Chat",
          project_id: "p1",
          task_link_count: 1,
          linked_tasks: [linkedTask()],
        },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      return { data: { id: "p1", name: "Alpha", directory: null } };
    return original(path, options);
  });
  renderChat(withoutLinks);
  expect(
    await screen.findByRole("link", { name: "Alpha" }),
  ).toBeInTheDocument();
  expect(screen.queryByRole("toolbar", { name: "Tasks" })).toBeNull();
  expect(
    mocks.get.mock.calls.some(
      ([path]) => path === "/sessions/{session_id}/tasks",
    ),
  ).toBe(false);
  expect(
    mocks.get.mock.calls.some(([path]) => path.includes("board-cards")),
  ).toBe(false);
});

it("links the project chip, puts task icons before the panel toggle, and opens same-project tasks in the panel without clearing the draft", async () => {
  window.history.replaceState(null, "", "#/sessions/s1");
  const user = userEvent.setup();
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  const card = {
    id: "card-a",
    column_id: "back",
    title: "Write notes",
    description: "Draft",
    taker: null,
    task_type: "task",
  };
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Chat",
          project_id: "p1",
          active_turn_id: null,
          task_link_count: 1,
          linked_tasks: [linkedTask()],
          message_count: 0,
          updated_at: "2026-01-01T00:00:00Z",
        },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      return {
        data: {
          id: "p1",
          workspace_id: "workspace-a",
          name: "Alpha",
          directory: null,
          board_enabled: true,
        },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}/board")
      return {
        data: {
          project_id: "p1",
          columns: [
            { id: "back", role: "backlog", label: "Backlog" },
            { id: "doing", role: "in_progress", label: "In progress" },
            { id: "done", role: "done", label: "Done" },
          ],
          cards: [card],
          transitions: [],
        },
      };
    if (
      path ===
      "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}"
    )
      return { data: card };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    return original(path, options);
  });
  const view = renderChat(linkedPanelConnection);
  const chip = await screen.findByRole("link", { name: "Alpha" });
  expect(chip).toHaveAttribute("href", "#/projects/p1/workspace");
  expect(chip).toHaveAttribute("title", "Project");
  expect(chip.textContent).toBe("Alpha");
  const toolbar = screen.getByRole("toolbar", { name: "Tasks" });
  const toggle = screen.getByRole("button", { name: "Open panel" });
  expect(
    chip.compareDocumentPosition(toolbar) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(
    toolbar.compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  const link = within(toolbar).getByRole("link", {
    name: "Write notes · Backlog · Created here",
  });
  expect(link).toHaveAttribute(
    "href",
    "#/sessions/s1/panel/board/projects/p1/cards/card-a",
  );
  const composer = screen.getByRole("textbox", { name: "Message" });
  await user.type(composer, "keep this draft");
  view.rerenderChat("s1", "board", "card-a", "p1");
  expect(
    await screen.findByRole("heading", { name: "Write notes" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "Board" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue(
    "keep this draft",
  );
});

it("keeps task navigation for projectless chats and opens the owning full board", async () => {
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Chat",
          project_id: null,
          task_link_count: 1,
          linked_tasks: [
            linkedTask({
              project_id: "p2",
              title: "External task",
              task_type: "bug",
              column_label: "Done",
              origins: ["run"],
            }),
          ],
        },
      };
    if (path.endsWith("/messages"))
      return { data: { items: [], next_cursor: null } };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return original(path, options);
  });
  renderChat({
    ...connection,
    capabilities: ["sessions", "projects", "task-session-links"],
    active_workspace_id: "workspace-a",
  });
  const link = await screen.findByRole("link", {
    name: "External task · Done · Run",
  });
  expect(link).toHaveAttribute("href", "#/projects/p2/board/cards/card-a");
  expect(screen.queryByRole("link", { name: "Same name" })).toBeNull();
});

it("resolves a legacy panel card URL to its owner-qualified panel route without guessing by project name", async () => {
  window.history.replaceState(
    null,
    "",
    "#/sessions/s1/panel/board/cards/card-old",
  );
  mockPanelSession({
    projectId: "p1",
    owner: { card_id: "card-canon", project_id: "p1" },
  });
  renderChat(linkedPanelConnection, "board", "card-old");
  await waitFor(() =>
    expect(window.location.hash).toBe(
      "#/sessions/s1/panel/board/projects/p1/cards/card-canon",
    ),
  );
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/board-cards/{card_id}",
    expect.objectContaining({
      params: { path: { workspace_id: "workspace-a", card_id: "card-old" } },
    }),
  );
  window.history.replaceState(null, "", "#/sessions/s1");
});

it("redirects a moved legacy panel card URL to the original owner full board even for same-named projects", async () => {
  window.history.replaceState(
    null,
    "",
    "#/sessions/s1/panel/board/cards/card-old",
  );
  mockPanelSession({
    projectId: "pB",
    owner: { card_id: "card-canon", project_id: "pA" },
  });
  renderChat(linkedPanelConnection, "board", "card-old");
  await waitFor(() =>
    expect(window.location.hash).toBe("#/projects/pA/board/cards/card-canon"),
  );
  expect(window.location.hash).not.toContain("pB");
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/board-cards/{card_id}",
    expect.objectContaining({
      params: { path: { workspace_id: "workspace-a", card_id: "card-old" } },
    }),
  );
  window.history.replaceState(null, "", "#/sessions/s1");
});

it("redirects a projectless legacy panel card URL to its original owner full board", async () => {
  window.history.replaceState(
    null,
    "",
    "#/sessions/s1/panel/board/cards/card-old",
  );
  mockPanelSession({
    projectId: null,
    owner: { card_id: "card-canon", project_id: "pA" },
  });
  renderChat(linkedPanelConnection, "board", "card-old");
  await waitFor(() =>
    expect(window.location.hash).toBe("#/projects/pA/board/cards/card-canon"),
  );
  window.history.replaceState(null, "", "#/sessions/s1");
});

it("shows a legacy panel card as unavailable instead of guessing when the owner cannot be resolved", async () => {
  const legacyHash = "#/sessions/s1/panel/board/cards/card-old";
  window.history.replaceState(null, "", legacyHash);
  mockPanelSession({ projectId: "p1", owner: "error" });
  renderChat(linkedPanelConnection, "board", "card-old");
  expect(await screen.findByText("Project card unavailable.")).toBeVisible();
  expect(window.location.hash).toBe(legacyHash);
  expect(
    mocks.get.mock.calls.some(
      ([path]) =>
        path === "/workspaces/{workspace_id}/projects/{project_id}/board",
    ),
  ).toBe(false);
  window.history.replaceState(null, "", "#/sessions/s1");
});

it("keeps a same-project owner-qualified panel card URL without calling the legacy resolver", async () => {
  const qualified = "#/sessions/s1/panel/board/projects/p1/cards/card-a";
  window.history.replaceState(null, "", qualified);
  mockPanelSession({ projectId: "p1", boardCardId: "card-a" });
  renderChat(linkedPanelConnection, "board", "card-a", "p1");
  expect(
    await screen.findByRole("heading", { name: "Write notes" }),
  ).toBeInTheDocument();
  expect(window.location.hash).toBe(qualified);
  expect(
    mocks.get.mock.calls.some(
      ([path]) => path === "/workspaces/{workspace_id}/board-cards/{card_id}",
    ),
  ).toBe(false);
  window.history.replaceState(null, "", "#/sessions/s1");
});

it("redirects a cross-project owner-qualified panel card URL to the full board", async () => {
  window.history.replaceState(
    null,
    "",
    "#/sessions/s1/panel/board/projects/pA/cards/card-x",
  );
  mockPanelSession({ projectId: "pB", boardCardId: "card-x" });
  renderChat(linkedPanelConnection, "board", "card-x", "pA");
  await waitFor(() =>
    expect(window.location.hash).toBe("#/projects/pA/board/cards/card-x"),
  );
  expect(
    mocks.get.mock.calls.some(
      ([path]) => path === "/workspaces/{workspace_id}/board-cards/{card_id}",
    ),
  ).toBe(false);
  window.history.replaceState(null, "", "#/sessions/s1");
});

it("takes a card into chat with literal text, preserves the composer draft, retries the same request, and renders the normal turn response", async () => {
  const user = userEvent.setup();
  window.history.replaceState(null, "", "#/sessions/s1");
  const original = mocks.get.getMockImplementation();
  if (!original) throw new Error("Missing mock implementation");
  const literal = "Write notes\n\nFor Friday\nDetails";
  const card = {
    id: "notes",
    column_id: "back",
    title: "Write notes",
    description: "For Friday\nDetails",
    taker: null,
    task_type: "task",
  };
  let accepted = false;
  let finished = false;
  mocks.get.mockImplementation(async (path: string, options: unknown) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "Chat",
          project_id: "p1",
          active_turn_id: accepted && !finished ? "turn-1" : null,
          message_count: finished ? 2 : 0,
          updated_at: "2026-01-01T00:00:00Z",
        },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}")
      return {
        data: {
          id: "p1",
          workspace_id: "workspace-a",
          name: "Alpha",
          directory: null,
          board_enabled: true,
        },
      };
    if (path === "/workspaces/{workspace_id}/projects/{project_id}/board")
      return {
        data: {
          project_id: "p1",
          columns: [
            { id: "back", role: "backlog", label: "Backlog" },
            { id: "doing", role: "in_progress", label: "In progress" },
            { id: "done", role: "done", label: "Done" },
          ],
          cards: [card],
          transitions: [],
        },
      };
    if (
      path ===
      "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}"
    )
      return { data: card };
    if (path === "/sessions/{session_id}/messages")
      return {
        data: {
          items: finished
            ? [
                {
                  id: "stored-user",
                  role: "user",
                  author: { kind: "human", id: "local-human" },
                  content: [{ type: "text", text: literal }],
                },
                {
                  id: "stored-assistant",
                  role: "assistant",
                  author: { kind: "agent", id: "writer" },
                  content: [{ type: "text", text: "Assistant reply" }],
                },
              ]
            : [],
          next_cursor: null,
        },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return original(path, options);
  });
  const requestIds: string[] = [];
  mocks.post
    .mockImplementationOnce(
      async (_path: string, options: { body: { request_id: string } }) => {
        requestIds.push(options.body.request_id);
        throw new TypeError("offline");
      },
    )
    .mockImplementationOnce(
      async (_path: string, options: { body: { request_id: string } }) => {
        requestIds.push(options.body.request_id);
        accepted = true;
        return {
          data: {
            id: "turn-1",
            status: "running",
            user_message_id: "message-1",
          },
          response: { status: 202, ok: true },
        };
      },
    );
  let onFrame: ((frame: { id: string; data: string }) => boolean) | undefined;
  mocks.stream.mockImplementation(
    async (options: { onFrame: NonNullable<typeof onFrame> }) => {
      onFrame = options.onFrame;
    },
  );
  renderChat(linkedPanelConnection, "board");
  const composer = (await screen.findByRole("textbox", {
    name: "Message",
  })) as HTMLTextAreaElement;
  await user.type(composer, "keep my draft");
  composer.setSelectionRange(2, 5);
  expect(screen.getByRole("button", { name: "Take into chat" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Take into chat" }));
  expect(
    await screen.findByText("Could not take this card into chat."),
  ).toBeVisible();
  expect(composer).toHaveValue("keep my draft");
  expect(composer.selectionStart).toBe(2);
  expect(composer.selectionEnd).toBe(5);
  expect(mocks.stream).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Take into chat" }));
  await waitFor(() => expect(accepted).toBe(true));
  expect(requestIds).toHaveLength(2);
  expect(requestIds[1]).toBe(requestIds[0]);
  expect(requestIds[0]).toMatch(/^[0-9a-f]{32}$/);
  expect(mocks.post).toHaveBeenLastCalledWith(
    "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/take-into-chat",
    {
      params: {
        path: {
          workspace_id: "workspace-a",
          project_id: "p1",
          card_id: "notes",
        },
      },
      body: { session_id: "s1", request_id: requestIds[0] },
    },
  );
  await waitFor(() => expect(onFrame).toBeDefined());
  expect(mocks.stream).toHaveBeenCalledWith(
    expect.objectContaining({
      url: "http://localhost/v1/sessions/s1/turns/turn-1/events",
    }),
  );
  expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
  await waitFor(() =>
    expect(
      document.querySelectorAll("[data-message-role='user']"),
    ).toHaveLength(1),
  );
  expect(
    document.querySelector("[data-message-role='user']")?.textContent,
  ).toContain("Write notes");
  expect(
    document.querySelector("[data-message-role='user']")?.textContent,
  ).toContain("For Friday");
  expect(composer).toHaveValue("keep my draft");
  expect(
    screen.getByRole("button", {
      name: "Backend for this turn: Session default",
    }),
  ).toBeVisible();
  expect(
    mocks.post.mock.calls.filter(([path]) => path.endsWith("/turns")),
  ).toHaveLength(0);

  await act(async () => {
    onFrame?.({
      id: "1",
      data: JSON.stringify({
        type: "model.delta",
        step: 1,
        author: { kind: "agent", id: "writer" },
        part: "text",
        text: "Assistant ",
      }),
    });
    onFrame?.({
      id: "2",
      data: JSON.stringify({
        type: "model.delta",
        step: 1,
        author: { kind: "agent", id: "writer" },
        part: "text",
        text: "reply",
      }),
    });
  });
  expect(await screen.findByText("Assistant reply")).toBeVisible();
  finished = true;
  await act(async () => {
    onFrame?.({
      id: "3",
      data: JSON.stringify({
        type: "turn.finished",
        turn: {
          id: "turn-1",
          session_id: "s1",
          status: "finished",
          started_at: "2026-01-01T00:00:00Z",
        },
      }),
    });
  });
  expect(await screen.findByText("Assistant reply completed.")).toBeVisible();
  expect(document.querySelectorAll("[data-message-role='user']")).toHaveLength(
    1,
  );
  expect(
    document.querySelector("[data-message-role='user']")?.textContent,
  ).toContain("Write notes");
  expect(composer).toHaveValue("keep my draft");
});
