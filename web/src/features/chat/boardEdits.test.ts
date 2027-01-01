import { describe, expect, it } from "vitest";
import type { components } from "../../api/schema";
import {
  artifactReviewFromEvent,
  artifactReviewFromResolution,
  type BoardArtifact,
  type BoardArtifactPreview,
  type BoardEditPreview,
  buildBoardEditPlan,
  isArtifactApproval,
  isBoardEditApproval,
  parseArtifactPreview,
  parseArtifactReference,
  parseBoardEditPreview,
  reviewFromEvent,
  reviewFromResolution,
  type ToolApprovalRequest,
} from "./boardEdits";
import type { Event } from "./turnReducer";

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

const assistant = (
  id: string,
  callId: string,
  turnId?: string,
): components["schemas"]["Message"] => ({
  id,
  role: "assistant",
  author: { kind: "agent", id: "agent-1" },
  content: [{ type: "text", text: "Proposing an edit." }],
  tool_calls: [{ id: callId, name: "project_board_update" }],
  ...(turnId ? { turn_id: turnId } : {}),
});

const event = (overrides: Record<string, unknown> = {}): Event =>
  ({
    type: "tool_approval.resolved",
    turn_id: "turn-1",
    approval_request: request(),
    approval_outcome: "allow_once",
    edit_outcome: "applied",
    ...overrides,
  }) as Event;

describe("board edit classification", () => {
  it("recognizes preview-bearing and canonical project edits, including incomplete previews", () => {
    expect(isBoardEditApproval(request())).toBe(true);
    expect(
      isBoardEditApproval(
        request({ preview: undefined, tool_name: "project_board_update" }),
      ),
    ).toBe(true);
    expect(
      isBoardEditApproval(
        request({
          preview: undefined,
          tool_id: "workspace-1/project_board_update",
          tool_name: "Update a card",
        }),
      ),
    ).toBe(true);
    const ordinary = request({
      tool_id: "tool-read",
      tool_name: "read_file",
    });
    delete ordinary.preview;
    expect(isBoardEditApproval(ordinary)).toBe(false);
  });
});

describe("board edit preview validation", () => {
  it("accepts a complete preview and preserves literal display text", () => {
    const literal = preview({
      reason: "Use <b>literal</b> & keep spacing.",
      changes: [
        {
          field: "description",
          before: "<script>alert(1)</script>",
          after: "  Line one\nLine two  ",
          diff: "--- before/description\n+++ after/description\n@@ -1 +1,2 @@\n-<script>alert(1)</script>\n+  Line one\n+Line two  \n",
        },
      ],
    });
    expect(parseBoardEditPreview(literal)).toEqual(literal);
  });

  it.each([
    ["null", null],
    ["an array", []],
    ["an unknown kind", { ...preview(), kind: "other" }],
    ["a missing preview ID", { ...preview(), preview_id: undefined }],
    ["a blank preview ID", { ...preview(), preview_id: "  " }],
    ["a blank project ID", { ...preview(), project_id: "" }],
    ["a blank card ID", { ...preview(), card_id: " " }],
    ["a blank reason", { ...preview(), reason: "\n\t" }],
    ["a non-string project name", { ...preview(), project_name: 2 }],
    ["a fractional revision", { ...preview(), revision: 1.5 }],
    ["a zero revision", { ...preview(), revision: 0 }],
    ["a string revision", { ...preview(), revision: "1" }],
    ["empty changes", { ...preview(), changes: [] }],
    ["a non-object change", { ...preview(), changes: ["title"] }],
    [
      "an unknown field",
      {
        ...preview(),
        changes: [
          { field: "column_id", before: null, after: "done", diff: "" },
        ],
      },
    ],
    [
      "a duplicated field",
      {
        ...preview(),
        changes: [preview().changes[0], preview().changes[0]],
      },
    ],
    [
      "a numeric before value",
      {
        ...preview(),
        changes: [{ ...preview().changes[0], before: 1 }],
      },
    ],
    [
      "an undefined after value",
      {
        ...preview(),
        changes: [{ ...preview().changes[0], after: undefined }],
      },
    ],
    [
      "a missing diff",
      {
        ...preview(),
        changes: [{ ...preview().changes[0], diff: undefined }],
      },
    ],
  ])("rejects %s", (_name, value) => {
    expect(parseBoardEditPreview(value)).toBeNull();
  });

  it("does not reject additive unknown preview fields", () => {
    const extended = { ...preview(), future_metadata: { any: true } };
    expect(parseBoardEditPreview(extended)).toEqual(extended);
  });
});

describe("board edit outcome conversion", () => {
  it("uses stream edit outcomes before the generic approval outcome", () => {
    const resolved = reviewFromEvent(
      event({ approval_outcome: "failed", edit_outcome: "stale" }),
      request(),
    );
    expect(resolved).toMatchObject({
      request_id: "request-1",
      turn_id: "turn-1",
      participant_id: "participant-1",
      tool_call_id: "call-1",
      preview: preview(),
      outcome: "stale",
    });
    expect(Date.parse(resolved?.resolved_at ?? "")).not.toBeNaN();
  });

  it.each([
    ["allow_once", "applied"],
    ["denied", "denied"],
    ["cancelled", "cancelled"],
    ["failed", "failed"],
    ["expired", "expired"],
  ] as const)("maps %s without an explicit edit outcome to %s", (approvalOutcome, expected) => {
    const document = event({ approval_outcome: approvalOutcome });
    delete document.edit_outcome;
    expect(reviewFromEvent(document, request())?.outcome).toBe(expected);
  });

  it("returns no review for incomplete previews or missing outcomes", () => {
    expect(
      reviewFromEvent(event(), request({ preview: undefined })),
    ).toBeNull();
    expect(
      reviewFromEvent(
        event({ edit_outcome: undefined, approval_outcome: undefined }),
        request(),
      ),
    ).toBeNull();
  });

  it("converts answer resolutions using the edit outcome", () => {
    expect(
      reviewFromResolution(
        request(),
        {
          request_id: "request-1",
          turn_id: "turn-1",
          outcome: "allow_once",
          edit_outcome: "applied",
        },
        "allow_once",
      ),
    ).toMatchObject({ request_id: "request-1", outcome: "applied" });
    expect(
      reviewFromResolution(
        request(),
        { request_id: "request-1", turn_id: "turn-1", outcome: "denied" },
        "deny",
      ),
    ).toMatchObject({ request_id: "request-1", outcome: "denied" });
    expect(
      reviewFromResolution(
        request({ preview: undefined }),
        { request_id: "request-1", turn_id: "turn-1", outcome: "denied" },
        "deny",
      ),
    ).toBeNull();
  });
});

describe("board edit transcript planning", () => {
  it("binds pending and terminal entries by turn and call without duplication", () => {
    const review = {
      request_id: "review-1",
      turn_id: "turn-2",
      participant_id: "participant-1",
      tool_call_id: "call-1",
      preview: preview(),
      resolved_at: "2026-12-28T12:01:00Z",
      outcome: "applied" as const,
    };
    const plan = buildBoardEditPlan(
      [
        assistant("message-1", "call-1", "turn-1"),
        assistant("message-2", "call-1", "turn-2"),
      ],
      [
        { kind: "pending", request: request({ id: "pending-1" }) },
        { kind: "terminal", review },
      ],
    );

    expect(plan.byMessage.get("message-1")?.get("call-1")).toEqual([
      { kind: "pending", request: request({ id: "pending-1" }) },
    ]);
    expect(plan.byMessage.get("message-2")?.get("call-1")).toEqual([
      { kind: "terminal", review },
    ]);
    expect(plan.unplaced).toEqual([]);
  });

  it("matches a call without a turn only when the entry turn is unique", () => {
    const message = assistant("message-1", "call-1");
    const unique = buildBoardEditPlan(
      [message],
      [{ kind: "pending", request: request() }],
    );
    expect(unique.byMessage.get("message-1")?.get("call-1")).toHaveLength(1);

    const ambiguous = buildBoardEditPlan(
      [message],
      [
        { kind: "pending", request: request({ id: "request-1" }) },
        {
          kind: "pending",
          request: request({ id: "request-2", turn_id: "turn-2" }),
        },
      ],
    );
    expect(ambiguous.byMessage.size).toBe(0);
    expect(ambiguous.unplaced).toHaveLength(2);
  });

  it("keeps unmatched and duplicate entries visible once in stable order", () => {
    const terminal = {
      request_id: "review-a",
      turn_id: "turn-9",
      participant_id: "participant-1",
      tool_call_id: "missing-call",
      preview: preview(),
      resolved_at: "2026-12-28T12:00:00Z",
      outcome: "stale" as const,
    };
    const plan = buildBoardEditPlan(
      [assistant("message-1", "call-1", "turn-1")],
      [
        {
          kind: "pending",
          request: request({ id: "pending-b", tool_call_id: "missing-call" }),
        },
        {
          kind: "pending",
          request: request({ id: "pending-a", tool_call_id: "missing-call" }),
        },
        {
          kind: "terminal",
          review: {
            ...terminal,
            request_id: "review-b",
            tool_call_id: "missing-call",
            outcome: "denied",
          },
        },
        {
          kind: "terminal",
          review: { ...terminal, tool_call_id: "missing-call" },
        },
        { kind: "pending", request: request({ id: "pending-matched" }) },
        { kind: "pending", request: request({ id: "pending-matched" }) },
      ],
    );

    expect(plan.byMessage.get("message-1")?.get("call-1")).toHaveLength(1);
    expect(
      plan.unplaced.map((entry) =>
        "review" in entry ? entry.review.request_id : entry.request.id,
      ),
    ).toEqual(["review-a", "review-b", "pending-a", "pending-b"]);
  });
});

const artifact: BoardArtifact = {
  id: "link-1",
  kind: "openspec",
  reference: {
    change: "2026-12-20-add-greeting",
    archived: true,
    artifact: "tasks",
    section: "2",
  },
  created_at: "2026-12-10T12:00:00Z",
  reason: "Use the verification checklist.",
  section_heading: "2. Verify greeting",
  status: "available",
};

const artifactPreview = (
  overrides: Partial<BoardArtifactPreview> = {},
): BoardArtifactPreview => ({
  kind: "board_artifact",
  preview_id: "artifact-preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  agent_id: "agent-1",
  agent_name: "Writer",
  operation: "remove",
  card: { id: "card-1", title: "Write release notes", column_id: "doing" },
  card_revision: 3,
  artifact,
  reason: "Verification is complete.",
  ...overrides,
});

const artifactRequest = (
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest => {
  const item = request({
    id: "artifact-1",
    tool_id: "project_board_detach",
    tool_name: "project_board_detach",
    ...overrides,
  });
  delete item.preview;
  item.artifact_preview = artifactPreview();
  return item;
};

describe("artifact removal validation", () => {
  it("recognizes preview-bearing and canonical detach requests", () => {
    expect(isArtifactApproval(artifactRequest())).toBe(true);
    expect(
      isArtifactApproval(
        request({
          id: "artifact-2",
          tool_id: "project_board_detach",
          tool_name: "project_board_detach",
          preview: undefined,
        }),
      ),
    ).toBe(true);
    expect(isArtifactApproval(request())).toBe(false);
  });

  it("accepts a complete reference and preview", () => {
    expect(parseArtifactReference(artifact)).toEqual(artifact);
    expect(parseArtifactPreview(artifactPreview())).toEqual(artifactPreview());
    expect(
      parseArtifactPreview(artifactPreview({ reason: "Broken target" })),
    ).not.toBeNull();
  });

  it("rejects malformed references and previews", () => {
    expect(
      parseArtifactReference({ ...artifact, reference: { change: "" } }),
    ).toBeNull();
    expect(
      parseArtifactReference({
        ...artifact,
        reference: { ...artifact.reference, archived: "yes" },
      }),
    ).toBeNull();
    expect(
      parseArtifactReference({
        ...artifact,
        reference: { ...artifact.reference, artifact: "notes" },
      }),
    ).toBeNull();
    expect(
      parseArtifactReference({ ...artifact, status: "unknown" }),
    ).toBeNull();
    expect(
      parseArtifactPreview({ ...artifactPreview(), kind: "other" }),
    ).toBeNull();
    expect(
      parseArtifactPreview({ ...artifactPreview(), preview_id: " " }),
    ).toBeNull();
    expect(
      parseArtifactPreview({ ...artifactPreview(), card_revision: 0 }),
    ).toBeNull();
    expect(
      parseArtifactPreview({ ...artifactPreview(), card: { id: "card-1" } }),
    ).toBeNull();
    expect(
      parseArtifactPreview({
        ...artifactPreview(),
        artifact: { ...artifact, id: "" },
      }),
    ).toBeNull();
  });
});

describe("artifact removal outcomes", () => {
  it("uses the artifact outcome before the generic approval outcome", () => {
    const review = artifactReviewFromEvent(
      event({ artifact_outcome: "denied", approval_outcome: "allow_once" }),
      artifactRequest(),
    );
    expect(review?.outcome).toBe("denied");
    expect(
      artifactReviewFromEvent(
        event({ artifact_outcome: "failed" }),
        artifactRequest(),
      )?.outcome,
    ).toBe("failed");
  });

  it("falls back to the approval outcome and ignores incomplete previews", () => {
    expect(
      artifactReviewFromEvent(
        event({ artifact_outcome: undefined }),
        artifactRequest(),
      )?.outcome,
    ).toBe("applied");
    expect(
      artifactReviewFromEvent(
        event({ approval_outcome: "cancelled", artifact_outcome: undefined }),
        artifactRequest(),
      )?.outcome,
    ).toBe("failed");
    const missing = artifactRequest();
    missing.artifact_preview = undefined;
    expect(artifactReviewFromEvent(event(), missing)).toBeNull();
  });

  it("converts answer resolutions using the artifact outcome", () => {
    expect(
      artifactReviewFromResolution(
        artifactRequest(),
        {
          request_id: "artifact-1",
          turn_id: "turn-1",
          outcome: "allow_once",
          artifact_preview: artifactPreview(),
          artifact_outcome: "applied",
        },
        "allow_once",
      )?.outcome,
    ).toBe("applied");
    expect(
      artifactReviewFromResolution(
        artifactRequest(),
        { request_id: "artifact-1", turn_id: "turn-1", outcome: "denied" },
        "deny",
      )?.outcome,
    ).toBe("denied");
  });
});
