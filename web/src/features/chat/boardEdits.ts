import type { components } from "../../api/schema";
import type { Event } from "./turnReducer";

export type BoardEditChange = components["schemas"]["BoardEditChange"];
export type BoardEditOutcome =
  components["schemas"]["BoardEditReview"]["outcome"];
export type BoardEditPreview = components["schemas"]["BoardEditPreview"];
export type BoardEditReview = components["schemas"]["BoardEditReview"];
export type BoardRelationPreview =
  components["schemas"]["BoardRelationPreview"];
export type BoardRelationOutcome = NonNullable<
  components["schemas"]["ToolApprovalResolution"]["relation_outcome"]
>;
export type BoardArtifactPreview =
  components["schemas"]["BoardArtifactPreview"];
export type BoardArtifactOutcome = NonNullable<
  components["schemas"]["ToolApprovalResolution"]["artifact_outcome"]
>;
export type BoardArtifact = components["schemas"]["TaskArtifactReference"];
export type Message = components["schemas"]["Message"];
export type ToolApprovalRequest = components["schemas"]["ToolApprovalRequest"];
export type ToolApprovalResolution =
  components["schemas"]["ToolApprovalResolution"];

const BOARD_EDIT_TOOL = "project_board_update";
const RELATION_TOOLS = ["project_board_link", "project_board_unlink"];
const ARTIFACT_TOOL = "project_board_detach";
const FIELD_ORDER = ["title", "task_type", "description"] as const;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Whether this pending approval is a board edit, including malformed ones. */
export function isBoardEditApproval(request: ToolApprovalRequest): boolean {
  if (Object.hasOwn(request, "preview")) return true;
  return (
    request.tool_name === BOARD_EDIT_TOOL ||
    request.tool_id === BOARD_EDIT_TOOL ||
    request.tool_id.includes(BOARD_EDIT_TOOL)
  );
}

/** Whether this pending approval is a protected relation change. */
export function isRelationApproval(request: ToolApprovalRequest): boolean {
  if (Object.hasOwn(request, "relation_preview")) return true;
  return RELATION_TOOLS.some(
    (tool) => request.tool_name === tool || request.tool_id.includes(tool),
  );
}

/** Whether this pending approval is a protected artifact removal. */
export function isArtifactApproval(request: ToolApprovalRequest): boolean {
  if (Object.hasOwn(request, "artifact_preview")) return true;
  return (
    request.tool_name === ARTIFACT_TOOL ||
    request.tool_id === ARTIFACT_TOOL ||
    request.tool_id.includes(ARTIFACT_TOOL)
  );
}

const ARTIFACTS = ["proposal", "design", "tasks", "specs"];

/** Validate one stored OpenSpec reference entry before displaying it. */
export function parseArtifactReference(value: unknown): BoardArtifact | null {
  if (!isRecord(value)) return null;
  if (typeof value.id !== "string" || !value.id.trim()) return null;
  if (value.kind !== "openspec") return null;
  if (typeof value.created_at !== "string" || !value.created_at.trim())
    return null;
  if (
    !["available", "unavailable", "ambiguous"].includes(value.status as string)
  )
    return null;
  const reference = value.reference;
  if (
    !isRecord(reference) ||
    typeof reference.change !== "string" ||
    !reference.change.trim() ||
    typeof reference.archived !== "boolean"
  )
    return null;
  if (
    reference.artifact !== undefined &&
    !ARTIFACTS.includes(reference.artifact as string)
  )
    return null;
  for (const key of ["capability", "section"] as const) {
    const field = reference[key];
    if (field !== undefined && (typeof field !== "string" || !field.trim()))
      return null;
  }
  for (const key of [
    "change_created",
    "reason",
    "origin_session_id",
    "origin_message_id",
    "section_heading",
  ]) {
    if (value[key] !== undefined && typeof value[key] !== "string") return null;
  }
  return value as BoardArtifact;
}

/**
 * Validate the server-prepared artifact removal comparison before any
 * decision control uses it. All values are literal display data.
 */
export function parseArtifactPreview(
  value: unknown,
): BoardArtifactPreview | null {
  if (!isRecord(value) || value.kind !== "board_artifact") return null;
  for (const key of [
    "preview_id",
    "project_id",
    "project_name",
    "agent_id",
    "agent_name",
    "reason",
  ]) {
    if (typeof value[key] !== "string" || !(value[key] as string).trim())
      return null;
  }
  if (value.operation !== "remove") return null;
  if (
    typeof value.card_revision !== "number" ||
    !Number.isInteger(value.card_revision) ||
    value.card_revision < 1
  )
    return null;
  const card = value.card;
  if (
    !isRecord(card) ||
    typeof card.id !== "string" ||
    typeof card.title !== "string" ||
    typeof card.column_id !== "string"
  )
    return null;
  if (!parseArtifactReference(value.artifact)) return null;
  return value as BoardArtifactPreview;
}

/**
 * Validate the server-prepared relation comparison before any decision
 * control uses it. All values are literal display data.
 */
export function parseRelationPreview(
  value: unknown,
): BoardRelationPreview | null {
  if (!isRecord(value) || value.kind !== "board_relation") return null;
  for (const key of [
    "preview_id",
    "project_id",
    "project_name",
    "agent_id",
    "agent_name",
    "reason",
  ]) {
    if (typeof value[key] !== "string" || !(value[key] as string).trim())
      return null;
  }
  if (value.operation !== "add" && value.operation !== "remove") return null;
  if (
    !["derived_from", "depends_on", "related_to"].includes(
      value.relation_kind as string,
    )
  )
    return null;
  if (
    ![
      "derived_from",
      "produced",
      "related_to",
      "depends_on",
      "blocks",
    ].includes(value.direction as string)
  )
    return null;
  if (
    !["none", "adds_prerequisite", "removes_prerequisite"].includes(
      value.blocking_effect as string,
    )
  )
    return null;
  for (const key of ["subject", "object"] as const) {
    const reference = value[key];
    if (
      !isRecord(reference) ||
      typeof reference.id !== "string" ||
      typeof reference.title !== "string" ||
      typeof reference.column_id !== "string"
    )
      return null;
  }
  for (const key of ["subject_revision", "object_revision"]) {
    const revision = value[key];
    if (
      typeof revision !== "number" ||
      !Number.isInteger(revision) ||
      revision < 1
    )
      return null;
  }
  return value as BoardRelationPreview;
}

export interface RelationReview {
  request_id: string;
  turn_id: string;
  participant_id: string;
  tool_call_id: string;
  preview: BoardRelationPreview;
  outcome: BoardRelationOutcome | "failed";
  resolved_at: string;
}

export interface ArtifactReview {
  request_id: string;
  turn_id: string;
  participant_id: string;
  tool_call_id: string;
  preview: BoardArtifactPreview;
  outcome: "applied" | "denied" | "failed";
  resolved_at: string;
}

export function relationReviewFromEvent(
  event: Event,
  request: ToolApprovalRequest,
): RelationReview | null {
  const preview = parseRelationPreview(request.relation_preview);
  let outcome: RelationReview["outcome"] | undefined;
  const relationOutcome = event.relation_outcome;
  if (relationOutcome === "applied" || relationOutcome === "denied")
    outcome = relationOutcome;
  else if (relationOutcome) outcome = "failed";
  if (outcome === undefined) {
    if (event.approval_outcome === "allow_once") outcome = "applied";
    else if (event.approval_outcome === "denied") outcome = "denied";
    else if (event.approval_outcome) outcome = "failed";
  }
  if (!preview || !outcome) return null;
  return {
    request_id: request.id,
    turn_id: request.turn_id,
    participant_id: request.participant_id,
    tool_call_id: request.tool_call_id,
    preview,
    outcome,
    resolved_at: new Date().toISOString(),
  };
}

export function relationReviewFromResolution(
  request: ToolApprovalRequest,
  resolution: ToolApprovalResolution,
  decision: "allow_once" | "allow_in_session" | "deny",
): RelationReview | null {
  const preview = parseRelationPreview(request.relation_preview);
  const outcome =
    resolution.relation_outcome ?? (decision === "deny" ? "denied" : "applied");
  if (!preview) return null;
  return {
    request_id: request.id,
    turn_id: request.turn_id,
    participant_id: request.participant_id,
    tool_call_id: request.tool_call_id,
    preview,
    outcome,
    resolved_at: new Date().toISOString(),
  };
}

export function artifactReviewFromEvent(
  event: Event,
  request: ToolApprovalRequest,
): ArtifactReview | null {
  const preview = parseArtifactPreview(request.artifact_preview);
  let outcome: ArtifactReview["outcome"] | undefined;
  const artifactOutcome = event.artifact_outcome;
  if (artifactOutcome === "applied" || artifactOutcome === "denied")
    outcome = artifactOutcome;
  else if (artifactOutcome) outcome = "failed";
  if (outcome === undefined) {
    if (event.approval_outcome === "allow_once") outcome = "applied";
    else if (event.approval_outcome === "denied") outcome = "denied";
    else if (event.approval_outcome) outcome = "failed";
  }
  if (!preview || !outcome) return null;
  return {
    request_id: request.id,
    turn_id: request.turn_id,
    participant_id: request.participant_id,
    tool_call_id: request.tool_call_id,
    preview,
    outcome,
    resolved_at: new Date().toISOString(),
  };
}

export function artifactReviewFromResolution(
  request: ToolApprovalRequest,
  resolution: ToolApprovalResolution,
  decision: "allow_once" | "allow_in_session" | "deny",
): ArtifactReview | null {
  const preview = parseArtifactPreview(request.artifact_preview);
  const outcome =
    resolution.artifact_outcome ?? (decision === "deny" ? "denied" : "applied");
  if (!preview) return null;
  return {
    request_id: request.id,
    turn_id: request.turn_id,
    participant_id: request.participant_id,
    tool_call_id: request.tool_call_id,
    preview,
    outcome,
    resolved_at: new Date().toISOString(),
  };
}

/**
 * Validate the server-provided comparison before any decision control uses it.
 *
 * An incomplete or unknown preview is never treated as an ordinary approval.
 * Messages and field boundaries are literal display data, so only shape and
 * identity are checked here.
 */
export function parseBoardEditPreview(value: unknown): BoardEditPreview | null {
  if (!isRecord(value) || value.kind !== "board_card_edit") return null;
  for (const key of [
    "preview_id",
    "project_id",
    "project_name",
    "card_id",
    "card_title",
    "reason",
  ]) {
    if (typeof value[key] !== "string") return null;
  }
  if (!(value.preview_id as string).trim()) return null;
  if (!(value.project_id as string).trim()) return null;
  if (!(value.card_id as string).trim()) return null;
  if (!(value.reason as string).trim()) return null;
  if (
    typeof value.revision !== "number" ||
    !Number.isInteger(value.revision) ||
    value.revision < 1
  )
    return null;
  if (!Array.isArray(value.changes) || value.changes.length === 0) return null;
  const seen = new Set<string>();
  for (const change of value.changes) {
    if (!isRecord(change) || typeof change.field !== "string") return null;
    if (!FIELD_ORDER.includes(change.field as (typeof FIELD_ORDER)[number]))
      return null;
    if (seen.has(change.field)) return null;
    seen.add(change.field);
    if (!(change.before === null || typeof change.before === "string"))
      return null;
    if (!(change.after === null || typeof change.after === "string"))
      return null;
    if (typeof change.diff !== "string") return null;
  }
  return value as BoardEditPreview;
}

function outcomeFromApproval(
  outcome: components["schemas"]["Event"]["approval_outcome"],
): BoardEditOutcome | null {
  switch (outcome) {
    case "allow_once":
      return "applied";
    case "denied":
      return "denied";
    case "cancelled":
      return "cancelled";
    case "failed":
      return "failed";
    case "expired":
      return "expired";
    default:
      return null;
  }
}

export function reviewFromEvent(
  event: Event,
  request: ToolApprovalRequest,
): BoardEditReview | null {
  const preview = parseBoardEditPreview(request.preview);
  const outcome =
    event.edit_outcome ?? outcomeFromApproval(event.approval_outcome);
  if (!preview || !outcome) return null;
  return {
    request_id: request.id,
    turn_id: request.turn_id,
    participant_id: request.participant_id,
    tool_call_id: request.tool_call_id,
    preview,
    resolved_at: new Date().toISOString(),
    outcome,
  };
}

export function reviewFromResolution(
  request: ToolApprovalRequest,
  resolution: ToolApprovalResolution,
  decision: "allow_once" | "allow_in_session" | "deny",
): BoardEditReview | null {
  const preview = parseBoardEditPreview(request.preview);
  const outcome =
    resolution.edit_outcome ?? (decision === "deny" ? "denied" : "applied");
  if (!preview) return null;
  return {
    request_id: request.id,
    turn_id: request.turn_id,
    participant_id: request.participant_id,
    tool_call_id: request.tool_call_id,
    preview,
    resolved_at: new Date().toISOString(),
    outcome,
  };
}

export type BoardEditEntry =
  | { kind: "pending"; request: ToolApprovalRequest }
  | { kind: "terminal"; review: BoardEditReview }
  | { kind: "relation-pending"; request: ToolApprovalRequest }
  | { kind: "relation-terminal"; review: RelationReview }
  | { kind: "artifact-pending"; request: ToolApprovalRequest }
  | { kind: "artifact-terminal"; review: ArtifactReview };

export interface BoardEditPlan {
  /** Entries positioned at a specific assistant message and tool call id. */
  byMessage: Map<string, Map<string, BoardEditEntry[]>>;
  /** Reviews whose call cannot be identified in the loaded transcript. */
  unplaced: BoardEditEntry[];
}

function entryIdentity(entry: BoardEditEntry): string {
  switch (entry.kind) {
    case "pending":
      return `pending:${entry.request.id}`;
    case "terminal":
      return `terminal:${entry.review.request_id}`;
    case "relation-pending":
      return `relation-pending:${entry.request.id}`;
    case "relation-terminal":
      return `relation-terminal:${entry.review.request_id}`;
    case "artifact-pending":
      return `artifact-pending:${entry.request.id}`;
    case "artifact-terminal":
      return `artifact-terminal:${entry.review.request_id}`;
  }
}

function isPending(
  entry: BoardEditEntry,
): entry is Extract<BoardEditEntry, { request: ToolApprovalRequest }> {
  return (
    entry.kind === "pending" ||
    entry.kind === "relation-pending" ||
    entry.kind === "artifact-pending"
  );
}

function entryTurnId(entry: BoardEditEntry): string {
  return isPending(entry) ? entry.request.turn_id : entry.review.turn_id;
}

function entryCallId(entry: BoardEditEntry): string {
  return isPending(entry)
    ? entry.request.tool_call_id
    : entry.review.tool_call_id;
}

function entryOrder(entry: BoardEditEntry): [string, string] {
  if (isPending(entry)) return ["1", entry.request.id];
  return ["0", `${entry.review.resolved_at}\u0000${entry.review.request_id}`];
}

/**
 * Bind board edit cards to their assistant tool calls in transcript order.
 *
 * The pair (turn id, tool call id) is the identity. A call that appears in a
 * message without a turn id is matched only when exactly one entry claims it.
 * Unmatched reviews remain visible at a stable position instead of vanishing.
 */
export function buildBoardEditPlan(
  messages: Message[],
  entries: BoardEditEntry[],
): BoardEditPlan {
  const byMessage = new Map<string, Map<string, BoardEditEntry[]>>();
  const used = new Set<string>();
  const uniqueEntries = new Map<string, BoardEditEntry>();
  for (const entry of entries) {
    const identity = entryIdentity(entry);
    if (!uniqueEntries.has(identity)) uniqueEntries.set(identity, entry);
  }
  const entriesByCall = new Map<string, BoardEditEntry[]>();
  for (const entry of uniqueEntries.values()) {
    const callId = entryCallId(entry);
    const list = entriesByCall.get(callId);
    if (list) list.push(entry);
    else entriesByCall.set(callId, [entry]);
  }
  for (const message of messages) {
    if (message.role !== "assistant" || !message.tool_calls) continue;
    for (const call of message.tool_calls) {
      const candidates = entriesByCall.get(call.id) ?? [];
      let matched: BoardEditEntry[] = [];
      if (message.turn_id) {
        matched = candidates.filter(
          (entry) => entryTurnId(entry) === message.turn_id,
        );
      } else {
        const turns = new Set(candidates.map(entryTurnId));
        if (turns.size === 1) matched = candidates;
      }
      const available = matched.filter(
        (entry) => !used.has(entryIdentity(entry)),
      );
      if (available.length === 0) continue;
      const slot =
        byMessage.get(message.id) ?? new Map<string, BoardEditEntry[]>();
      slot.set(call.id, available);
      byMessage.set(message.id, slot);
      for (const entry of available) used.add(entryIdentity(entry));
    }
  }
  const unplaced = [...uniqueEntries.values()]
    .filter((entry) => !used.has(entryIdentity(entry)))
    .sort((left, right) => {
      const [kindLeft, keyLeft] = entryOrder(left);
      const [kindRight, keyRight] = entryOrder(right);
      return kindLeft === kindRight
        ? keyLeft.localeCompare(keyRight)
        : kindLeft.localeCompare(kindRight);
    });
  return { byMessage, unplaced };
}
