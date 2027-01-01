// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { createApi } from "../../api/client";
import { text as ui } from "../../strings";
import type {
  BoardArtifactPreview,
  BoardEditPreview,
  BoardEditReview,
  ToolApprovalRequest,
} from "./boardEdits";
import type { Event } from "./turnReducer";
import { useToolApprovals } from "./useToolApprovals";

const preview = (
  overrides: Partial<BoardEditPreview> = {},
): BoardEditPreview => ({
  kind: "board_card_edit",
  preview_id: "preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  card_id: "card-1",
  card_title: "Write release notes",
  revision: 1,
  reason: "Update after review.",
  changes: [
    {
      field: "title",
      before: "Old title",
      after: "New title",
      diff: "--- before/title\n+++ after/title\n@@ -1 +1 @@\n-Old title\n+New title\n",
    },
  ],
  ...overrides,
});

const request = (
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest => ({
  id: "request-1",
  turn_id: "turn-1",
  participant_id: "participant-1",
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
  participant_id: "participant-1",
  tool_call_id: "call-1",
  preview: preview(),
  resolved_at: "2026-12-28T12:00:00Z",
  outcome: "applied",
  ...overrides,
});

const ordinary = (): ToolApprovalRequest => {
  const item = request({
    id: "ordinary-1",
    tool_id: "tool-read",
    tool_name: "read_file",
    eligible_for_reuse: true,
  });
  delete item.preview;
  return item;
};

function setup({
  boardEditEnabled = true,
  get,
  post,
}: {
  boardEditEnabled?: boolean;
  get: ReturnType<typeof vi.fn>;
  post?: ReturnType<typeof vi.fn>;
}) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const api = { GET: get, POST: post ?? vi.fn() } as unknown as ReturnType<
    typeof createApi
  >;
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cache}>{children}</QueryClientProvider>
  );
  return renderHook(
    ({ sessionId }) =>
      useToolApprovals({
        api,
        sessionId,
        enabled: true,
        boardEditEnabled,
      }),
    { wrapper, initialProps: { sessionId: "s1" } },
  );
}

afterEach(() => {
  cleanup();
});

it("never requests edit history when the server lacks project-board-edit-approval", async () => {
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: [ordinary()] } };
    return { data: { items: [], next_cursor: null } };
  });
  const { result } = setup({ boardEditEnabled: false, get });

  await waitFor(() => expect(result.current.pending).toHaveLength(1));
  await act(async () => {
    await result.current.reconcile();
  });
  expect(
    get.mock.calls.some(([path]) => path.endsWith("/board-edit-reviews")),
  ).toBe(false);
  expect(result.current.reviews).toEqual([]);
});

it("loads pending edits and history pages newest first without duplicating reviews", async () => {
  const first = review({
    request_id: "review-2",
    resolved_at: "2026-12-28T12:01:00Z",
  });
  const second = review({ request_id: "review-1", outcome: "denied" });
  const get = vi.fn(async (path: string, options: unknown) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: [request()] } };
    if (path.endsWith("/board-edit-reviews")) {
      const cursor = (options as { params?: { query?: { cursor?: string } } })
        .params?.query?.cursor;
      return {
        data: cursor
          ? { items: [second], next_cursor: null }
          : { items: [first], next_cursor: "page-2" },
      };
    }
    return { data: { items: [] } };
  });
  const { result } = setup({ get });

  await waitFor(() => expect(result.current.pending).toHaveLength(1));
  await waitFor(() =>
    expect(result.current.reviews.map((item) => item.request_id)).toEqual([
      "review-2",
      "review-1",
    ]),
  );
  expect(
    get.mock.calls.filter(([path]) => path.endsWith("/board-edit-reviews")),
  ).toHaveLength(2);
});

it("submits only the exact preview once and reconciles the terminal history", async () => {
  let resolved = false;
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: resolved ? [] : [request()] } };
    if (path.endsWith("/board-edit-reviews"))
      return {
        data: { items: resolved ? [review()] : [], next_cursor: null },
      };
    return { data: { items: [] } };
  });
  const post = vi.fn(async () => {
    resolved = true;
    return {
      data: {
        request_id: "request-1",
        turn_id: "turn-1",
        outcome: "allow_once",
        edit_outcome: "applied",
      },
      response: { ok: true, status: 202 },
    };
  });
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    void result.current.answer("request-1", "allow_once");
    void result.current.answer("request-1", "allow_once");
  });

  await waitFor(() => expect(result.current.pending).toHaveLength(0));
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(
    "/sessions/{session_id}/tool-approvals/{request_id}/answer",
    {
      params: { path: { session_id: "s1", request_id: "request-1" } },
      body: { decision: "allow_once", preview_id: "preview-1" },
    },
  );
  expect(result.current.reviews).toEqual([review()]);
  expect(result.current.errors).toEqual({});
});

it("rejects reusable decisions and incomplete preview acceptance without posting", async () => {
  const missing = request({ id: "incomplete-1" });
  delete missing.preview;
  const complete = request({ id: "complete-1" });
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: [missing, complete] } };
    return { data: { items: [], next_cursor: null } };
  });
  const post = vi.fn();
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(2));

  await act(async () => {
    await result.current.answer("incomplete-1", "allow_once");
    await result.current.answer("complete-1", "allow_in_session");
  });
  expect(post).not.toHaveBeenCalled();
  expect(result.current.errors["incomplete-1"]).toBe(
    ui.boardEditPreviewUnavailable,
  );
  expect(result.current.errors["complete-1"]).toBe(
    ui.boardEditReusableUnavailable,
  );
  expect(result.current.pending).toHaveLength(2);

  post.mockResolvedValue({
    data: {
      request_id: "incomplete-1",
      turn_id: "turn-1",
      outcome: "denied",
      edit_outcome: "denied",
    },
    response: { ok: true, status: 202 },
  });
  await act(async () => {
    await result.current.answer("incomplete-1", "deny");
  });
  expect(post).toHaveBeenCalledWith(
    "/sessions/{session_id}/tool-approvals/{request_id}/answer",
    expect.objectContaining({ body: { decision: "deny" } }),
  );
  await waitFor(() => expect(result.current.pending).toHaveLength(1));
});

it("reconciles a lost answer response and restores the recorded review once", async () => {
  let resolved = false;
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: resolved ? [] : [request()] } };
    if (path.endsWith("/board-edit-reviews"))
      return {
        data: { items: resolved ? [review()] : [], next_cursor: null },
      };
    return { data: { items: [] } };
  });
  const post = vi.fn(async () => {
    resolved = true;
    throw new TypeError("connection reset");
  });
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    await result.current.answer("request-1", "allow_once");
  });

  expect(result.current.pending).toHaveLength(0);
  expect(result.current.reviews).toEqual([review()]);
  expect(result.current.errors).toEqual({});
  await act(async () => {
    await result.current.reconcile();
  });
  expect(result.current.reviews).toHaveLength(1);
  expect(result.current.pending).toHaveLength(0);
});

it("keeps a retryable failure visible and completes on the next attempt", async () => {
  let resolved = false;
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: resolved ? [] : [request()] } };
    if (path.endsWith("/board-edit-reviews"))
      return {
        data: { items: resolved ? [review()] : [], next_cursor: null },
      };
    return { data: { items: [] } };
  });
  const post = vi
    .fn()
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockImplementationOnce(async () => {
      resolved = true;
      return {
        data: {
          request_id: "request-1",
          turn_id: "turn-1",
          outcome: "allow_once",
          edit_outcome: "applied",
        },
        response: { ok: true, status: 202 },
      };
    });
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    await result.current.answer("request-1", "allow_once");
  });
  expect(result.current.errors["request-1"]).toBe(ui.boardEditSubmitFailed);
  expect(result.current.pending).toHaveLength(1);
  expect(result.current.reviews).toEqual([]);

  await act(async () => {
    await result.current.answer("request-1", "allow_once");
  });
  await waitFor(() => expect(result.current.reviews).toHaveLength(1));
  expect(result.current.pending).toHaveLength(0);
  expect(result.current.errors).toEqual({});
  expect(post).toHaveBeenCalledTimes(2);
});

it("deduplicates replayed requests against pending and loaded history", async () => {
  let history = [review({ request_id: "request-history" })];
  let pending = [
    request(),
    request({ id: "request-history", tool_call_id: "call-history" }),
  ];
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: pending } };
    if (path.endsWith("/board-edit-reviews"))
      return { data: { items: history, next_cursor: null } };
    return { data: { items: [] } };
  });
  const { result } = setup({ get });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));
  expect(result.current.reviews).toHaveLength(1);

  const requestEvent = (item: ToolApprovalRequest): Event =>
    ({
      type: "tool_approval.requested",
      turn_id: item.turn_id,
      approval_request: item,
    }) as Event;
  act(() => {
    result.current.onEvent(requestEvent(request()));
    result.current.onEvent(
      requestEvent(
        request({ id: "request-history", tool_call_id: "call-history" }),
      ),
    );
    result.current.onEvent(requestEvent(request({ id: "request-2" })));
  });
  await waitFor(() =>
    expect(result.current.pending.map((item) => item.id)).toEqual([
      "request-1",
      "request-2",
    ]),
  );

  pending = [request(), request({ id: "request-2" })];
  await act(async () => {
    await result.current.reconcile();
  });
  expect(result.current.pending.map((item) => item.id)).toEqual([
    "request-1",
    "request-2",
  ]);

  history = [review({ request_id: "request-2" }), ...history];
  pending = [request()];
  act(() => {
    result.current.onEvent({
      type: "tool_approval.resolved",
      turn_id: "turn-1",
      approval_request: request({ id: "request-2" }),
      approval_outcome: "allow_once",
      edit_outcome: "applied",
    } as Event);
  });
  await waitFor(() =>
    expect(result.current.reviews.map((item) => item.request_id)).toEqual([
      "request-2",
      "request-history",
    ]),
  );
  expect(result.current.pending.map((item) => item.id)).toEqual(["request-1"]);
});

it("keeps ordinary approvals unchanged and sends no preview identifier", async () => {
  const item = ordinary();
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: [item] } };
    return { data: { items: [], next_cursor: null } };
  });
  const post = vi.fn(async () => ({
    data: {
      request_id: "ordinary-1",
      turn_id: "turn-1",
      outcome: "allow_in_session",
      approval_id: "approval-1",
    },
    response: { ok: true, status: 202 },
  }));
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    await result.current.answer("ordinary-1", "allow_in_session");
  });
  expect(post).toHaveBeenCalledWith(
    "/sessions/{session_id}/tool-approvals/{request_id}/answer",
    {
      params: { path: { session_id: "s1", request_id: "ordinary-1" } },
      body: { decision: "allow_in_session" },
    },
  );
  await waitFor(() => expect(result.current.pending).toHaveLength(0));
  expect(result.current.reviews).toEqual([]);
});

it("surfaces a history read error and clears it on retry", async () => {
  let failHistory = true;
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/tool-approval-requests"))
      return { data: { items: [] } };
    if (path.endsWith("/board-edit-reviews")) {
      if (failHistory) return { data: undefined, response: { ok: false } };
      return { data: { items: [review()], next_cursor: null } };
    }
    return { data: { items: [] } };
  });
  const { result } = setup({ get });
  await waitFor(() =>
    expect(result.current.historyError).toBe(ui.loadBoardEditHistoryError),
  );

  failHistory = false;
  await act(async () => {
    await result.current.reconcile();
  });
  expect(result.current.historyError).toBe("");
  expect(result.current.reviews).toEqual([review()]);
});

const relationPreview = {
  kind: "board_relation" as const,
  preview_id: "relation-preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  agent_id: "agent-1",
  agent_name: "Writer",
  operation: "add" as const,
  subject: { id: "card-a", title: "Dependent", column_id: "backlog" },
  object: { id: "card-b", title: "Prerequisite", column_id: "doing" },
  subject_revision: 2,
  object_revision: 1,
  relation_kind: "depends_on" as const,
  direction: "depends_on" as const,
  reason: "Needed for the plan.",
  blocking_effect: "adds_prerequisite" as const,
};

function relationRequest(): ToolApprovalRequest {
  const item = request({
    id: "relation-1",
    tool_id: "project_board_link",
    tool_name: "project_board_link",
    eligible_for_reuse: false,
  });
  delete item.preview;
  item.relation_preview = relationPreview;
  return item;
}

it("submits the exact relation preview for denial and records the outcome", async () => {
  const get = vi.fn(async (path: string) =>
    path.endsWith("/tool-approval-requests")
      ? { data: { items: [relationRequest()] } }
      : { data: { items: [], next_cursor: null } },
  );
  const post = vi.fn(async () => ({
    data: {
      request_id: "relation-1",
      turn_id: "turn-1",
      outcome: "denied",
      relation_preview: relationPreview,
      relation_outcome: "denied",
    },
    response: { ok: true, status: 202 },
  }));
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    await result.current.answer("relation-1", "deny");
  });

  expect(post).toHaveBeenCalledWith(
    "/sessions/{session_id}/tool-approvals/{request_id}/answer",
    {
      params: { path: { session_id: "s1", request_id: "relation-1" } },
      body: { decision: "deny", preview_id: "relation-preview-1" },
    },
  );
  expect(result.current.relationReviews[0]?.outcome).toBe("denied");
  expect(result.current.pending).toHaveLength(0);
});

it("refuses reusable or malformed relation decisions without posting", async () => {
  const malformed = relationRequest();
  malformed.id = "relation-2";
  malformed.relation_preview = undefined;
  const get = vi.fn(async (path: string) =>
    path.endsWith("/tool-approval-requests")
      ? { data: { items: [relationRequest(), malformed] } }
      : { data: { items: [], next_cursor: null } },
  );
  const post = vi.fn();
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(2));

  await act(async () => {
    await result.current.answer("relation-1", "allow_in_session");
    await result.current.answer("relation-2", "allow_once");
  });

  expect(post).not.toHaveBeenCalled();
  expect(result.current.errors["relation-1"]).toBe(
    ui.boardEditReusableUnavailable,
  );
  expect(result.current.errors["relation-2"]).toBe(
    ui.boardRelationPreviewUnavailable,
  );
});

it("surfaces a cycle conflict and closes the pending relation", async () => {
  const get = vi.fn(async (path: string) =>
    path.endsWith("/tool-approval-requests")
      ? { data: { items: [relationRequest()] } }
      : { data: { items: [], next_cursor: null } },
  );
  const post = vi.fn(async () => ({
    response: { ok: false, status: 409 },
    error: {
      code: "board_dependency_cycle",
      detail: "The reviewed dependency now closes a directed cycle.",
    },
  }));
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    await result.current.answer("relation-1", "allow_once");
  });

  expect(result.current.pending).toHaveLength(0);
  expect(result.current.errors["relation-1"]).toContain("cycle");
});

const artifactPreview: BoardArtifactPreview = {
  kind: "board_artifact",
  preview_id: "artifact-preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  agent_id: "agent-1",
  agent_name: "Writer",
  operation: "remove",
  card: { id: "card-1", title: "Write release notes", column_id: "doing" },
  card_revision: 3,
  artifact: {
    id: "link-1",
    kind: "openspec",
    reference: {
      change: "2026-12-20-add-greeting",
      archived: true,
      artifact: "tasks",
      section: "2",
    },
    created_at: "2026-12-10T12:00:00Z",
    section_heading: "2. Verify greeting",
    status: "available",
  },
  reason: "Verification is complete.",
};

function artifactRequest(
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest {
  const item = request({
    id: "artifact-1",
    tool_id: "project_board_detach",
    tool_name: "project_board_detach",
    ...overrides,
  });
  delete item.preview;
  item.artifact_preview = artifactPreview;
  return item;
}

it("submits the exact artifact preview for denial and records the outcome", async () => {
  const get = vi.fn(async (path: string) =>
    path.endsWith("/tool-approval-requests")
      ? { data: { items: [artifactRequest()] } }
      : { data: { items: [], next_cursor: null } },
  );
  const post = vi.fn(async () => ({
    data: {
      request_id: "artifact-1",
      turn_id: "turn-1",
      outcome: "denied",
      artifact_preview: artifactPreview,
      artifact_outcome: "denied",
    },
    response: { ok: true, status: 202 },
  }));
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(1));

  await act(async () => {
    await result.current.answer("artifact-1", "deny");
  });

  expect(post).toHaveBeenCalledWith(
    "/sessions/{session_id}/tool-approvals/{request_id}/answer",
    {
      params: { path: { session_id: "s1", request_id: "artifact-1" } },
      body: { decision: "deny", preview_id: "artifact-preview-1" },
    },
  );
  expect(result.current.artifactReviews[0]?.outcome).toBe("denied");
  expect(result.current.pending).toHaveLength(0);
});

it("refuses reusable or malformed artifact decisions without posting", async () => {
  const malformed = artifactRequest({ id: "artifact-2" });
  malformed.artifact_preview = {
    ...artifactPreview,
    artifact: { ...artifactPreview.artifact, id: "" },
  };
  const get = vi.fn(async (path: string) =>
    path.endsWith("/tool-approval-requests")
      ? { data: { items: [artifactRequest(), malformed] } }
      : { data: { items: [], next_cursor: null } },
  );
  const post = vi.fn();
  const { result } = setup({ get, post });
  await waitFor(() => expect(result.current.pending).toHaveLength(2));

  await act(async () => {
    await result.current.answer("artifact-1", "allow_in_session");
    await result.current.answer("artifact-2", "allow_once");
  });

  expect(post).not.toHaveBeenCalled();
  expect(result.current.errors["artifact-1"]).toBe(
    ui.boardArtifactReusableUnavailable,
  );
  expect(result.current.errors["artifact-2"]).toBe(
    ui.boardArtifactPreviewUnavailable,
  );
});
