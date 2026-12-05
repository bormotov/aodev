// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import { Chat } from "./Chat";
import type { Event } from "./turnReducer";
import { CANCELLED_RESULT_TEXT } from "./userInput";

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
  capabilities: ["sessions", "user-input"] as string[],
  active_workspace_id: null as string | null,
};

type UserInputRequest = components["schemas"]["UserInputRequest"];

const askArgs = {
  questions: [
    {
      text: "Which environment should I deploy to?",
      mode: "single",
      options: [
        { label: "Staging", description: "Pre-production environment" },
        { label: "Production" },
      ],
    },
    {
      text: "Which checks should run before the deploy?",
      mode: "multiple",
      options: [{ label: "Unit tests" }, { label: "Integration tests" }],
    },
  ],
};

const waitRequest: UserInputRequest = {
  id: "uir-1",
  turn_id: "active",
  questions: [
    {
      id: "q-env",
      text: "Which environment should I deploy to?",
      mode: "single",
      options: [
        {
          id: "opt-staging",
          label: "Staging",
          description: "Pre-production environment",
        },
        { id: "opt-prod", label: "Production" },
      ],
    },
    {
      id: "q-checks",
      text: "Which checks should run before the deploy?",
      mode: "multiple",
      options: [
        { id: "opt-unit", label: "Unit tests" },
        { id: "opt-integration", label: "Integration tests" },
      ],
    },
  ],
};

const answeredEntries = JSON.stringify([
  {
    question_id: "q1",
    question: "Which environment should I deploy to?",
    selected: ["Staging"],
  },
  {
    question_id: "q2",
    question: "Which checks should run before the deploy?",
    answer: "Unit tests only",
  },
]);

const storedCall = {
  id: "m-call",
  role: "assistant",
  author: { kind: "agent", id: "agent-1" },
  content: [{ type: "text", text: "Let me ask." }],
  tool_calls: [{ id: "call-1", name: "ask_user", arguments: askArgs as never }],
};

const storedResult = {
  id: "m-result",
  role: "tool",
  author: { kind: "tool", id: "ask_user" },
  tool_call_id: "call-1",
  content: [{ type: "text", text: answeredEntries }],
};

interface ServerShape {
  session?: Record<string, unknown>;
  messages?: unknown[];
  pending?: unknown[] | (() => Promise<unknown[]>);
}

function mockServer(server: ServerShape = {}) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: "active",
          ...server.session,
        },
      };
    if (path.endsWith("/user-input")) {
      const items =
        typeof server.pending === "function"
          ? await server.pending()
          : (server.pending ?? []);
      return { data: { items }, response: { status: 200, ok: true } };
    }
    if (path.endsWith("/messages"))
      return {
        data: { items: server.messages ?? [], next_cursor: null },
        response: { status: 200, ok: true },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    if (path.endsWith("/{turn_id}"))
      return {
        data: {
          id: "active",
          session_id: "s1",
          status: "running",
          started_at: "2026-01-01T00:00:00Z",
        },
      };
    return { data: { id: "t1", status: "finished" } };
  });
}

interface StreamCapture {
  options?: {
    onFrame: (frame: { id: string; data: string }) => boolean;
    onExpired: () => Promise<"reconnect" | "stop" | undefined>;
  };
}

function captureStream(): StreamCapture {
  const capture: StreamCapture = {};
  mocks.stream.mockImplementation(async (options: StreamCapture["options"]) => {
    capture.options = options;
  });
  return capture;
}

async function emit(capture: StreamCapture, id: number, event: Event) {
  // The stream attaches once the session reports its active turn.
  await waitFor(() => expect(capture.options).toBeTruthy());
  await act(async () => {
    capture.options?.onFrame({ id: String(id), data: JSON.stringify(event) });
  });
}

function renderChat() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={client}>
      <Chat connection={connection} sessionId="s1" onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  connection.capabilities = ["sessions", "user-input"];
  connection.active_workspace_id = null;
  mocks.stream.mockResolvedValue(undefined);
  mockServer();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("opens the discovered request and submits one atomic mixed answer payload", async () => {
  const user = userEvent.setup();
  mocks.post.mockResolvedValue({
    data: { request_id: "uir-1", turn_id: "active", outcome: "answered" },
    response: { status: 202, ok: true },
  });
  mockServer({ pending: [waitRequest] });
  renderChat();
  const form = await screen.findByRole("form", {
    name: "Questions from the agent",
  });
  expect(form).toBeTruthy();
  // Inline at the tail when no call position is identifiable yet.
  expect(form.closest(".transcript")).toBeTruthy();

  await user.click(screen.getByRole("radio", { name: /Staging/ }));
  const toggle = screen.getAllByRole("checkbox", {
    name: ui.questionUseFreeText,
  })[1];
  await user.click(toggle);
  await user.type(
    screen.getAllByLabelText(ui.questionYourAnswer)[1],
    "Unit tests only",
  );
  await user.click(screen.getByRole("button", { name: ui.submitAnswers }));

  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  const [path, init] = mocks.post.mock.calls[0];
  expect(path).toBe("/sessions/{session_id}/user-input/{request_id}/answer");
  expect(init.params).toEqual({
    path: { session_id: "s1", request_id: "uir-1" },
  });
  expect(init.body).toEqual({
    answers: [
      { question_id: "q-env", option_ids: ["opt-staging"] },
      { question_id: "q-checks", text: "Unit tests only" },
    ],
  });
  // The accepted receipt closes the card and refreshes the conversation.
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
  expect(
    mocks.get.mock.calls.some(([path]) => path.endsWith("/messages")),
  ).toBe(true);
});

it("dismisses the whole request with a bodyless post", async () => {
  const user = userEvent.setup();
  mocks.post.mockResolvedValue({
    data: { request_id: "uir-1", turn_id: "active", outcome: "dismissed" },
    response: { status: 202, ok: true },
  });
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await user.click(screen.getByRole("button", { name: ui.dismissQuestion }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
  const [path, init] = mocks.post.mock.calls[0];
  expect(path).toBe("/sessions/{session_id}/user-input/{request_id}/dismiss");
  expect(init).toEqual({
    params: { path: { session_id: "s1", request_id: "uir-1" } },
  });
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
});

it("blocks duplicate actions while a submission is in flight", async () => {
  const user = userEvent.setup();
  let resolvePost: (value: unknown) => void = () => {};
  mocks.post.mockImplementation(
    () =>
      new Promise((resolve) => {
        resolvePost = resolve;
      }),
  );
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await user.click(screen.getByRole("radio", { name: /Production/ }));
  const secondToggle = screen.getAllByRole("checkbox", {
    name: ui.questionUseFreeText,
  })[1];
  await user.click(secondToggle);
  await user.type(
    screen.getAllByLabelText(ui.questionYourAnswer)[1],
    "Unit tests",
  );
  await user.click(screen.getByRole("button", { name: ui.submitAnswers }));
  const busyButton = await screen.findByRole("button", {
    name: ui.submittingAnswers,
  });
  expect(busyButton).toBeDisabled();
  await user.click(busyButton);
  expect(mocks.post).toHaveBeenCalledTimes(1);
  await act(async () => {
    resolvePost({
      data: { request_id: "uir-1", turn_id: "active", outcome: "answered" },
      response: { status: 202, ok: true },
    });
  });
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
});

it("reports a failed submission, keeps the draft and allows a retry", async () => {
  const user = userEvent.setup();
  mocks.post
    .mockResolvedValueOnce({
      error: {
        code: "validation_error",
        detail: "Every question must be answered exactly once.",
        title: "Invalid request",
        status: 400,
      },
      response: { status: 400, ok: false },
    })
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce({
      data: { request_id: "uir-1", turn_id: "active", outcome: "answered" },
      response: { status: 202, ok: true },
    });
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });

  const firstRadio = screen.getAllByRole("radio")[0];
  await user.click(screen.getByRole("radio", { name: /Production/ }));
  const secondToggle = screen.getAllByRole("checkbox", {
    name: ui.questionUseFreeText,
  })[1];
  await user.click(secondToggle);
  await user.type(
    screen.getAllByLabelText(ui.questionYourAnswer)[1],
    "Unit tests",
  );
  await user.click(screen.getByRole("button", { name: ui.submitAnswers }));
  // The server's validation problem is reported and the form stays open.
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Every question must be answered exactly once.",
  );
  expect(mocks.post).toHaveBeenCalledTimes(1);
  // Draft answers survive the failure.
  expect(screen.getAllByRole("radio")[1]).toBeChecked();

  // A network failure keeps the form and drafts too.
  await user.click(screen.getByRole("button", { name: ui.submitAnswers }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Your entries were kept",
  );
  expect(firstRadio).not.toBeChecked();
  expect(screen.getAllByRole("radio")[1]).toBeChecked();
  expect(screen.getAllByLabelText(ui.questionYourAnswer)[1]).toHaveValue(
    "Unit tests",
  );

  // The retry succeeds and closes the card.
  await user.click(screen.getByRole("button", { name: ui.submitAnswers }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(3));
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
});

it("reconciles a lost race with another resolution instead of accepting the answer", async () => {
  const user = userEvent.setup();
  mocks.post.mockResolvedValue({
    error: {
      code: "user_input_not_pending",
      detail: "The request was already answered, dismissed or cancelled.",
      title: "User input not pending",
      status: 409,
    },
    response: { status: 409, ok: false },
  });
  let userInputReads = 0;
  let messageReads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: { id: "s1", title: "", active_turn_id: "active" },
        response: { status: 200, ok: true },
      };
    if (path.endsWith("/user-input")) {
      userInputReads += 1;
      return {
        data: { items: userInputReads === 1 ? [waitRequest] : [] },
        response: { status: 200, ok: true },
      };
    }
    if (path.endsWith("/messages")) {
      messageReads += 1;
      return {
        data: {
          items: messageReads === 1 ? [] : [storedCall, storedResult],
          next_cursor: null,
        },
        response: { status: 200, ok: true },
      };
    }
    return { data: { backends: [{ id: "stub" }] } };
  });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await user.click(screen.getByRole("radio", { name: /Production/ }));
  await user.click(
    screen.getAllByRole("checkbox", { name: ui.questionUseFreeText })[1],
  );
  await user.type(
    screen.getAllByLabelText(ui.questionYourAnswer)[1],
    "Unit tests",
  );
  await user.click(screen.getByRole("button", { name: ui.submitAnswers }));
  // The 409 is reported, the card closes and the session state refreshes.
  expect(await screen.findByRole("alert")).toHaveTextContent(
    ui.questionAlreadyResolved,
  );
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
  // The attempted answer is never presented as accepted.
  expect(screen.queryByText(ui.questionAnswerSent)).toBeNull();
  // The confirmed persisted outcome is what gets shown.
  expect(await screen.findByText(ui.questionOutcomeAnswered)).toBeTruthy();
  expect(
    mocks.get.mock.calls.filter(([path]) => String(path).endsWith("/messages"))
      .length,
  ).toBeGreaterThan(1);
});

it("makes no user-input requests and shows no waiting label without the capability", async () => {
  connection.capabilities = ["sessions"];
  mockServer({
    session: { waiting_for_user: true },
    messages: [
      {
        id: "m1",
        role: "user",
        author: { kind: "human", id: "local-human" },
        content: [{ type: "text", text: "Hello there" }],
      },
    ],
  });
  renderChat();
  await screen.findByText("Hello there");
  expect(
    mocks.get.mock.calls.every(
      ([path]) => !String(path).endsWith("/user-input"),
    ),
  ).toBe(true);
  expect(screen.queryByText(ui.waitingForUser)).toBeNull();
  expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull();
  // Normal turn behavior is unchanged: the composer is disabled for the
  // active turn and Stop stays available.
  expect(screen.getByLabelText(ui.message)).toBeDisabled();
  expect(screen.getByRole("button", { name: ui.stop })).toBeTruthy();
});

it("restores a pending request at its call position after a reload", async () => {
  mockServer({ pending: [waitRequest], messages: [storedCall] });
  renderChat();
  const form = await screen.findByRole("form", { name: /Questions/ });
  // The form replaces the raw call at its original position.
  expect(form.closest("article")).toBeTruthy();
  expect(screen.getByText("Let me ask.")).toBeTruthy();
  expect(screen.queryByText(/"questions"/)).toBeNull();
  // Discovery is repeated whenever the chat attaches to the active turn.
  await waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(([path]) =>
        String(path).endsWith("/user-input"),
      ).length,
    ).toBeGreaterThanOrEqual(1),
  );
});

it("keeps one card and its draft when replay overlaps discovery", async () => {
  const user = userEvent.setup();
  const capture = captureStream();
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await user.click(
    screen.getAllByRole("checkbox", { name: ui.questionUseFreeText })[0],
  );
  await user.type(
    screen.getAllByLabelText(ui.questionYourAnswer)[0],
    "keep me",
  );

  // The call arrives from the stream and the request is replayed.
  await emit(capture, 1, {
    type: "tool.called",
    turn_id: "active",
    author: { kind: "agent", id: "agent-1" },
    tool_call: { id: "call-1", name: "ask_user", arguments: askArgs as never },
  });
  await emit(capture, 2, {
    type: "user_input.requested",
    turn_id: "active",
    request: waitRequest,
  });
  await act(async () => {});
  expect(screen.getAllByRole("form", { name: /Questions/ })).toHaveLength(1);
  expect(screen.getAllByLabelText(ui.questionYourAnswer)[0]).toHaveValue(
    "keep me",
  );
});

it("closes the card on cancellation and refreshes the session caches", async () => {
  const capture = captureStream();
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await emit(capture, 1, {
    type: "turn.cancelled",
    turn_id: "active",
    turn: {
      id: "active",
      session_id: "s1",
      status: "cancelled",
      started_at: "2026-01-01T00:00:00Z",
      finished_at: "2026-01-01T00:00:01Z",
    },
  });
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
  // The turn reports its cancellation as terminal history.
  expect(screen.getAllByText(ui.cancelled).length).toBeGreaterThan(0);
  expect(
    mocks.get.mock.calls.filter(([path]) => path === "/sessions/{session_id}")
      .length,
  ).toBeGreaterThan(1);
});

it("closes the card when the request resolves from another client", async () => {
  const capture = captureStream();
  let messageReads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: { id: "s1", title: "", active_turn_id: "active" },
        response: { status: 200, ok: true },
      };
    if (path.endsWith("/user-input"))
      return { data: { items: [waitRequest] }, response: { status: 200 } };
    if (path.endsWith("/messages")) {
      messageReads += 1;
      return {
        data: {
          items: messageReads === 1 ? [] : [storedCall, storedResult],
          next_cursor: null,
        },
        response: { status: 200, ok: true },
      };
    }
    return { data: { backends: [{ id: "stub" }] } };
  });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await emit(capture, 1, {
    type: "user_input.resolved",
    turn_id: "active",
    request: waitRequest,
    outcome: "answered",
  });
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
  // The persisted linked result appears as read-only history.
  expect(await screen.findByText(ui.questionOutcomeAnswered)).toBeTruthy();
  expect(screen.getByText("Staging")).toBeTruthy();
  expect(screen.getByText("Unit tests only")).toBeTruthy();
});

it("opens a later request in the same turn without reusing earlier drafts", async () => {
  const user = userEvent.setup();
  const capture = captureStream();
  const secondRequest: UserInputRequest = {
    id: "uir-2",
    turn_id: "active",
    questions: [
      {
        id: "q-approve",
        text: "Approve the deploy?",
        mode: "single",
        options: [{ id: "opt-yes", label: "Yes" }],
      },
    ],
  };
  let currentPending: unknown[] = [waitRequest];
  mockServer({ pending: () => Promise.resolve(currentPending) });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await user.type(screen.getAllByLabelText(ui.questionYourAnswer)[0], "first");

  // The first request resolves, then the agent asks again in the same turn.
  await emit(capture, 1, {
    type: "user_input.resolved",
    turn_id: "active",
    request: waitRequest,
    outcome: "answered",
  });
  currentPending = [secondRequest];
  await emit(capture, 2, {
    type: "tool.called",
    turn_id: "active",
    author: { kind: "agent", id: "agent-1" },
    tool_call: { id: "call-2", name: "ask_user", arguments: askArgs as never },
  });
  await emit(capture, 3, {
    type: "user_input.requested",
    turn_id: "active",
    request: secondRequest,
  });
  await screen.findByText("Approve the deploy?");
  expect(screen.getAllByLabelText(ui.questionYourAnswer)[0]).toHaveValue("");
  expect(
    screen.queryByText("Which environment should I deploy to?"),
  ).toBeNull();
});

it("ignores a stale discovery response after a confirmed resolution", async () => {
  const capture = captureStream();
  // Every discovery keeps returning the same request, even after resolution.
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await emit(capture, 1, {
    type: "user_input.resolved",
    turn_id: "active",
    request: waitRequest,
    outcome: "dismissed",
  });
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull(),
  );
  // A replayed request signals a refresh whose stale response is ignored.
  await emit(capture, 2, {
    type: "user_input.requested",
    turn_id: "active",
    request: waitRequest,
  });
  await act(async () => {});
  await act(async () => {});
  expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull();
});

it("drops a late discovery response that arrives after navigating away", async () => {
  let release: (value: unknown[]) => void = () => {};
  const blocked = new Promise((resolve) => {
    release = resolve as (value: unknown[]) => void;
  });
  mockServer({ pending: () => blocked as Promise<unknown[]> });
  const view = renderChat();
  await waitFor(() =>
    expect(
      mocks.get.mock.calls.some(([path]) =>
        String(path).endsWith("/user-input"),
      ),
    ).toBe(true),
  );
  view.unmount();
  release([waitRequest]);
  await act(async () => {});
  await act(async () => {});
  expect(screen.queryByRole("form")).toBeNull();
});

it("recovers expired replay with a fresh stream and refreshed state", async () => {
  const capture = captureStream();
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });
  await emit(capture, 1, {
    type: "model.delta",
    turn_id: "active",
    step: 1,
    part: "text",
    text: "Draft before the restart",
  });
  expect(screen.getByText("Draft before the restart")).toBeTruthy();

  const before = mocks.get.mock.calls.length;
  let action: unknown;
  await act(async () => {
    action = await capture.options?.onExpired();
  });
  expect(action).toBe("reconnect");
  // Persisted messages, the session and the pending request are refreshed.
  const calls = mocks.get.mock.calls.slice(before).map(([path]) => path);
  expect(calls.some((path) => String(path).endsWith("/messages"))).toBe(true);
  expect(calls.some((path) => path === "/sessions/{session_id}")).toBe(true);
  expect(calls.some((path) => String(path).endsWith("/user-input"))).toBe(true);
  // The live draft is rebuilt from the fresh replay, not duplicated.
  expect(screen.queryByText("Draft before the restart")).toBeNull();
  expect(screen.getAllByRole("form", { name: /Questions/ })).toHaveLength(1);
});

it("falls back to polling with pending and transcript refreshes", async () => {
  const capture = captureStream();
  mockServer({ pending: [waitRequest] });
  renderChat();
  await screen.findByRole("form", { name: /Questions/ });

  // The first expiry reopens the stream, the second one polls.
  const first = await capture.options?.onExpired();
  expect(first).toBe("reconnect");
  const second = capture.options?.onExpired;
  expect(second).toBeDefined();

  let polls = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: polls === 0 ? "active" : null,
          waiting_for_user: polls === 0,
        },
      };
    if (path.endsWith("/user-input")) {
      polls += 1;
      return { data: { items: [] }, response: { status: 200, ok: true } };
    }
    if (path.endsWith("/messages"))
      return {
        data: { items: [storedCall, storedResult], next_cursor: null },
        response: { status: 200, ok: true },
      };
    if (path.endsWith("/{turn_id}"))
      return {
        data: {
          id: "active",
          session_id: "s1",
          status: polls === 0 ? "running" : "finished",
          started_at: "2026-01-01T00:00:00Z",
        },
      };
    return { data: { backends: [{ id: "stub" }] } };
  });

  const secondAction = await capture.options?.onExpired();
  expect(secondAction).toBe("stop");
  // The polling path refreshed the pending request before the turn ended.
  await waitFor(() =>
    expect(
      mocks.get.mock.calls.some(([path]) =>
        String(path).endsWith("/user-input"),
      ),
    ).toBe(true),
  );
  // The terminal turn is redrawn: the composer returns.
  await waitFor(() => expect(screen.getByLabelText(ui.message)).toBeEnabled());
  expect(screen.queryByRole("form", { name: /Questions/ })).toBeNull();
});

it("shows the waiting label with the composer disabled and Stop available", async () => {
  mockServer({ session: { waiting_for_user: true }, pending: [waitRequest] });
  renderChat();
  expect(await screen.findByText(ui.waitingForUser)).toBeTruthy();
  expect(screen.getByRole("status")).toHaveTextContent(ui.waitingForUser);
  expect(screen.getByLabelText(ui.message)).toBeDisabled();
  expect(screen.getByRole("button", { name: ui.stop })).toBeTruthy();
});

it("keeps an actionable card out of disclosures while generation details stay collapsed", async () => {
  const withGeneration = {
    ...storedCall,
    generation: {
      backend_id: "stub",
      model: "model-x",
      finish_reason: "stop",
      usage: { prompt_tokens: 3, completion_tokens: 2 },
    },
  };
  mockServer({ pending: [waitRequest], messages: [withGeneration] });
  renderChat();
  const form = await screen.findByRole("form", {
    name: "Questions from the agent",
  });
  // The card is directly actionable in the document, not behind a disclosure.
  expect(form.closest("details")).toBeNull();
  expect(form.closest(".transcript")).toBeTruthy();
  // The same contribution keeps its generation metadata collapsed in place.
  const genSummary = screen.getByTitle(ui.generationDetails);
  const genDetails = genSummary.closest("details");
  expect(genDetails).not.toBeNull();
  expect(genDetails?.open).toBe(false);
  // Expanding it reveals the routine metadata.
  genDetails?.querySelector("summary")?.click();
  expect(genDetails?.open).toBe(true);
  expect(genDetails?.textContent).toContain("stub · model-x · stop");
});

it("keeps resolved and cancelled cards directly in the chronological history", async () => {
  const secondCall = {
    id: "m-call-2",
    role: "assistant",
    author: { kind: "agent", id: "agent-1" },
    content: [{ type: "text", text: "Asking again." }],
    tool_calls: [
      { id: "call-2", name: "ask_user", arguments: askArgs as never },
    ],
  };
  const cancelledResult = {
    id: "m-cancelled",
    role: "tool",
    author: { kind: "tool", id: "ask_user" },
    tool_call_id: "call-2",
    content: [{ type: "text", text: CANCELLED_RESULT_TEXT }],
  };
  mockServer({
    messages: [storedCall, storedResult, secondCall, cancelledResult],
  });
  renderChat();
  const answered = await screen.findByText(ui.questionOutcomeAnswered);
  const cancelled = await screen.findByText(ui.questionOutcomeCancelled);
  // Both outcome cards sit directly in the document, not behind a disclosure.
  expect(answered.closest("details")).toBeNull();
  expect(cancelled.closest("details")).toBeNull();
  // Each outcome stays at its own call position in chronological order.
  expect(
    screen.getByText("Let me ask.").compareDocumentPosition(answered) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(
    screen.getByText("Asking again.").compareDocumentPosition(cancelled) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  // The consumed results are not duplicated as generic rows.
  expect(screen.queryByTitle("Tool result")).toBeNull();
});

it("transitions from waiting to running and idle in the open chat", async () => {
  const capture = captureStream();
  let waiting = true;
  let active = true;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: active ? "active" : null,
          waiting_for_user: waiting,
        },
      };
    if (path.endsWith("/user-input"))
      return {
        data: { items: waiting ? [waitRequest] : [] },
        response: { status: 200, ok: true },
      };
    if (path.endsWith("/messages"))
      return {
        data: { items: [storedCall, storedResult], next_cursor: null },
        response: { status: 200, ok: true },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { id: "t1", status: "finished" } };
  });
  renderChat();
  expect(await screen.findByText(ui.waitingForUser)).toBeTruthy();

  // The wait ends: the session reports a running turn without waiting.
  waiting = false;
  await emit(capture, 1, {
    type: "user_input.resolved",
    turn_id: "active",
    request: waitRequest,
    outcome: "answered",
  });
  await waitFor(() => expect(screen.queryByText(ui.waitingForUser)).toBeNull());
  await emit(capture, 2, {
    type: "model.delta",
    turn_id: "active",
    step: 1,
    part: "text",
    text: "",
  });
  expect(screen.queryByText(/Waiting for response/)).toBeNull();
  expect(screen.getByRole("button", { name: ui.stop })).toBeEnabled();
  expect(screen.getByLabelText(ui.message)).toBeDisabled();

  // Idle: the turn finishes and the composer re-enables.
  active = false;
  await emit(capture, 3, {
    type: "turn.finished",
    turn_id: "active",
    turn: {
      id: "active",
      session_id: "s1",
      status: "finished",
      started_at: "2026-01-01T00:00:00Z",
      finished_at: "2026-01-01T00:00:02Z",
    },
  });
  await waitFor(() => expect(screen.getByLabelText(ui.message)).toBeEnabled());
  expect(screen.queryByText(ui.waitingForUser)).toBeNull();
  expect(screen.queryByRole("button", { name: ui.stop })).toBeNull();
});
