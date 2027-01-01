// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { text as ui } from "../../strings";
import {
  BoardArtifactHistoryCard,
  BoardArtifactPendingCard,
  BoardEditHistoryCard,
  BoardEditPendingCard,
  BoardRelationHistoryCard,
  BoardRelationPendingCard,
} from "./BoardEditReview";
import type {
  ArtifactReview,
  BoardArtifact,
  BoardArtifactPreview,
  BoardEditPreview,
  BoardEditReview,
  BoardRelationPreview,
  RelationReview,
  ToolApprovalRequest,
} from "./boardEdits";

afterEach(() => {
  cleanup();
});

const diff = [
  "--- before/description",
  "+++ after/description",
  "@@ -1,2 +1,3 @@",
  "-Old <script>alert(1)</script> line",
  "+New literal <b>bold</b> line with a very long tail https://example.test/path",
  " unchanged context",
  "+Added final line",
  "",
].join("\n");

const preview: BoardEditPreview = {
  kind: "board_card_edit",
  preview_id: "preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  card_id: "card-1",
  card_title: "Write release notes",
  revision: 3,
  reason: "Agreed after review.",
  changes: [
    {
      field: "title",
      before: "Old title",
      after: "New title",
      diff: "--- before/title\n+++ after/title\n@@ -1 +1 @@\n-Old title\n+New title\n",
    },
    { field: "description", before: "Old", after: "New", diff },
  ],
};

const request = (
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest => ({
  id: "request-1",
  turn_id: "turn-1",
  participant_id: "participant-1",
  tool_call_id: "call-1",
  tool_id: "project_board_update",
  tool_name: "project_board_update",
  eligible_for_reuse: true,
  preview,
  status: "pending",
  ...overrides,
});

describe("pending board edit review", () => {
  it("renders metadata, literal diffs and the explicit action order", () => {
    const onDecide = vi.fn();
    render(
      <BoardEditPendingCard
        request={request()}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );

    const form = screen.getByRole("form", { name: ui.boardEditReviewLabel });
    expect(screen.getByText("Board edit requested by Writer")).toBeTruthy();
    expect(screen.getByText("Release plan")).toBeTruthy();
    expect(screen.getByText("Write release notes")).toBeTruthy();
    expect(screen.getByText("Agreed after review.")).toBeTruthy();
    expect(
      screen.getByRole("heading", { level: 4, name: "Title" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("heading", { level: 4, name: "Description" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("group", { name: "Description changes" }),
    ).toBeTruthy();

    expect(form.querySelector("script")).toBeNull();
    expect(form.querySelector("b")).toBeNull();
    const description = screen.getByRole("group", {
      name: "Description changes",
    });
    expect(description.textContent).toContain(
      "+New literal <b>bold</b> line with a very long tail https://example.test/path",
    );
    const lines = description.querySelectorAll(".board-edit-diff-line");
    expect(lines).toHaveLength(7);
    expect(lines[0]).toHaveClass("board-edit-diff-header");
    expect(lines[2]).toHaveClass("board-edit-diff-hunk");
    expect(lines[3]).toHaveClass("board-edit-diff-removal");
    expect(lines[4]).toHaveClass("board-edit-diff-addition");
    expect(lines[5]).toHaveClass("board-edit-diff-context");
    expect(lines[6]).toHaveClass("board-edit-diff-addition");

    const apply = screen.getByRole("button", {
      name: ui.applyBoardEdit,
    });
    const reject = screen.getByRole("button", { name: ui.rejectBoardEdit });
    expect(apply).toHaveClass("btn-primary");
    expect(reject).not.toHaveClass("btn-primary");
    expect(
      apply.compareDocumentPosition(reject) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: /Allow/ }),
    ).not.toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(2);
    expect(onDecide).not.toHaveBeenCalled();
  });

  it("matches keyboard order and submits only explicit actions", async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn();
    render(
      <BoardEditPendingCard
        request={request()}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );
    const apply = screen.getByRole("button", { name: ui.applyBoardEdit });
    const reject = screen.getByRole("button", { name: ui.rejectBoardEdit });

    apply.focus();
    await user.keyboard("{Tab}");
    expect(reject).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(onDecide).toHaveBeenCalledExactlyOnceWith("deny");
    expect(onDecide).not.toHaveBeenCalledWith("allow_once");

    onDecide.mockClear();
    apply.focus();
    await user.keyboard("{Enter}");
    expect(onDecide).toHaveBeenCalledExactlyOnceWith("allow_once");
  });

  it("prevents duplicate submissions while a decision is in flight", async () => {
    const user = userEvent.setup();
    let release: () => void = () => {};
    const onDecide = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          release = resolve;
        }),
    );
    render(
      <BoardEditPendingCard
        request={request()}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );
    const apply = screen.getByRole("button", { name: ui.applyBoardEdit });
    const reject = screen.getByRole("button", { name: ui.rejectBoardEdit });
    await user.click(apply);
    expect(apply).toBeDisabled();
    expect(reject).toBeDisabled();
    (apply as HTMLButtonElement).click();
    (reject as HTMLButtonElement).click();
    expect(onDecide).toHaveBeenCalledTimes(1);
    release();
    await waitFor(() => expect(apply).toBeEnabled());
  });

  it("keeps the server error visible next to the decision controls", () => {
    render(
      <BoardEditPendingCard
        request={request()}
        participantLabel="Writer"
        error={ui.boardEditSubmitFailed}
        onDecide={() => {}}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      ui.boardEditSubmitFailed,
    );
  });

  it.each([
    ["missing", request({ preview: undefined })],
    [
      "malformed",
      request({
        preview: {
          ...preview,
          changes: [{ ...preview.changes[0], diff: undefined }],
        } as never,
      }),
    ],
    ["blank reason", request({ preview: { ...preview, reason: " " } })],
  ])("never offers acceptance for a %s preview", async (_name, incomplete) => {
    const user = userEvent.setup();
    const onDecide = vi.fn();
    render(
      <BoardEditPendingCard
        request={incomplete}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText(ui.boardEditPreviewUnavailable)).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: ui.applyBoardEdit }),
    ).toBeNull();
    expect(screen.queryByRole("button", { name: /Allow/ })).toBeNull();
    const reject = screen.getByRole("button", { name: ui.rejectBoardEdit });
    await user.click(reject);
    expect(onDecide).toHaveBeenCalledExactlyOnceWith("deny");
  });
});

describe("board edit history review", () => {
  const review = (
    overrides: Partial<BoardEditReview> = {},
  ): BoardEditReview => ({
    request_id: "request-1",
    turn_id: "turn-1",
    participant_id: "participant-1",
    tool_call_id: "call-1",
    preview,
    resolved_at: "2026-12-28T12:00:00Z",
    outcome: "applied",
    ...overrides,
  });

  it("keeps the comparison and labelled outcome read-only", () => {
    render(
      <BoardEditHistoryCard review={review()} participantLabel="Writer" />,
    );
    const card = screen.getByRole("region", {
      name: ui.boardEditReviewLabel,
    });
    expect(card).toHaveTextContent("Board edit requested by Writer");
    expect(card).toHaveTextContent(ui.boardEditOutcomeApplied);
    expect(card).toHaveTextContent("Release plan");
    expect(card).toHaveTextContent("Write release notes");
    expect(card).toHaveTextContent("Agreed after review.");
    expect(card).toHaveTextContent("+New literal <b>bold</b> line");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("labels denial and every terminal outcome explicitly", () => {
    expect(ui.boardEditOutcomeDenied).toBe("Rejected");
    expect(ui.boardEditOutcomeStale).toBe("Card changed — stale");
    expect(ui.boardEditOutcomeCancelled).toBe("Cancelled");
    expect(ui.boardEditOutcomeFailed).toBe("Failed");
    expect(ui.boardEditOutcomeExpired).toBe("Expired");
  });

  it.each([
    ["denied", ui.boardEditOutcomeDenied],
    ["cancelled", ui.boardEditOutcomeCancelled],
    ["failed", ui.boardEditOutcomeFailed],
    ["expired", ui.boardEditOutcomeExpired],
  ] as const)("shows the %s outcome", (outcome, label) => {
    render(
      <BoardEditHistoryCard
        review={review({ outcome })}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(label)).toBeTruthy();
    expect(screen.queryByText(ui.boardEditStale)).toBeNull();
  });

  it("explains a stale outcome and requires a new proposal", () => {
    render(
      <BoardEditHistoryCard
        review={review({ outcome: "stale" })}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(ui.boardEditOutcomeStale)).toBeTruthy();
    expect(screen.getByText(ui.boardEditStale)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("keeps the outcome visible when the historical preview is unavailable", () => {
    render(
      <BoardEditHistoryCard
        review={review({
          outcome: "denied",
          preview: { ...preview, changes: [] },
        })}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(ui.boardEditOutcomeDenied)).toBeTruthy();
    expect(screen.getByText(ui.boardEditPreviewUnavailable)).toBeTruthy();
  });
});

const relationPreview: BoardRelationPreview = {
  kind: "board_relation",
  preview_id: "relation-preview-1",
  project_id: "project-1",
  project_name: "Release plan",
  agent_id: "agent-1",
  agent_name: "Writer",
  operation: "add",
  subject: { id: "card-a", title: "Dependent", column_id: "backlog" },
  object: { id: "card-b", title: "Prerequisite", column_id: "doing" },
  subject_revision: 2,
  object_revision: 1,
  relation_kind: "depends_on",
  direction: "depends_on",
  reason: "Needed for the plan.",
  blocking_effect: "adds_prerequisite",
};

const relationRequest = (
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest => ({
  id: "relation-1",
  turn_id: "turn-1",
  participant_id: "participant-1",
  tool_call_id: "call-1",
  tool_id: "project_board_link",
  tool_name: "project_board_link",
  eligible_for_reuse: false,
  relation_preview: relationPreview,
  status: "pending",
  ...overrides,
});

const relationReview = (
  overrides: Partial<RelationReview> = {},
): RelationReview => ({
  request_id: "relation-1",
  turn_id: "turn-1",
  participant_id: "participant-1",
  tool_call_id: "call-1",
  preview: relationPreview,
  outcome: "applied",
  resolved_at: "2026-12-30T12:00:00Z",
  ...overrides,
});

describe("relation review", () => {
  it("shows named endpoints and keeps approval first and cancellation last", async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn();
    render(
      <BoardRelationPendingCard
        request={relationRequest()}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );

    expect(
      screen.getByText("Relation change requested by Writer"),
    ).toBeTruthy();
    expect(screen.getByText("Release plan")).toBeTruthy();
    expect(screen.getByText("Dependent")).toBeTruthy();
    expect(screen.getByText("Prerequisite")).toBeTruthy();
    expect(screen.getByText("Needed for the plan.")).toBeTruthy();
    expect(
      screen.getByText(ui.boardRelationEffect.adds_prerequisite),
    ).toBeTruthy();
    expect(
      screen.getAllByRole("button").map((button) => button.textContent),
    ).toEqual([ui.boardRelationApprove, ui.boardRelationCancel]);

    await user.click(
      screen.getByRole("button", { name: ui.boardRelationCancel }),
    );
    expect(onDecide).toHaveBeenCalledWith("deny");
    await user.click(
      screen.getByRole("button", { name: ui.boardRelationApprove }),
    );
    expect(onDecide).toHaveBeenCalledWith("allow_once");
  });

  it("disables duplicate decisions and refuses approval of a malformed preview", () => {
    render(
      <BoardRelationPendingCard
        request={relationRequest()}
        participantLabel="Writer"
        busy
        onDecide={() => {}}
      />,
    );
    for (const button of screen.getAllByRole("button"))
      expect(button).toBeDisabled();
    cleanup();

    const malformed = relationRequest();
    malformed.relation_preview = {
      ...relationPreview,
      object: { id: "card-b" },
    } as BoardRelationPreview;
    render(
      <BoardRelationPendingCard
        request={malformed}
        participantLabel="Writer"
        onDecide={() => {}}
      />,
    );
    expect(screen.getByText(ui.boardRelationPreviewUnavailable)).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: ui.boardRelationApprove }),
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: ui.boardRelationCancel }),
    ).toBeEnabled();
  });

  it("records applied and denied outcomes after reconnect", () => {
    const { rerender } = render(
      <BoardRelationHistoryCard
        review={relationReview()}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(ui.boardRelationOutcomeApplied)).toBeTruthy();
    expect(screen.getByText("Dependent")).toBeTruthy();
    rerender(
      <BoardRelationHistoryCard
        review={relationReview({ outcome: "denied" })}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(ui.boardRelationOutcomeDenied)).toBeTruthy();
  });

  it("keeps ordinary edit review rendering unchanged", () => {
    render(
      <BoardEditPendingCard
        request={request()}
        participantLabel="Writer"
        onDecide={() => {}}
      />,
    );
    expect(
      screen.getByRole("form", { name: ui.boardEditReviewLabel }),
    ).toBeTruthy();
    expect(
      screen.queryByRole("form", { name: ui.boardRelationPreviewLabel }),
    ).toBeNull();
  });
});

const artifactReference: BoardArtifact = {
  id: "link-1",
  kind: "openspec",
  reference: {
    change: "2026-12-20-add-greeting",
    archived: true,
    artifact: "tasks",
    section: "2",
  },
  created_at: "2026-12-10T12:00:00Z",
  change_created: "2026-12-09",
  reason: "Use the verification checklist.",
  section_heading: "2. Verify greeting",
  status: "available",
};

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
  artifact: artifactReference,
  reason: "Verification is complete.",
};

const artifactRequest = (
  overrides: Partial<ToolApprovalRequest> = {},
): ToolApprovalRequest => ({
  id: "artifact-1",
  turn_id: "turn-1",
  participant_id: "participant-1",
  tool_call_id: "call-1",
  tool_id: "project_board_detach",
  tool_name: "project_board_detach",
  eligible_for_reuse: false,
  artifact_preview: artifactPreview,
  status: "pending",
  ...overrides,
});

const artifactReview = (
  overrides: Partial<ArtifactReview> = {},
): ArtifactReview => ({
  request_id: "artifact-1",
  turn_id: "turn-1",
  participant_id: "participant-1",
  tool_call_id: "call-1",
  preview: artifactPreview,
  outcome: "applied",
  resolved_at: "2026-12-30T12:00:00Z",
  ...overrides,
});

describe("artifact removal review", () => {
  it("shows the exact displayed target and keeps approval first and cancellation last", async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn();
    render(
      <BoardArtifactPendingCard
        request={artifactRequest()}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );

    expect(
      screen.getByText("Artifact removal requested by Writer"),
    ).toBeTruthy();
    expect(screen.getByText("Release plan")).toBeTruthy();
    expect(screen.getByText("Write release notes")).toBeTruthy();
    expect(screen.getByText("link-1")).toBeTruthy();
    expect(screen.getByText("Verification is complete.")).toBeTruthy();
    expect(screen.getByText("Use the verification checklist.")).toBeTruthy();
    expect(screen.getByText(/Tasks · 2\. Verify greeting/)).toBeTruthy();
    expect(
      screen.getAllByRole("button").map((button) => button.textContent),
    ).toEqual([ui.boardArtifactApprove, ui.boardArtifactCancel]);

    await user.click(
      screen.getByRole("button", { name: ui.boardArtifactCancel }),
    );
    expect(onDecide).toHaveBeenCalledWith("deny");
    await user.click(
      screen.getByRole("button", { name: ui.boardArtifactApprove }),
    );
    expect(onDecide).toHaveBeenCalledWith("allow_once");
  });

  it("still allows removing a broken input by its stored identity", async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn();
    render(
      <BoardArtifactPendingCard
        request={artifactRequest({
          artifact_preview: {
            ...artifactPreview,
            artifact: { ...artifactReference, status: "unavailable" },
          },
        })}
        participantLabel="Writer"
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText(ui.boardArtifactStatusUnavailable)).toBeTruthy();
    await user.click(
      screen.getByRole("button", { name: ui.boardArtifactApprove }),
    );
    expect(onDecide).toHaveBeenCalledWith("allow_once");
  });

  it("refuses both decisions when the preview is malformed", () => {
    render(
      <BoardArtifactPendingCard
        request={artifactRequest({
          artifact_preview: {
            ...artifactPreview,
            artifact: { ...artifactReference, id: "" },
          } as BoardArtifactPreview,
        })}
        participantLabel="Writer"
        onDecide={() => {}}
      />,
    );
    expect(screen.getByText(ui.boardArtifactPreviewUnavailable)).toBeTruthy();
    for (const button of screen.getAllByRole("button"))
      expect(button).toBeDisabled();
  });

  it("records applied and denied outcomes after reconnect", () => {
    const { rerender } = render(
      <BoardArtifactHistoryCard
        review={artifactReview()}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(ui.boardArtifactOutcomeApplied)).toBeTruthy();
    expect(screen.getByText(/Tasks · 2\. Verify greeting/)).toBeTruthy();
    rerender(
      <BoardArtifactHistoryCard
        review={artifactReview({ outcome: "denied" })}
        participantLabel="Writer"
      />,
    );
    expect(screen.getByText(ui.boardArtifactOutcomeDenied)).toBeTruthy();
  });
});
