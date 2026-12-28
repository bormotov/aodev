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
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import type {
  BoardEditPreview,
  BoardEditReview,
  ToolApprovalRequest,
} from "./boardEdits";
import { Chat } from "./Chat";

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
  capabilities: [
    "sessions",
    "tool-approvals",
    "project-board-edit-approval",
  ] as string[],
  active_workspace_id: null as string | null,
};

type Message = components["schemas"]["Message"];

const preview = (
  overrides: Partial<BoardEditPreview> = {},
): BoardEditPreview => ({
  kind: "board_card_edit",
  preview_id: "preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  card_id: "card-1",
  card_title: "Write release notes",
  revision: 2,
  reason: "Update after review.",
  changes: [
    {
      field: "description",
      before: "Old line",
      after: "New line\nSecond line",
      diff: "--- before/description\n+++ after/description\n@@ -1 +1,2 @@\n-Old line\n+New line\n+Second line\n",
    },
  ],
  ...overrides,
});

const request = (
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest => ({
  id: "request-1",
  turn_id: "turn-1",
  participant_id: "member-1",
  tool_call_id: "call-1",
  tool_id: "project_board_update",
  tool_name: "project_board_update",
  eligible_for_reuse: false,
  preview: preview(),
  status: "pending",
  ...overrides,
});

const review = (overrides: Partial<BoardEditReview> = {}): BoardEditReview => ({
  request_id: "request-1",
  turn_id: "turn-1",
  participant_id: "member-1",
  tool_call_id: "call-1",
  preview: preview(),
  resolved_at: "2026-12-28T12:00:00Z",
  outcome: "applied",
  ...overrides,
});

const assistantCall = (
  id: string,
  text: string,
  callId: string,
  turnId = "turn-1",
  participantId?: string,
): Message => ({
  id,
  role: "assistant",
  author: { kind: "agent", id: "agent-1" },
  ...(participantId ? { participant_id: participantId } : {}),
  turn_id: turnId,
  content: [{ type: "text", text }],
  tool_calls: [{ id: callId, name: "project_board_update" }],
});

const userText = (id: string, text: string): Message => ({
  id,
  role: "user",
  author: { kind: "human", id: "local-human" },
  content: [{ type: "text", text }],
});

const groupSession = {
  id: "s1",
  title: "Group chat",
  active_turn_id: null,
  session_participants: [
    { kind: "user", id: "local-human" },
    {
      kind: "agent",
      id: "member-1",
      agent_id: "agent-1",
      display_name: "First",
    },
    {
      kind: "agent",
      id: "member-2",
      agent_id: "agent-2",
      display_name: "Second",
    },
  ],
};

interface ServerState {
  session?: Record<string, unknown>;
  messages?: Message[];
  pending?: ToolApprovalRequest[];
  reviews?: BoardEditReview[];
}

function mockServer(state: ServerState = {}) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return {
        data: {
          id: "s1",
          title: "",
          active_turn_id: null,
          ...state.session,
        },
      };
    if (path.endsWith("/messages"))
      return {
        data: { items: state.messages ?? [], next_cursor: null },
        response: { ok: true, status: 200 },
      };
    if (path.endsWith("/tool-approval-requests"))
      return {
        data: { items: state.pending ?? [] },
        response: { ok: true, status: 200 },
      };
    if (path.endsWith("/board-edit-reviews"))
      return {
        data: { items: state.reviews ?? [], next_cursor: null },
        response: { ok: true, status: 200 },
      };
    if (path.endsWith("/tool-approvals"))
      return {
        data: { items: [] },
        response: { ok: true, status: 200 },
      };
    if (path === "/backends") return { data: { backends: [{ id: "stub" }] } };
    return { data: { id: "t1", status: "finished" } };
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
  connection.capabilities = [
    "sessions",
    "tool-approvals",
    "project-board-edit-approval",
  ];
  mocks.stream.mockResolvedValue(undefined);
  mockServer();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("makes no board edit history request on a server without the capability", async () => {
  connection.capabilities = ["sessions", "tool-approvals"];
  const ordinary = request({
    id: "ordinary-1",
    tool_id: "tool-read",
    tool_name: "read_file",
    eligible_for_reuse: true,
  });
  delete ordinary.preview;
  mockServer({ pending: [ordinary] });
  renderChat();

  expect(await screen.findByText("Allow read_file?")).toBeInTheDocument();
  expect(
    mocks.get.mock.calls.some(([path]) =>
      String(path).endsWith("/board-edit-reviews"),
    ),
  ).toBe(false);
  expect(
    screen.queryByRole("form", { name: ui.boardEditReviewLabel }),
  ).toBeNull();
});

it("renders pending edits inline, attributes group participants, and binds each decision", async () => {
  connection.capabilities = [
    "sessions",
    "tool-approvals",
    "multi-agent-chats",
    "project-board-edit-approval",
  ];
  let pending = [
    request({
      id: "request-a",
      participant_id: "member-1",
      tool_call_id: "call-a",
      turn_id: "turn-a",
      preview: preview({ card_title: "First card" }),
    }),
    request({
      id: "request-b",
      participant_id: "member-2",
      tool_call_id: "call-b",
      turn_id: "turn-b",
      preview: preview({ preview_id: "preview-2", card_title: "Second card" }),
    }),
  ];
  let reviews: BoardEditReview[] = [];
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return { data: groupSession, response: { ok: true, status: 200 } };
    if (path.endsWith("/messages"))
      return {
        data: {
          items: [
            assistantCall(
              "m-a",
              "First proposal.",
              "call-a",
              "turn-a",
              "member-1",
            ),
            assistantCall(
              "m-b",
              "Second proposal.",
              "call-b",
              "turn-b",
              "member-2",
            ),
          ],
          next_cursor: null,
        },
        response: { ok: true, status: 200 },
      };
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: pending }, response: { ok: true, status: 200 } };
    if (path.endsWith("/board-edit-reviews"))
      return { data: { items: reviews, next_cursor: null } };
    if (path.endsWith("/tool-approvals")) return { data: { items: [] } };
    return { data: { backends: [{ id: "stub" }] } };
  });
  mocks.post.mockImplementation(async (path: string, init: unknown) => {
    const requestId = (init as { params: { path: { request_id: string } } })
      .params.path.request_id;
    pending = pending.filter((item) => item.id !== requestId);
    reviews = [
      review({
        request_id: requestId,
        participant_id: requestId === "request-a" ? "member-1" : "member-2",
        tool_call_id: requestId === "request-a" ? "call-a" : "call-b",
        outcome: "denied",
      }),
    ];
    expect(path).toBe(
      "/sessions/{session_id}/tool-approvals/{request_id}/answer",
    );
    return {
      data: {
        request_id: requestId,
        turn_id: "turn-a",
        outcome: "denied",
        edit_outcome: "denied",
      },
      response: { ok: true, status: 202 },
    };
  });
  renderChat();

  expect(
    await screen.findByText("Board edit requested by First"),
  ).toBeInTheDocument();
  expect(
    screen.getByText("Board edit requested by Second"),
  ).toBeInTheDocument();
  const first = screen
    .getByText("Board edit requested by First")
    .closest("form");
  const second = screen
    .getByText("Board edit requested by Second")
    .closest("form");
  expect(first).toBeTruthy();
  expect(second).toBeTruthy();
  expect(within(first as HTMLElement).getByText("First card")).toBeTruthy();
  expect(within(second as HTMLElement).getByText("Second card")).toBeTruthy();

  await userEvent.click(
    within(first as HTMLElement).getByRole("button", {
      name: ui.rejectBoardEdit,
    }),
  );
  await waitFor(() =>
    expect(
      screen.getAllByRole("form", { name: ui.boardEditReviewLabel }),
    ).toHaveLength(1),
  );
  const answerCalls = mocks.post.mock.calls.filter(
    ([path]) =>
      path === "/sessions/{session_id}/tool-approvals/{request_id}/answer",
  );
  expect(answerCalls).toHaveLength(1);
  expect(answerCalls[0][1]).toMatchObject({
    params: { path: { session_id: "s1", request_id: "request-a" } },
    body: { decision: "deny" },
  });
  expect(
    screen.getByText("Board edit requested by Second").closest("form"),
  ).toBeTruthy();
  expect(
    screen.getByText("Board edit requested by First").closest("form"),
  ).toBeNull();
});

it("does not treat composer agreement or Enter as approval", async () => {
  const user = userEvent.setup();
  mockServer({
    pending: [request()],
    messages: [assistantCall("m-1", "Please review.", "call-1")],
  });
  mocks.post.mockResolvedValue({
    error: {
      code: "session_busy",
      detail: "The conversation is waiting for a decision.",
      title: "Session busy",
      status: 409,
    },
    response: { ok: false, status: 409 },
  });
  renderChat();

  await screen.findByRole("form", { name: ui.boardEditReviewLabel });
  const composer = screen.getByLabelText(ui.message);
  await user.type(composer, "Yes, apply changes.");
  await user.keyboard("{Enter}");

  await waitFor(() =>
    expect(
      mocks.post.mock.calls.some(
        ([path]) => path === "/sessions/{session_id}/turns",
      ),
    ).toBe(true),
  );
  expect(
    mocks.post.mock.calls.some(([path]) =>
      String(path).endsWith("/tool-approvals/{request_id}/answer"),
    ),
  ).toBe(false);
  expect(composer).toHaveValue("Yes, apply changes.");
  expect(
    screen.getByRole("form", { name: ui.boardEditReviewLabel }),
  ).toBeInTheDocument();
});

it("preserves the draft while the review resolves and replaces controls with history", async () => {
  const user = userEvent.setup();
  let pending = [request()];
  let reviews: BoardEditReview[] = [];
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/sessions/{session_id}")
      return { data: { id: "s1", title: "", active_turn_id: null } };
    if (path.endsWith("/messages"))
      return {
        data: {
          items: [assistantCall("m-1", "Please review.", "call-1")],
          next_cursor: null,
        },
      };
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: pending } };
    if (path.endsWith("/board-edit-reviews"))
      return { data: { items: reviews, next_cursor: null } };
    if (path.endsWith("/tool-approvals")) return { data: { items: [] } };
    return { data: { backends: [{ id: "stub" }] } };
  });
  mocks.post.mockImplementation(async () => {
    pending = [];
    reviews = [review({ outcome: "denied" })];
    return {
      data: {
        request_id: "request-1",
        turn_id: "turn-1",
        outcome: "denied",
        edit_outcome: "denied",
      },
      response: { ok: true, status: 202 },
    };
  });
  renderChat();

  const form = await screen.findByRole("form", {
    name: ui.boardEditReviewLabel,
  });
  const composer = screen.getByLabelText(ui.message);
  await user.type(composer, "Keep this follow-up.");
  await user.click(
    within(form).getByRole("button", { name: ui.rejectBoardEdit }),
  );

  expect(
    await screen.findByText(ui.boardEditOutcomeDenied),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("form", { name: ui.boardEditReviewLabel }),
  ).toBeNull();
  expect(composer).toHaveValue("Keep this follow-up.");
  expect(
    screen.getByRole("region", { name: ui.boardEditReviewLabel }),
  ).toBeInTheDocument();
});

it("restores terminal reviews in saved transcript order with stale guidance", async () => {
  mockServer({
    reviews: [review({ outcome: "stale" })],
    messages: [
      userText("m-1", "Before the proposal."),
      assistantCall("m-2", "Proposing the edit.", "call-1", "turn-1"),
      userText("m-3", "After the proposal."),
    ],
  });
  renderChat();

  const card = await screen.findByRole("region", {
    name: ui.boardEditReviewLabel,
  });
  expect(card).toHaveTextContent(ui.boardEditOutcomeStale);
  expect(card).toHaveTextContent(ui.boardEditStale);
  expect(card).toHaveTextContent("+New line");
  expect(within(card).getAllByText("-Old line")).toHaveLength(1);

  const before = screen.getByText("Before the proposal.");
  const proposal = screen.getByText("Proposing the edit.");
  const after = screen.getByText("After the proposal.");
  expect(
    before.compareDocumentPosition(proposal) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(
    proposal.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(
    card.compareDocumentPosition(after) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(within(card).queryByRole("button")).toBeNull();
});

it("uses the agent name when a single-agent membership has no display name", async () => {
  mockServer({
    session: {
      session_participants: [
        { kind: "agent", id: "member-single", agent_id: "agent-single" },
      ],
      participants: [
        { kind: "agent", id: "agent-single", label: "Solo writer" },
      ],
    },
    pending: [request({ participant_id: "member-single" })],
  });
  renderChat();

  expect(
    await screen.findByText("Board edit requested by Solo writer"),
  ).toBeInTheDocument();
});

it("never falls back to generic approval for an incomplete preview", async () => {
  const incomplete = request();
  delete incomplete.preview;
  mockServer({
    pending: [incomplete],
    messages: [assistantCall("m-1", "Proposing the edit.", "call-1")],
  });
  renderChat();

  const form = await screen.findByRole("region", {
    name: ui.boardEditReviewLabel,
  });
  expect(within(form).getByText(ui.boardEditPreviewUnavailable)).toBeTruthy();
  expect(
    within(form).queryByRole("button", { name: ui.applyBoardEdit }),
  ).toBeNull();
  expect(
    within(form).queryByRole("button", { name: ui.allowToolOnce }),
  ).toBeNull();
  expect(
    screen.queryByText("Allow project_board_update?"),
  ).not.toBeInTheDocument();
  expect(
    within(form).getByRole("button", { name: ui.rejectBoardEdit }),
  ).toBeInTheDocument();
});
