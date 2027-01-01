import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowDownToLine,
  Bot,
  Check,
  CheckCheck,
  ChevronRight,
  Copy,
  FileText,
  Lightbulb,
  PanelRight,
  Wrench,
  X,
} from "lucide-react";
import {
  Fragment,
  forwardRef,
  type ReactNode,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { streamTurn } from "../../api/stream";
import { Page } from "../../app/Page";
import {
  type OpenSpecArtifact,
  type OpenSpecSelection,
  pushRoute,
  replaceRoute,
  routeHref,
} from "../../app/routes";
import { ActionButton, FormActions } from "../../components/actions";
import { MarkdownText } from "../../components/MarkdownText";
import {
  ConfirmDialog,
  Menu,
  Tooltip,
  TooltipProvider,
} from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { ToolResultContent } from "../../components/ToolResultContent";
import { Button, IconButton, StatusDot } from "../../components/ui";
import { orderCatalog } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import {
  changePlanScope,
  supportsChangePlanReview,
  useChangePlanApi,
  usePendingChangePlans,
} from "../changePlans/queries";
import { SessionChangePlans } from "../changePlans/SessionChangePlans";
import type { ConnectionInfo } from "../connection/Connection";
import { SessionPanel } from "../panel/SessionPanel";
import {
  availablePanelTabs,
  type PanelTab,
  panelTabAvailable,
} from "../panel/tabs";
import { useSessionPanelEvents } from "../panel/useSessionPanelEvents";
import { DebateProgress } from "../projects/DebateProgress";
import { ReviewProgress } from "../projects/ReviewProgress";
import { ScenarioResult } from "../projects/ScenarioResult";
import { LinkedTaskLinks } from "../projects/TaskLinks";
import {
  type TaskChatTurn,
  useBoardCardOwner,
} from "../projects/useProjectBoard";
import { projectWorkspaceId, useProject } from "../projects/useProjects";
import {
  formatLastActivity,
  formatMessageCount,
} from "../sessions/sessionFormat";
import {
  BoardArtifactHistoryCard,
  BoardArtifactPendingCard,
  BoardEditHistoryCard,
  BoardEditPendingCard,
  BoardRelationHistoryCard,
  BoardRelationPendingCard,
} from "./BoardEditReview";
import {
  type BoardEditEntry,
  buildBoardEditPlan,
  isArtifactApproval,
  isBoardEditApproval,
  isRelationApproval,
} from "./boardEdits";
import { ChatStopButton, ChatSubmissionActions } from "./ChatActions";
import { isSlashCommand, useCommandPicker } from "./CommandPicker";
import {
  compareAdmissionTime,
  SystemCommandRow,
  type SystemInvocation,
  TemplateCommandContent,
  type TemplateProvenance,
} from "./CommandTranscript";
import { QuestionFormCard, QuestionHistoryCard } from "./QuestionCard";
import { buildQuestionPlan, type MessageQuestions } from "./questionPlan";
import {
  type Event,
  emptyTurn,
  reduceTurn,
  type TurnState,
} from "./turnReducer";
import { useSessionCommands } from "./useSessionCommands";
import { useToolApprovals } from "./useToolApprovals";
import { useTranscriptScroll } from "./useTranscriptScroll";
import { useUserInput } from "./useUserInput";

type Message = components["schemas"]["Message"];
type Author = components["schemas"]["Author"];
type BackendFailure = components["schemas"]["SessionBackendError"];
type Turn = components["schemas"]["Turn"];
type BranchInput = components["schemas"]["SessionBranchInput"];
type BranchDraft =
  | Pick<Extract<BranchInput, { kind: "text" }>, "kind" | "text">
  | Pick<
      Extract<BranchInput, { kind: "answer" }>,
      "kind" | "turn_id" | "request_id" | "answer"
    >;

/**
 * The local viewer's identity. The server owns author assignment, so this only
 * fills the optimistic placeholder shown until the real message arrives.
 */
const VIEWER: Author = { kind: "human", id: "local-human" };

function authorsEqual(a?: Author, b?: Author): boolean {
  return Boolean(a && b && a.kind === b.kind && a.id === b.id);
}

function safeBackendFailure(turn: Turn): BackendFailure | undefined {
  if (turn.reason !== "backend_error") return undefined;
  const details: Record<string, string> = {
    unavailable: "The inference backend is unavailable.",
    timeout: "The inference backend request timed out.",
    model_required: "The selected inference backend requires a model.",
    model_not_found: "The selected model was not found.",
    rejected: "The inference backend rejected the request.",
    server_error: "The inference backend could not complete the request.",
    bad_response: "The inference backend returned an invalid response.",
    load_failed: "The inference backend could not load the model.",
    context_length_exceeded: "The request exceeded the model context limit.",
    rate_limited: "The inference backend rate limit was reached.",
    refused: "The inference backend refused the request.",
    unsupported_language:
      "The inference backend does not support this request.",
  };
  return {
    turn_id: turn.id,
    reason: "backend_error",
    detail:
      (turn.error_kind && details[turn.error_kind]) ||
      "The inference backend could not complete the request.",
    finished_at: turn.finished_at ?? null,
    after_message_id: turn.user_message_id ?? null,
    ...(turn.participant_id ? { participant_id: turn.participant_id } : {}),
    ...(turn.error_kind ? { error_kind: turn.error_kind } : {}),
    ...(turn.source ? { source: turn.source } : {}),
  };
}

function BackendErrorRow({
  failure,
  unknownPosition = false,
  participantLabel,
}: {
  failure: BackendFailure;
  unknownPosition?: boolean;
  participantLabel?: string;
}) {
  return (
    <p className="backend-error-row" role="alert">
      <strong>{ui.backendError}:</strong>{" "}
      {participantLabel ? `${participantLabel}: ` : ""}
      {failure.detail}
      {unknownPosition && (
        <span className="backend-error-position">
          {` ${ui.backendErrorPositionUnknown}`}
          {failure.finished_at && (
            <>
              {" "}
              <time dateTime={failure.finished_at}>
                {new Date(failure.finished_at).toLocaleString()}
              </time>
            </>
          )}
        </span>
      )}
    </p>
  );
}

type ContentBlock =
  | { key: string; kind: "text"; text: string }
  | { key: string; kind: "reasoning"; text: string }
  | { key: string; kind: "unknown"; type: string };

type TranscriptEntry = {
  message: Message;
  standaloneCall?: boolean;
  thinkingActive?: boolean;
  streaming?: boolean;
};

/**
 * Group message content into renderable blocks.
 *
 * Join fragments of each contiguous typed run. Keep authored whitespace for
 * Markdown and literal reasoning, and keep unknown parts as boundaries.
 */
function contentBlocks(
  content: Message["content"],
  suppressReflectionDelimiters = false,
): ContentBlock[] {
  const blocks: ContentBlock[] = [];
  for (const part of content) {
    const reasoningText =
      part.type === "reasoning" && typeof part.text === "string"
        ? part.text.trim()
        : undefined;
    if (
      reasoningText !== undefined &&
      (!reasoningText ||
        (suppressReflectionDelimiters &&
          ["|", ">", "-"].includes(reasoningText)))
    ) {
      continue;
    }
    const last = blocks.at(-1);
    const key = `${part.type}-${blocks.length}`;
    if (
      (part.type === "text" || part.type === "reasoning") &&
      typeof part.text === "string"
    ) {
      if (last?.kind === part.type) last.text += part.text;
      else blocks.push({ key, kind: part.type, text: part.text });
    } else {
      blocks.push({ key, kind: "unknown", type: part.type });
    }
  }
  return blocks;
}

function buildTranscriptTimeline(
  entries: TranscriptEntry[],
  commands: SystemInvocation[],
) {
  const timeline: (
    | { kind: "command"; command: SystemInvocation }
    | ({ kind: "message"; showHeading: boolean } & TranscriptEntry)
  )[] = [];
  let next = 0;
  let lastAuthor: Author | undefined;
  for (const entry of entries) {
    const { message, standaloneCall } = entry;
    while (
      message.created_at &&
      commands[next] &&
      compareAdmissionTime(commands[next].created_at, message.created_at) < 0
    ) {
      timeline.push({ kind: "command", command: commands[next++] });
    }
    const showHeading =
      message.role === "assistant" &&
      !standaloneCall &&
      (!message.author?.id || !authorsEqual(lastAuthor, message.author));
    if (message.role === "assistant" && !standaloneCall)
      lastAuthor = message.author;
    else if (message.role === "user") lastAuthor = undefined;
    timeline.push({ kind: "message", ...entry, showHeading });
  }
  for (const command of commands.slice(next))
    timeline.push({ kind: "command", command });
  return timeline;
}

type DividerLocation = { row: number; afterCall?: string };

function transcriptBoundaries(
  timeline: ReturnType<typeof buildTranscriptTimeline>,
  questions: Map<string, MessageQuestions>,
) {
  const locations = new Map<string, DividerLocation>();
  const complete: string[] = [];
  let exchange = "";
  let beforeDraft = true;
  function add(key: string, location: DividerLocation, completed: boolean) {
    locations.set(key, location);
    if (beforeDraft && completed) complete.push(key);
  }
  for (const [index, entry] of timeline.entries()) {
    const afterRow = { row: index };
    if (entry.kind === "command") {
      add(
        JSON.stringify(["command", entry.command.invocation_id]),
        afterRow,
        entry.command.status !== "running",
      );
      continue;
    }
    const { message, streaming, standaloneCall } = entry;
    if (streaming) beforeDraft = false;
    if (message.role === "user") exchange = message.id;
    if (message.role === "assistant") {
      for (const call of message.tool_calls ?? []) {
        add(
          JSON.stringify(["call", exchange, call.id]),
          standaloneCall ? afterRow : { row: index, afterCall: call.id },
          !streaming,
        );
      }
    }
    if (message.role === "tool") {
      if (questions.get(message.id)?.hideResult) continue;
      add(
        JSON.stringify(["result", exchange, message.tool_call_id]),
        afterRow,
        true,
      );
    }
    if (!standaloneCall && !streaming)
      add(JSON.stringify(["message", message.id]), afterRow, true);
  }
  return { locations, complete };
}

function buildTranscriptEntries(
  stored: Message[],
  pending: Message | null,
  draft: TurnState | undefined,
  turnId: string,
  waitingForUser: boolean,
): TranscriptEntry[] {
  const entries: TranscriptEntry[] = stored.map((message) => ({ message }));
  const storedIds = new Set(stored.map((message) => message.id));
  if (pending && !storedIds.has(pending.id)) entries.push({ message: pending });
  if (!draft) return entries;

  // A legacy tool event may lack a message ID. Limit call-ID fallback to the
  // current exchange, since a call ID can recur in another turn.
  const knownCalls = new Set<string>();
  const storedResults = new Set<string>();
  for (const { message } of entries) {
    if (message.role === "user") {
      knownCalls.clear();
      storedResults.clear();
    }
    if (message.role === "tool") storedResults.add(message.tool_call_id);
    if (message.role === "assistant") {
      for (const call of message.tool_calls ?? []) knownCalls.add(call.id);
    }
  }
  for (const step of draft.steps) {
    if (step.message?.role === "assistant") {
      for (const call of step.message.tool_calls ?? []) knownCalls.add(call.id);
    }
  }
  const tools = new Map(draft.tools.map((call) => [call.id, call]));
  const results = new Map(draft.results.map((result) => [result.id, result]));
  const lastEvent = draft.order.at(-1);
  for (const item of draft.order) {
    if (item.kind === "step") {
      const step = draft.steps[item.index];
      if (step.message && storedIds.has(step.message.id)) continue;
      entries.push({
        message: step.message ?? {
          id: `draft:${turnId}:step:${item.index}`,
          role: "assistant",
          author: step.author ?? { kind: "agent", id: "" },
          content: step.content,
        },
        streaming: !step.message,
        thinkingActive:
          item === lastEvent &&
          !step.message &&
          !draft.terminal &&
          !waitingForUser &&
          !step.content.some((part) => part.type === "text"),
      });
    } else if (item.kind === "tool") {
      const call = tools.get(item.id);
      if (!call || knownCalls.has(item.id)) continue;
      entries.push({
        message: {
          id: `draft:${turnId}:call:${call.id}`,
          role: "assistant",
          author: call.caller ?? { kind: "agent", id: "" },
          content: [],
          tool_calls: [call],
        },
        standaloneCall: true,
      });
    } else {
      const result = results.get(item.toolId);
      if (!result) continue;
      if (
        result.message
          ? storedIds.has(result.message.id)
          : storedResults.has(result.id)
      )
        continue;
      entries.push({
        message: result.message ?? {
          id: `draft:${turnId}:result:${result.id}`,
          role: "tool",
          author: { kind: "tool", id: "" },
          content: [{ type: "text", text: result.result }],
          tool_call_id: result.id,
        },
      });
    }
  }
  return entries;
}

export function TranscriptMessage({
  message,
  questions,
  questionNodes,
  approvalNodes,
  sourceLabel,
  showAuthorHeading = true,
  authorLabel,
  callLabel,
  templateCommand,
  thinkingActive = false,
  dividerAfterCall,
  mentionNames = [],
  mentionsEnabled = false,
}: {
  message: Message;
  /** Question classification for this message, when it carries any. */
  questions?: MessageQuestions;
  /**
   * Nodes rendered in place of a recognized call's generic details, keyed by
   * call id. Resolved calls render their own history card; this map supplies
   * the slot for an unresolved call. A present key with a `null` value renders
   * nothing, so a pending call never shows raw arguments next to its form.
   */
  questionNodes?: Map<string, ReactNode | null>;
  /**
   * Dedicated review nodes keyed by tool call id. A present slot replaces the
   * generic tool-call rendering, including for pending and historical edits.
   */
  approvalNodes?: Map<string, ReactNode | null>;
  /** Participant label attributed on rendered question cards. */
  sourceLabel?: string;
  /** Whether to render the author heading. Grouped contributions show it once. */
  showAuthorHeading?: boolean;
  /** Resolved display label for the message author, used in author headings. */
  authorLabel?: string;
  /** Display prefix for a tool result, resolved from its matching call. */
  callLabel?: string;
  templateCommand?: TemplateProvenance;
  thinkingActive?: boolean;
  dividerAfterCall?: { id: string; divider: ReactNode };
  mentionNames?: string[];
  mentionsEnabled?: boolean;
}) {
  if (questions?.hideResult) return null;
  const author = message.author;
  const text = message.content
    .filter((p) => p.type === "text" && typeof p.text === "string")
    .map((p) => p.text as string)
    .join("");
  const generation =
    message.role === "assistant" ? message.generation : undefined;
  // User contributions begin with their text and keep the author available to
  // assistive technology without a visible role heading.
  const userAriaLabel =
    message.role === "user" && author
      ? `${author.kind}:${author.id}`
      : undefined;
  const template =
    message.role === "user" ? (message.command ?? templateCommand) : undefined;
  return (
    <article
      className={`transcript-message transcript-message-${message.role}`}
      data-message-role={message.role}
      data-command-kind={template ? "template" : undefined}
      aria-label={userAriaLabel}
    >
      {message.role === "assistant" && showAuthorHeading && (
        <>
          <TranscriptAuthorHeading author={author} label={authorLabel} />
          {message.needs_user_attention && (
            <span
              className="mention-attention"
              role="img"
              aria-label="Mentioned you"
            >
              @you
            </span>
          )}
        </>
      )}
      {generation?.finish_reason === "cancelled" && (
        <p className="transcript-cancelled">{ui.cancelled}</p>
      )}
      {template ? (
        <TemplateCommandContent command={template} text={text} />
      ) : message.role === "assistant" ? (
        contentBlocks(
          message.content,
          generation?.backend_id === "reflection",
        ).map((block) =>
          block.kind === "reasoning" ? (
            <TranscriptThinking
              key={block.key}
              text={block.text}
              pulsing={thinkingActive}
            />
          ) : block.kind === "unknown" ? (
            <TranscriptUnknownPart key={block.key} type={block.type} />
          ) : block.text ? (
            <TranscriptProse
              key={block.key}
              text={block.text}
              mentionNames={mentionsEnabled ? mentionNames : []}
            />
          ) : null,
        )
      ) : message.role === "tool" ? (
        <>
          <TranscriptToolResult
            key={`${message.id}-text`}
            result={text}
            callLabel={callLabel ?? author?.id}
          />
          {contentBlocks(message.content)
            .filter((block) => block.kind === "unknown")
            .map((block) => (
              <TranscriptUnknownPart
                key={`${message.id}-${block.key}`}
                type={block.kind === "unknown" ? block.type : "unknown"}
              />
            ))}
        </>
      ) : (
        contentBlocks(message.content).map((block) =>
          block.kind === "unknown" ? (
            <TranscriptUnknownPart
              key={`${message.id}-${block.key}`}
              type={block.type}
            />
          ) : block.text ? (
            <div
              key={`${message.id}-${block.key}`}
              className="transcript-block transcript-block-user"
            >
              <p>
                {mentionsEnabled && message.mentions_applied
                  ? highlightMentions(block.text, mentionNames)
                  : block.text}
              </p>
            </div>
          ) : null,
        )
      )}
      {message.role === "assistant" &&
        message.tool_calls?.map((call) => {
          const card = questions?.cards.get(call.id);
          return (
            <Fragment key={call.id}>
              {card ? (
                <QuestionHistoryCard
                  questions={card.questions}
                  outcome={card.outcome}
                  sourceLabel={sourceLabel}
                />
              ) : questionNodes?.has(call.id) ? (
                questionNodes.get(call.id)
              ) : approvalNodes?.has(call.id) ? (
                approvalNodes.get(call.id)
              ) : (
                <TranscriptToolCall
                  name={call.name}
                  label={call.label}
                  arguments={call.arguments}
                  approvalId={call.approval_id}
                />
              )}
              {dividerAfterCall?.id === call.id && dividerAfterCall.divider}
            </Fragment>
          );
        })}
      {generation && <TranscriptGenerationDetails generation={generation} />}
    </article>
  );
}

function TranscriptAuthorHeading({
  author,
  label,
}: {
  author?: Author;
  label?: string;
}) {
  return (
    <div className="transcript-author-heading">
      <Bot size={16} aria-hidden="true" />
      <span>{label ?? (author?.id || ui.agent)}</span>
    </div>
  );
}

/** Truncate text to a one-line preview, adding an ellipsis when shortened. */
function truncatePreview(text: string): string {
  const max = 40;
  if (text.length <= max) return text;
  return `${text.slice(0, max - 1).trimEnd()}…`;
}

/** One-line preview of a tool call's arguments when short and useful. */
function previewToolCall(
  name: string,
  args?: Record<string, unknown>,
): string | null {
  if (!args) return null;
  if (name === "exec") {
    const command = args.command;
    if (typeof command === "string" && command.trim()) return command.trim();
  }
  for (const key of [
    "path",
    "file",
    "target",
    "directory",
    "query",
    "url",
    "title",
  ]) {
    const value = args[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  const urls = args.urls;
  if (Array.isArray(urls)) {
    const first = urls.find(
      (value) => typeof value === "string" && value.trim(),
    );
    if (typeof first === "string") return first.trim();
  }
  const skillId = args.skill_id;
  if (typeof skillId === "string" && skillId.trim()) return skillId.trim();
  return null;
}

/** One-line preview of a tool result when short and useful. */
function previewToolResult(result: string): string | null {
  const trimmed = result.trim();
  if (!trimmed) return null;
  // The built-in exec result envelope: surface a meaningful stdout line, or
  // the visible failure outcome (nonzero exit, signal, timeout).
  if (trimmed.startsWith("exit_code=")) return previewExecEnvelope(trimmed);
  const firstLine = trimmed.split("\n")[0];
  // A structural-only line (the start of pretty-printed JSON) cannot stand on
  // its own, so the row stays label-only.
  if (/^[{}[\],:]+$/.test(firstLine)) return null;
  return firstLine || null;
}

/** Parsed built-in exec result envelope produced by the server. */
export type ExecEnvelope = {
  exitCode: string;
  signal?: string;
  timedOut: boolean;
  timeout?: string;
  stdout: string;
  stderr: string;
};

function joinStream(lines: string[]): string {
  const copy = [...lines];
  if (copy.at(-1) === "") copy.pop();
  return copy.join("\n");
}

function normalizeStream(text: string): string {
  return text.trim() === "(empty)" ? "" : text;
}

/** Parse the built-in exec result envelope, or return null for other text. */
export function parseExecEnvelope(result: string): ExecEnvelope | null {
  const lines = result.split("\n");
  if (!lines[0]?.startsWith("exit_code=")) return null;
  const stdoutStart = lines.indexOf("stdout:");
  if (stdoutStart < 0) return null;
  const exitCode = lines[0].slice("exit_code=".length).trim();
  const signal = lines
    .find((line) => line.startsWith("signal="))
    ?.slice("signal=".length)
    .trim();
  const timedOut = lines.some((line) => line.startsWith("timeout="));
  const timeout = lines
    .find((line) => line.startsWith("timeout="))
    ?.slice("timeout=".length)
    .trim();
  const stderrStart = lines.findIndex(
    (line, index) => index > stdoutStart && line === "stderr:",
  );
  const stdoutLines = lines.slice(
    stdoutStart + 1,
    stderrStart >= 0 ? stderrStart : undefined,
  );
  let stderrLines = stderrStart >= 0 ? lines.slice(stderrStart + 1) : [];
  // A whole-envelope truncation marker is not part of the stderr stream.
  if (stderrLines.at(-1) === "[truncated]")
    stderrLines = stderrLines.slice(0, -1);
  return {
    exitCode,
    signal: signal || undefined,
    timedOut,
    timeout: timeout || undefined,
    stdout: normalizeStream(joinStream(stdoutLines)),
    stderr: normalizeStream(joinStream(stderrLines)),
  };
}

/** Count rendered lines, ignoring a final newline and blank-only streams. */
export function countExecLines(text: string): number {
  if (!text.trim()) return 0;
  const lines = text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  return lines.length;
}

/** Outcome token for an exec result. */
export function execOutcome(envelope: ExecEnvelope): string {
  if (envelope.timedOut) return "TIMEOUT";
  if (envelope.signal) return `SIGNAL(${envelope.signal})`;
  if (envelope.exitCode === "0") return "OK";
  return `EXIT(${envelope.exitCode || "?"})`;
}

/** One-line outcome and output counts for an exec result label. */
export function summarizeExecEnvelope(envelope: ExecEnvelope): string {
  const outcome = execOutcome(envelope);
  const counts: string[] = [];
  const stdoutLines = countExecLines(envelope.stdout);
  const stderrLines = countExecLines(envelope.stderr);
  if (stdoutLines > 0) counts.push(`stdout: ${stdoutLines}`);
  if (stderrLines > 0) counts.push(`stderr: ${stderrLines}`);
  return counts.length
    ? `${outcome}, ${counts.join(", ")}`
    : `${outcome}, (empty)`;
}

/** Preview for the built-in exec result envelope produced by the server. */
function previewExecEnvelope(result: string): string | null {
  const envelope = parseExecEnvelope(result);
  return envelope ? summarizeExecEnvelope(envelope) : null;
}

function TranscriptDisclosure({
  icon: Icon,
  label,
  title,
  showChevron = Boolean(label),
  pulsing = false,
  children,
}: {
  icon?: React.ElementType;
  label?: string;
  title?: string;
  showChevron?: boolean;
  pulsing?: boolean;
  children?: ReactNode;
}) {
  return (
    <details className="transcript-block transcript-block-auxiliary">
      <summary
        className="transcript-disclosure"
        title={title}
        aria-label={title && (label ? `${title} — ${label}` : title)}
        data-pulsing={pulsing || undefined}
      >
        {Icon && (
          <Icon className="transcript-activity-icon" aria-hidden="true" />
        )}
        {label && <span>{label}</span>}
        {showChevron && (
          <ChevronRight
            size={13}
            className="transcript-chevron"
            aria-hidden="true"
          />
        )}
      </summary>
      {children}
    </details>
  );
}

function TranscriptThinking({
  text,
  pulsing,
}: {
  text: string;
  pulsing?: boolean;
}) {
  if (!text.trim()) return null;
  return (
    <TranscriptDisclosure
      icon={Lightbulb}
      title={ui.thinking}
      showChevron
      pulsing={pulsing}
    >
      <div className="transcript-reasoning">{text}</div>
    </TranscriptDisclosure>
  );
}

function TranscriptUnknownPart({ type }: { type: string }) {
  return <TranscriptDisclosure label={ui.unsupportedContent(type)} />;
}

function highlightMentions(text: string, names: string[]): ReactNode {
  const known = new Map<string, string>();
  for (const name of [...names, "all", "user"])
    known.set(name.toLocaleLowerCase(), name);
  const parts: ReactNode[] = [];
  const pattern =
    /(^|[^\p{L}\p{Nd}\p{M}_@-])@([\p{L}\p{Nd}][\p{L}\p{Nd}\p{M}_-]{0,63})/gu;
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0;
    const token = match[2];
    if (!known.has(token.toLocaleLowerCase())) continue;
    const tokenStart = start + match[1].length;
    if (start > last) parts.push(text.slice(last, start));
    parts.push(
      <span className="chat-mention" key={`${tokenStart}-${token}`}>
        {`@${token}`}
      </span>,
    );
    last = tokenStart + token.length + 1;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function TranscriptProse({
  text,
  mentionNames = [],
}: {
  text: string;
  mentionNames?: string[];
}) {
  return (
    <div className="transcript-block transcript-block-assistant">
      <MarkdownText value={text} mentionNames={mentionNames} />
    </div>
  );
}

function TranscriptToolCall({
  name,
  label,
  arguments: args,
  approvalId,
}: {
  name: string;
  label?: string | null;
  arguments?: Record<string, unknown>;
  approvalId?: string | null;
}) {
  const preview = label ?? previewToolCall(name, args);
  return (
    <TranscriptDisclosure
      icon={Wrench}
      title={ui.tool}
      label={preview ? `${name}: ${truncatePreview(preview)}` : name}
    >
      {approvalId && <p>Authorized by reusable approval {approvalId}.</p>}
      <pre>{JSON.stringify(args, null, 2)}</pre>
    </TranscriptDisclosure>
  );
}

function TranscriptToolResult({
  result,
  callLabel,
}: {
  result: string;
  callLabel?: string;
}) {
  const envelope = parseExecEnvelope(result.trim());
  const preview = envelope
    ? summarizeExecEnvelope(envelope)
    : previewToolResult(result);
  const label =
    callLabel && preview
      ? `${callLabel}: ${truncatePreview(preview)}`
      : callLabel || (preview ? truncatePreview(preview) : undefined);
  return (
    <TranscriptDisclosure
      icon={ArrowDownToLine}
      title={ui.toolResult}
      label={label}
    >
      {envelope ? (
        <ExecResultDetails envelope={envelope} />
      ) : (
        <div className="transcript-block transcript-block-tool tool-result">
          <ToolResultContent text={result} />
        </div>
      )}
    </TranscriptDisclosure>
  );
}

function ExecResultDetails({ envelope }: { envelope: ExecEnvelope }) {
  const fields: Array<[string, string]> = [];
  if (envelope.exitCode !== "") fields.push(["exit_code", envelope.exitCode]);
  if (envelope.signal) fields.push(["signal", envelope.signal]);
  if (envelope.timedOut) fields.push(["timeout", envelope.timeout || "yes"]);
  return (
    <div className="transcript-block transcript-block-tool exec-result">
      {fields.map(([name, value]) => (
        <section className="exec-field" key={name}>
          <h4>{name}</h4>
          <div className="exec-value">{value}</div>
        </section>
      ))}
      {[
        ["stdout", envelope.stdout],
        ["stderr", envelope.stderr],
      ].map(([name, text]) => (
        <section className="exec-stream" key={name}>
          <h4>{name}</h4>
          {text.trim() ? (
            <ToolResultContent text={text} />
          ) : (
            <p className="exec-empty">(empty)</p>
          )}
        </section>
      ))}
    </div>
  );
}

function TranscriptGenerationDetails({
  generation,
}: {
  generation: components["schemas"]["GenerationInfo"];
}) {
  const parts = [
    generation.backend_id,
    generation.model,
    generation.finish_reason,
    generation.usage?.prompt_tokens != null
      ? `${generation.usage.prompt_tokens} ${ui.inputTokens}`
      : undefined,
    generation.usage?.completion_tokens != null
      ? `${generation.usage.completion_tokens} ${ui.outputTokens}`
      : undefined,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <TranscriptDisclosure icon={FileText} title={ui.generationDetails}>
      <small className="transcript-block transcript-block-auxiliary">
        {parts}
      </small>
    </TranscriptDisclosure>
  );
}

/**
 * Inline conversation title editor.
 *
 * Clicking the title (or pressing Enter/Space on it) opens an input. Enter
 * saves via PATCH, Escape or blurring cancels. A `startEditing` handle is
 * exposed through a ref so the header overflow menu can open the editor too
 * (the second rename entry point). A successful save invalidates both the
 * session detail and the session list so the header and the sidebar stay in
 * sync.
 */
const EditableTitle = forwardRef<
  { startEditing: () => void },
  {
    session: components["schemas"]["Session"] | null | undefined;
    api: ReturnType<typeof createApi>;
    client: ReturnType<typeof useQueryClient>;
    onSave: (title: string) => void;
  }
>((props, ref) => {
  const { session, api, client, onSave } = props;
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(session?.title || "");
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);
  useImperativeHandle(
    ref,
    () => ({
      startEditing: () => {
        setDraft(session?.title || "");
        setEditing(true);
      },
    }),
    [session?.title],
  );
  async function save() {
    const value = draft.trim();
    setEditing(false);
    if (!session || !value || value === session.title) return;
    try {
      const result = await api.PATCH("/sessions/{session_id}", {
        params: { path: { session_id: session.id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { title: value },
      });
      if (result.response.ok) {
        client.invalidateQueries({ queryKey: ["session", session.id] });
        client.invalidateQueries({ queryKey: ["sessions"] });
        onSave(value);
      }
    } catch {
      /* Keep editing closed; the title reverts to the server value on refetch. */
    }
  }
  const title = session?.title || ui.dash;
  if (editing) {
    return (
      <input
        ref={inputRef}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            save();
          } else if (event.key === "Escape") {
            setEditing(false);
          }
        }}
        onBlur={save}
        className="title-input"
      />
    );
  }
  return (
    <button
      title={ui.editSessionTitle(title)}
      type="button"
      onClick={() => {
        setDraft(session?.title || "");
        setEditing(true);
      }}
      className="session-title"
    >
      {title}
    </button>
  );
});
EditableTitle.displayName = "EditableTitle";

export function ConversationDetails({
  session,
  onCopySessionId,
}: {
  session: components["schemas"]["Session"] | null | undefined;
  onCopySessionId: (id: string) => void;
}) {
  if (!session) return null;
  return (
    <section>
      <dl className="kv">
        <div className="kv-row">
          <dt>{ui.sessionId}</dt>
          <dd>
            {session.id}
            <IconButton
              label={ui.copySessionId}
              onClick={() => void onCopySessionId(session.id)}
            >
              <Copy aria-hidden="true" />
            </IconButton>
          </dd>
        </div>
        <div className="kv-row">
          <dt>{ui.createdAt}</dt>
          <dd>{session.created_at}</dd>
        </div>
        <div className="kv-row">
          <dt>{ui.lastActivity}</dt>
          <dd>{session.updated_at}</dd>
        </div>
        {session.agent && (
          <>
            {session.agent_id && (
              <div className="kv-row">
                <dt>{ui.agent}</dt>
                <dd>{session.agent_id}</dd>
              </div>
            )}
            <div className="kv-row">
              <dt>{ui.backend}</dt>
              <dd>{session.agent.backend_id}</dd>
            </div>
            <div className="kv-row">
              <dt>{ui.systemPrompt}</dt>
              <dd>{session.agent.system_prompt}</dd>
            </div>
            <div className="kv-row">
              <dt>{ui.maxSteps}</dt>
              <dd>{session.agent.max_steps}</dd>
            </div>
            {Object.hasOwn(session.agent, "model") && (
              <div className="kv-row">
                <dt>{ui.agentModel}</dt>
                <dd>{session.agent.model ?? ui.backendDefaultModel}</dd>
              </div>
            )}
            <div className="kv-row">
              <dt>{ui.skills}</dt>
              <dd>
                {session.agent.skills === undefined ? (
                  ui.notAvailable
                ) : session.agent.skills.length === 0 ? (
                  ui.noAttachedSkills
                ) : (
                  <ul className="session-skills">
                    {session.agent.skills.map((skill) => (
                      <li key={skill.id}>
                        <details className="session-skill">
                          <summary>{skill.name}</summary>
                          <p>{skill.description}</p>
                          <div className="session-skill-body">
                            <MarkdownText value={skill.body} />
                          </div>
                        </details>
                      </li>
                    ))}
                  </ul>
                )}
              </dd>
            </div>
          </>
        )}
        {session.agent_id && !session.agent && (
          <>
            <div className="kv-row">
              <dt>{ui.agent}</dt>
              <dd>{session.agent_id}</dd>
            </div>
            <div className="kv-row">
              <dt>{ui.skills}</dt>
              <dd>{ui.notAvailable}</dd>
            </div>
          </>
        )}
        <div className="kv-row">
          <dt>{ui.participants}</dt>
          <dd>
            {session.participants?.length
              ? session.participants
                  .map((p) => p.label || `${p.kind}:${p.id}`)
                  .join(", ")
              : ui.notAvailable}
          </dd>
        </div>
      </dl>
    </section>
  );
}

export function Chat({
  connection,
  sessionId,
  panelTab,
  cardId,
  cardProjectId,
  changeName,
  archived,
  artifact,
  capability,
  section,
  onUnauthorized,
  onMissing,
}: {
  connection: ConnectionInfo;
  sessionId: string;
  panelTab?: string;
  cardId?: string;
  cardProjectId?: string;
  changeName?: string;
  archived?: boolean;
  artifact?: OpenSpecArtifact;
  capability?: string;
  section?: string;
  onUnauthorized: () => void;
  onMissing?: (id: string) => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const planApi = useChangePlanApi(connection, onUnauthorized);
  const pendingChangePlans = usePendingChangePlans(planApi, connection);
  const changePlanSectionRef = useRef<HTMLElement>(null);
  const [input, setInput] = useState("");
  const [backend, setBackend] = useState("");
  const [turnId, setTurnId] = useState("");
  const [draft, setDraft] = useState<TurnState>(emptyTurn);
  const backendErrorCapability = connection.capabilities.includes(
    "session-backend-errors",
  );
  const failureScope = `${connection.baseUrl}/${sessionId}`;
  const [liveFailureState, setLiveFailureState] = useState<{
    scope: string;
    items: Record<string, BackendFailure>;
  }>({ scope: failureScope, items: {} });
  const liveFailures =
    liveFailureState.scope === failureScope ? liveFailureState.items : {};
  const rememberLiveFailure = useCallback(
    (turn: Turn) => {
      const failure = safeBackendFailure(turn);
      if (!failure) return;
      setLiveFailureState((old) => ({
        scope: failureScope,
        items: {
          ...(old.scope === failureScope ? old.items : {}),
          [failure.turn_id]: failure,
        },
      }));
    },
    [failureScope],
  );
  const [pending, setPending] = useState<Message | null>(null);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const [answerBranchError, setAnswerBranchError] = useState<{
    requestId: string;
    message: string;
  }>();
  const [sending, setSending] = useState(false);
  const [stoppingAssignment, setStoppingAssignment] = useState(false);
  const branchRetry = useRef<{ key: string; body: BranchInput } | undefined>(
    undefined,
  );
  const branching = connection.capabilities.includes("session-branching");
  const delegationSupported = connection.capabilities.includes(
    "subagent-delegation",
  );
  const sendingRef = useRef(false);
  const groupChat = connection.capabilities.includes("multi-agent-chats");
  const [selectedRecipients, setSelectedRecipients] = useState<string[]>([]);
  const [composerCursor, setComposerCursor] = useState(0);
  const [mentionChoice, setMentionChoice] = useState(0);
  const [mentionDismissed, setMentionDismissed] = useState(false);
  const contentRef = useRef<HTMLDivElement>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const dividerRef = useRef<HTMLDivElement>(null);
  const jumpButtonRef = useRef<HTMLButtonElement>(null);
  const completedBoundaries = useRef<string[]>([]);
  const [pausedBoundaries, setPausedBoundaries] = useState<string[]>([]);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const panelToggleRef = useRef<HTMLButtonElement>(null);
  const linkedPanel = useRef<string | null>(null);
  const commandsEnabled = connection.capabilities.includes("session-commands");
  const sessionCommands = useSessionCommands({
    api,
    connection,
    sessionId,
    enabled: commandsEnabled,
    onUnauthorized,
  });
  const commandInputApi = useMemo(
    () =>
      commandsEnabled
        ? createApi(
            connection.baseUrl.replace(/\/v1\/?$/, ""),
            connection.token,
            onUnauthorized,
          )
        : undefined,
    [commandsEnabled, connection.baseUrl, connection.token, onUnauthorized],
  );
  const commandPicker = useCommandPicker({
    api,
    sessionId,
    input,
    enabled: commandsEnabled && !turnId && !sending,
    select: setInput,
  });
  const [announcement, setAnnouncement] = useState("");
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [respondersOpen, setRespondersOpen] = useState(false);
  const detailsCloseRef = useRef<HTMLButtonElement>(null);
  const moreActionsRef = useRef<HTMLButtonElement>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deletionPreview, setDeletionPreview] = useState<{
    session_count: number;
    confirmation: string;
  }>();
  const titleEditor = useRef<{ startEditing: () => void } | null>(null);
  const ideasSupported = connection.capabilities.includes(
    "scenario-runs-ideas",
  );
  const reviewSupported = connection.capabilities.includes(
    "scenario-runs-review",
  );
  const debateSupported = connection.capabilities.includes(
    "scenario-runs-debate",
  );
  const scenarioSupported =
    ideasSupported || reviewSupported || debateSupported;
  const session = useQuery({
    queryKey: ["session", sessionId],
    refetchInterval: (query) => {
      if (scenarioSupported && query.state.data?.scenario?.status === "running")
        return 500;
      const participants = query.state.data?.session_participants ?? [];
      const isGroup =
        groupChat &&
        participants.filter((item) => item.kind === "agent").length > 1;
      return delegationSupported || isGroup ? 1500 : false;
    },
    queryFn: async () => {
      const r = await api.GET("/sessions/{session_id}", {
        params: { path: { session_id: sessionId } },
      });
      if (!r.data) throw new ApiError(r.response.status, r.error);
      return r.data;
    },
  });
  const scenario = scenarioSupported ? session.data?.scenario : undefined;
  const scenarioRunning = scenario?.status === "running";
  const assignment = session.data?.assignment;
  const agentMemberships = (session.data?.session_participants ?? []).filter(
    (participant) => participant.kind === "agent",
  );
  const groupSession = groupChat && agentMemberships.length > 1;
  const mentionsEnabled = Boolean(
    session.data?.mentions_enabled &&
      connection.capabilities.includes("group-chat-mentions"),
  );
  const mentionRosterNames = agentMemberships.map(
    (participant) =>
      participant.display_name ?? participant.agent_id ?? participant.id,
  );
  const activeComposerCursor = composerCursor || input.length;
  const mentionMatch =
    mentionsEnabled && !mentionDismissed
      ? /(^|[^\p{L}\p{Nd}\p{M}_@-])@([\p{L}\p{Nd}][\p{L}\p{Nd}\p{M}_-]*)?$/u.exec(
          input.slice(0, activeComposerCursor),
        )
      : null;
  const mentionStart = mentionMatch
    ? activeComposerCursor - (mentionMatch[2]?.length ?? 0) - 1
    : -1;
  const mentionQuery = mentionMatch?.[2]?.toLocaleLowerCase() ?? "";
  const mentionOptions = mentionMatch
    ? [...mentionRosterNames, "all", "user"].filter((name) =>
        name.toLocaleLowerCase().startsWith(mentionQuery),
      )
    : [];
  const composerEnabled =
    !scenarioRunning && (!turnId || groupSession) && (!sending || groupSession);
  const membershipIdsKey = JSON.stringify(
    agentMemberships.map((participant) => participant.id),
  );
  useEffect(() => {
    if (!groupSession) return;
    const saved = session.data?.recipient_ids;
    setSelectedRecipients(
      saved?.length ? [...saved] : (JSON.parse(membershipIdsKey) as string[]),
    );
  }, [groupSession, membershipIdsKey, session.data?.recipient_ids]);
  const activeTurn = useQuery({
    queryKey: ["turn", sessionId, session.data?.active_turn_id],
    enabled:
      !scenarioRunning && groupSession && Boolean(session.data?.active_turn_id),
    queryFn: async () => {
      const turnId = session.data?.active_turn_id;
      if (!turnId) return undefined;
      const result = await api.GET("/sessions/{session_id}/turns/{turn_id}", {
        params: { path: { session_id: sessionId, turn_id: turnId } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const previousMessageCount = useRef<number | undefined>(undefined);
  useEffect(() => {
    const count = session.data?.message_count;
    if (
      delegationSupported &&
      count !== previousMessageCount.current &&
      count !== undefined
    ) {
      void cache.invalidateQueries({ queryKey: ["messages", sessionId] });
    }
    previousMessageCount.current = count;
  }, [cache, delegationSupported, session.data?.message_count, sessionId]);
  const project = useProject(api, connection, session.data?.project_id ?? null);
  const workspaceId = projectWorkspaceId(connection);
  const taskSessionLinks =
    connection.capabilities.includes("task-session-links");
  const barePanelCard = Boolean(
    panelTab === "board" && cardId && !cardProjectId,
  );
  const resolveLegacyOwner =
    barePanelCard && taskSessionLinks && Boolean(workspaceId);
  const legacyOwner = useBoardCardOwner(
    api,
    connection.baseUrl,
    workspaceId,
    cardId,
    resolveLegacyOwner,
  );
  const messages = useQuery({
    queryKey: ["messages", sessionId],
    queryFn: async () => {
      const all: Message[] = [];
      let cursor: string | undefined;
      do {
        const r = await api.GET("/sessions/{session_id}/messages", {
          params: {
            path: { session_id: sessionId },
            query: cursor ? { cursor } : {},
          },
        });
        if (!r.data) throw new Error(ui.loadMessagesError);
        all.push(...r.data.items);
        cursor = r.data.next_cursor || undefined;
      } while (cursor);
      return all;
    },
  });
  const backendErrors = useQuery({
    queryKey: ["backend-errors", connection.baseUrl, sessionId],
    enabled: backendErrorCapability,
    queryFn: async () => {
      const all: BackendFailure[] = [];
      let cursor: string | undefined;
      do {
        const r = await api.GET("/sessions/{session_id}/backend-errors", {
          params: {
            path: { session_id: sessionId },
            query: cursor ? { limit: 200, cursor } : { limit: 200 },
          },
        });
        if (!r.data) throw new Error(ui.loadBackendErrorsError);
        all.push(...r.data.items);
        cursor = r.data.next_cursor || undefined;
      } while (cursor);
      return all;
    },
  });
  useEffect(() => {
    const covered = backendErrors.data;
    if (!covered) return;
    const ids = new Set(covered.map((failure) => failure.turn_id));
    setLiveFailureState((old) => {
      if (old.scope !== failureScope) return old;
      const remaining = Object.fromEntries(
        Object.entries(old.items).filter(([id]) => !ids.has(id)),
      );
      return Object.keys(remaining).length === Object.keys(old.items).length
        ? old
        : { ...old, items: remaining };
    });
  }, [backendErrors.data, failureScope]);
  const backends = useQuery({
    queryKey: ["backends", connection.baseUrl],
    queryFn: async () => {
      const r = await api.GET("/backends");
      return r.data?.backends || [];
    },
  });
  const userInputEnabled = connection.capabilities.includes("user-input");
  const userInput = useUserInput({
    api,
    sessionId,
    enabled: userInputEnabled && !assignment,
    turnId,
  });
  const toolApprovalsEnabled =
    connection.capabilities.includes("tool-approvals") && !assignment;
  const boardEditEnabled =
    toolApprovalsEnabled &&
    connection.capabilities.includes("project-board-edit-approval");
  const {
    pending: pendingApprovalRequests,
    reviews: boardEditReviews,
    relationReviews,
    artifactReviews,
    busy: approvalBusy,
    errors: approvalErrors,
    historyError: boardEditHistoryError,
    reconcile: reconcileToolApprovals,
    answer: answerToolApproval,
    onEvent: onToolApprovalEvent,
  } = useToolApprovals({
    api,
    sessionId,
    enabled: toolApprovalsEnabled,
    boardEditEnabled,
  });
  const approvalsQuery = useQuery({
    queryKey: ["tool-approvals", sessionId],
    enabled: toolApprovalsEnabled,
    queryFn: async () => {
      const result = await api.GET("/sessions/{session_id}/tool-approvals", {
        params: { path: { session_id: sessionId } },
      });
      return result.data?.items ?? [];
    },
  });
  const revokeToolApproval = useCallback(
    async (approvalId: string) => {
      await api.DELETE("/sessions/{session_id}/tool-approvals/{approval_id}", {
        params: { path: { session_id: sessionId, approval_id: approvalId } },
      });
      cache.setQueryData<components["schemas"]["ToolApproval"][]>(
        ["tool-approvals", sessionId],
        (items) => items?.filter((item) => item.id !== approvalId),
      );
      await approvalsQuery.refetch();
    },
    [api, approvalsQuery, cache, sessionId],
  );
  // Stable callbacks, safe to depend on from the stream effect below.
  const { onEvent: onUserInputEvent, discover: discoverUserInput } = userInput;
  useEffect(() => {
    if (detailsOpen) detailsCloseRef.current?.focus();
  }, [detailsOpen]);
  const closeDetails = () => {
    setDetailsOpen(false);
    moreActionsRef.current?.focus();
  };
  useEffect(() => {
    if (
      session.error instanceof ApiError &&
      session.error.problem?.code === "session_not_found"
    )
      onMissing?.(sessionId);
    else if (session.data) onMissing?.("");
  }, [session.error, session.data, sessionId, onMissing]);
  useEffect(() => {
    if (!scenarioRunning && session.data?.active_turn_id && !turnId)
      setTurnId(session.data.active_turn_id);
  }, [session.data?.active_turn_id, turnId, scenarioRunning]);
  useEffect(() => {
    if (
      !groupSession ||
      !turnId ||
      !session.data ||
      session.data.active_turn_id
    )
      return;
    let cancelled = false;
    void api
      .GET("/sessions/{session_id}/turns/{turn_id}", {
        params: { path: { session_id: sessionId, turn_id: turnId } },
      })
      .then(async (result) => {
        if (cancelled || !result.data || result.data.status === "running")
          return;
        if (result.data.status === "failed") rememberLiveFailure(result.data);
        setPending(null);
        setTurnId("");
        setDraft(emptyTurn);
        setError("");
        setAnnouncement(ui.turnOutcome(result.data.status));
        await Promise.all([
          cache.invalidateQueries({ queryKey: ["messages", sessionId] }),
          cache.invalidateQueries({ queryKey: ["session", sessionId] }),
          cache.invalidateQueries({ queryKey: ["sessions"] }),
        ]);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [
    api,
    cache,
    groupSession,
    rememberLiveFailure,
    session.data,
    sessionId,
    turnId,
  ]);
  useEffect(() => {
    if (!turnId) return;
    const controller = new AbortController();
    const path = { session_id: sessionId, turn_id: turnId };
    let expiredAttempts = 0;
    async function finish(outcome: string) {
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["messages", sessionId] }),
        cache.invalidateQueries({
          queryKey: ["backend-errors", connection.baseUrl, sessionId],
        }),
        cache.invalidateQueries({ queryKey: ["session", sessionId] }),
        cache.invalidateQueries({ queryKey: ["sessions"] }),
      ]);
      setPending(null);
      setTurnId("");
      setAnnouncement(
        outcome === "finished" ? ui.completed : ui.turnOutcome(outcome),
      );
    }
    /** Poll the turn until it leaves `running`, then redraw it as terminal. */
    async function pollUntilTerminal(refreshPending: boolean) {
      while (!controller.signal.aborted) {
        try {
          const result = await api.GET(
            "/sessions/{session_id}/turns/{turn_id}",
            { params: { path } },
          );
          if (result.data && result.data.status !== "running") {
            rememberLiveFailure(result.data);
            setDraft((old) => ({ ...old, terminal: result.data }));
            await finish(result.data.status);
            return;
          }
          if (!result.response.ok && result.response.status !== 401) {
            if (result.error) setProblem(result.error);
            return;
          }
        } catch {
          setError(ui.reconnecting);
        }
        if (refreshPending) {
          await Promise.all([
            discoverUserInput(),
            reconcileToolApprovals(),
            approvalsQuery.refetch(),
            cache.invalidateQueries({ queryKey: ["messages", sessionId] }),
            cache.invalidateQueries({ queryKey: ["session", sessionId] }),
          ]);
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
    }
    void streamTurn({
      url: `${connection.baseUrl}/sessions/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(turnId)}/events`,
      token: connection.token,
      signal: controller.signal,
      onUnauthorized,
      onDisconnect: () => setError(ui.reconnecting),
      onError: (e) => setError(e.message),
      onFrame: (frame) => {
        const event = JSON.parse(frame.data) as Event;
        setError("");
        onUserInputEvent(event);
        if (
          event.type === "tool_approval.requested" ||
          event.type === "tool_approval.resolved"
        ) {
          onToolApprovalEvent(event);
          if (event.type === "tool_approval.resolved")
            void approvalsQuery.refetch();
        }
        if (event.type === "turn.failed" && event.turn)
          rememberLiveFailure(event.turn);
        setDraft((old) => reduceTurn(old, Number(frame.id), event));
        const terminal = [
          "turn.finished",
          "turn.failed",
          "turn.cancelled",
        ].includes(event.type);
        if (terminal) void finish(event.type.slice(5));
        return terminal;
      },
      onExpired: async () => {
        await Promise.all([reconcileToolApprovals(), approvalsQuery.refetch()]);
        if (!userInputEnabled) {
          // Servers without structured input keep the terminal polling path.
          await pollUntilTerminal(false);
          return "stop";
        }
        expiredAttempts += 1;
        // Recover persisted state and the pending request first, then reopen
        // the stream without the expired cursor so replay rebuilds the draft.
        await Promise.all([
          cache.invalidateQueries({ queryKey: ["messages", sessionId] }),
          cache.invalidateQueries({
            queryKey: ["backend-errors", connection.baseUrl, sessionId],
          }),
          cache.invalidateQueries({ queryKey: ["session", sessionId] }),
          discoverUserInput(),
        ]);
        if (expiredAttempts === 1) {
          setDraft(emptyTurn);
          return "reconnect";
        }
        // Fresh streaming is unavailable: poll, refreshing pending input and
        // the transcript while the turn stays active.
        await pollUntilTerminal(true);
        return "stop";
      },
    });
    return () => controller.abort();
  }, [
    turnId,
    sessionId,
    api,
    cache,
    connection.baseUrl,
    connection.token,
    rememberLiveFailure,
    onUnauthorized,
    userInputEnabled,
    onUserInputEvent,
    discoverUserInput,
    reconcileToolApprovals,
    onToolApprovalEvent,
    approvalsQuery.refetch,
  ]);
  async function removeSession(id: string, confirmation?: string) {
    setError("");
    setProblem(undefined);
    try {
      const result = await api.DELETE("/sessions/{session_id}", {
        params: {
          path: { session_id: id },
          ...(confirmation ? { query: { confirmation } } : {}),
        },
      });
      if (!result.response.ok)
        result.error?.code === "session_subtree_changed" ||
        result.error?.code === "session_active_assignments"
          ? setProblem(result.error)
          : result.response.status === 409
            ? setError(ui.busyDelete)
            : result.error
              ? setProblem(result.error)
              : setError(ui.deleteError);
      else {
        cache.invalidateQueries({ queryKey: ["sessions"] });
      }
    } catch {
      setError(ui.deleteError);
    }
  }
  async function requestDelete(id: string = sessionId) {
    setError("");
    setProblem(undefined);
    setDeletionPreview(undefined);
    if (connection.capabilities.includes("session-branching")) {
      try {
        const result = await api.GET(
          "/sessions/{session_id}/deletion-preview",
          {
            params: { path: { session_id: id } },
          },
        );
        if (!result.data) {
          if (result.error?.code === "session_active_assignments")
            setProblem(result.error);
          else if (result.response.status === 409) setError(ui.busyDelete);
          else if (result.error) setProblem(result.error);
          else setError(ui.deleteError);
          return;
        }
        setDeletionPreview(result.data);
      } catch {
        setError(ui.deleteError);
        return;
      }
    }
    setConfirmOpen(true);
  }
  async function copySessionId(id: string) {
    try {
      await navigator.clipboard.writeText(id);
      setAnnouncement(ui.copied);
    } catch {
      /* Clipboard access is optional; the ID remains visible in Details. */
    }
  }
  async function submitBranch(input: BranchDraft) {
    function report(message: string, problem?: Problem) {
      if (input.kind === "answer") {
        setAnswerBranchError({
          requestId: input.request_id,
          message: problem?.detail || message,
        });
      } else {
        setProblem(problem);
        setError(problem ? "" : message);
      }
    }
    if (scenarioRunning) return;
    if (sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    report("");
    try {
      const key = JSON.stringify(input);
      let attempt = branchRetry.current;
      if (attempt?.key !== key) {
        const current =
          input.kind === "answer"
            ? (await session.refetch()).data
            : session.data;
        if (!current?.branch_boundary) {
          report(ui.branchError);
          return;
        }
        attempt = {
          key,
          body: {
            ...input,
            operation_id: Array.from(
              crypto.getRandomValues(new Uint8Array(16)),
              (byte) => byte.toString(16).padStart(2, "0"),
            ).join(""),
            expected_boundary: current.branch_boundary,
          },
        };
        branchRetry.current = attempt;
      }
      const result = await api.POST("/sessions/{session_id}/branches", {
        params: { path: { session_id: sessionId } },
        body: attempt.body,
      });
      if (result.data) {
        branchRetry.current = undefined;
        void cache.invalidateQueries({ queryKey: ["sessions"] });
        pushRoute({ name: "session", sessionId: result.data.session.id });
      } else if (result.error) {
        if (result.error.code === "session_branch_stale") {
          branchRetry.current = undefined;
          void session.refetch();
        }
        report(ui.branchError, result.error);
      } else report(ui.branchError);
    } catch {
      report(ui.uncertain);
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }
  async function send(textOverride?: string) {
    const text = textOverride ?? input;
    if (
      !text.trim() ||
      scenarioRunning ||
      turnId ||
      sendingRef.current ||
      (groupSession && selectedRecipients.length === 0)
    )
      return;
    sendingRef.current = true;
    setSending(true);
    setAnnouncement("");
    setError("");
    setProblem(undefined);
    const command = commandsEnabled && isSlashCommand(text);
    const options = {
      params: { path: { session_id: sessionId } },
      body: {
        text,
        ...(mentionsEnabled && !command ? { group_mentions: true } : {}),
        ...(backend && !command ? { overrides: { backend_id: backend } } : {}),
        ...(groupSession && !command
          ? {
              recipient_ids: agentMemberships
                .map((participant) => participant.id)
                .filter((id) => selectedRecipients.includes(id)),
            }
          : {}),
      },
    };
    try {
      const r = commandInputApi
        ? await commandInputApi.POST("/v2/sessions/{session_id}/turns", options)
        : await api.POST("/sessions/{session_id}/turns", options);
      if (r.data) {
        if (!textOverride)
          setInput((current) => (current === text ? "" : current));
        if ("kind" in r.data) {
          if (r.data.kind === "system") {
            sessionCommands.accept(r.data);
            setAnnouncement(ui.commandAccepted(r.data.name));
            void cache.invalidateQueries({ queryKey: ["session", sessionId] });
            void cache.invalidateQueries({ queryKey: ["sessions"] });
          } else {
            setDraft(emptyTurn);
            setPending(null);
            setTurnId(r.data.turn.id);
            void messages.refetch();
          }
          return;
        }
        setBackend("");
        setDraft(emptyTurn);
        if (r.data.user_message_id)
          setPending({
            id: r.data.user_message_id,
            role: "user",
            content: [
              {
                type: "text",
                text:
                  commandsEnabled && text.startsWith("//")
                    ? text.slice(1)
                    : text,
              },
            ],
            author: VIEWER,
          });
        setTurnId(r.data.id);
      } else if (r.response.status === 409) {
        if ((command || groupSession) && r.error) setProblem(r.error);
        const current = await session.refetch();
        if (current.data?.active_turn_id) {
          setDraft(emptyTurn);
          setTurnId(current.data.active_turn_id);
        } else {
          if (commandInputApi && r.error) setProblem(r.error);
          await messages.refetch();
        }
      } else if (r.error) setProblem(r.error);
      else setError(ui.sendError);
    } catch {
      setError(ui.uncertain);
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }
  async function stop() {
    if (turnId) {
      try {
        const result = await api.POST(
          "/sessions/{session_id}/turns/{turn_id}/cancel",
          {
            params: { path: { session_id: sessionId, turn_id: turnId } },
          },
        );
        if (!result.response.ok)
          result.error ? setProblem(result.error) : setError(ui.stopError);
      } catch {
        setError(ui.stopNetwork);
      }
    }
  }
  async function stopAll() {
    const messageId = scenarioRunning
      ? scenario?.message_id
      : (activeTurn.data?.user_message_id ?? pending?.id);
    if (!messageId) return;
    try {
      const result = await api.POST(
        "/sessions/{session_id}/messages/{message_id}/cancel",
        { params: { path: { session_id: sessionId, message_id: messageId } } },
      );
      if (result.data) {
        cache.setQueryData(["session", sessionId], result.data);
        setTurnId("");
        setPending(null);
        setDraft(emptyTurn);
        void messages.refetch();
      } else if (result.error) setProblem(result.error);
    } catch {
      setError(ui.stopNetwork);
    }
  }
  async function stopAssignment() {
    if (stoppingAssignment) return;
    setStoppingAssignment(true);
    setError("");
    setProblem(undefined);
    try {
      const result = await api.POST("/sessions/{session_id}/assignment/stop", {
        params: { path: { session_id: sessionId } },
      });
      if (!result.data) {
        result.error ? setProblem(result.error) : setError(ui.stopError);
        return;
      }
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["session", sessionId] }),
        cache.invalidateQueries({ queryKey: ["sessions"] }),
      ]);
    } catch {
      setError(ui.stopNetwork);
    } finally {
      setStoppingAssignment(false);
    }
  }
  const acceptTaskChatTurn = useCallback(
    (turn: TaskChatTurn, text: string) => {
      cache.setQueryData<components["schemas"]["Session"]>(
        ["session", sessionId],
        (current) =>
          current ? { ...current, active_turn_id: turn.id } : current,
      );
      setDraft(emptyTurn);
      setPending({
        id: turn.user_message_id,
        role: "user",
        content: [{ type: "text", text }],
        author: VIEWER,
      });
      setTurnId(turn.id);
      setAnnouncement("");
      setError("");
      setProblem(undefined);
      void cache.invalidateQueries({ queryKey: ["messages", sessionId] });
      void cache.invalidateQueries({ queryKey: ["session", sessionId] });
      void cache.invalidateQueries({ queryKey: ["sessions"] });
    },
    [cache, sessionId],
  );
  const systemCommands = sessionCommands.invocations
    .filter((entry) => entry.kind === "system")
    .sort((a, b) => compareAdmissionTime(a.created_at, b.created_at));
  const templateCommands = new Map(
    sessionCommands.invocations
      .filter((entry) => entry.kind === "template")
      .map((entry) => [entry.user_message_id, entry]),
  );
  const sessionData = session.data;
  const panelContext = sessionData
    ? {
        connection,
        session: sessionData,
        project: project.data ?? null,
        cardId,
        cardHref: (id: string) =>
          routeHref({
            name: "session",
            sessionId,
            panelTab: "board",
            cardId: id,
            cardProjectId:
              cardProjectId ??
              project.data?.id ??
              sessionData.project_id ??
              undefined,
          }),
        boardHref: routeHref({
          name: "session",
          sessionId,
          panelTab: "board",
        }),
        changeName,
        archived,
        artifact,
        capability,
        section,
        changeHref: (name: string) =>
          routeHref({
            name: "session",
            sessionId,
            panelTab: "openspec",
            changeName: name,
          }),
        selectionHref: (selection: OpenSpecSelection | null) =>
          routeHref({
            name: "session",
            sessionId,
            panelTab: "openspec",
            ...(selection ?? {}),
          }),
        openspecHref: routeHref({
          name: "session",
          sessionId,
          panelTab: "openspec",
        }),
        submitText: (text: string) => {
          void send(text);
        },
        onTakeIntoChat: acceptTaskChatTurn,
        onUnauthorized,
      }
    : null;
  const panelTabs =
    panelContext && !assignment ? availablePanelTabs(panelContext) : [];
  const routePanelAvailable = Boolean(
    panelTab && panelContext && panelTabAvailable(panelTab, panelContext),
  );
  const storedPanel = sessionData?.panel;
  const storedTab = storedPanel?.tab ?? null;
  const storedTabAvailable = Boolean(
    storedTab && panelContext && panelTabAvailable(storedTab, panelContext),
  );
  const fallbackTab = storedTabAvailable
    ? storedTab
    : (panelTabs[0]?.id ?? null);
  const activePanelTab = routePanelAvailable
    ? panelTab
    : storedPanel?.open && storedTabAvailable
      ? storedTab
      : undefined;
  const panelOpen = Boolean(activePanelTab && panelTabs.length > 0);
  const legacyOwnerUnavailable = Boolean(
    resolveLegacyOwner && (!workspaceId || legacyOwner.isError),
  );
  const legacyPanelPending = Boolean(
    resolveLegacyOwner &&
      workspaceId &&
      legacyOwner.isPending &&
      !legacyOwnerUnavailable,
  );
  useEffect(() => {
    if (!sessionData || !panelTab || panelTab !== "board" || !cardId) return;
    if (cardProjectId) {
      if (
        sessionData.project_id === null ||
        cardProjectId !== sessionData.project_id
      ) {
        replaceRoute({
          name: "project-workspace",
          projectId: cardProjectId,
          tab: "board",
          cardId,
        });
      }
      return;
    }
    if (!legacyOwner.data || !barePanelCard) return;
    const owner = legacyOwner.data;
    if (
      sessionData.project_id === null ||
      owner.project_id !== sessionData.project_id
    ) {
      replaceRoute({
        name: "project-workspace",
        projectId: owner.project_id,
        tab: "board",
        cardId: owner.card_id,
      });
    } else if (owner.card_id !== cardId || !cardProjectId) {
      replaceRoute({
        name: "session",
        sessionId,
        panelTab: "board",
        cardProjectId: owner.project_id,
        cardId: owner.card_id,
      });
    }
  }, [
    barePanelCard,
    cardId,
    cardProjectId,
    legacyOwner.data,
    panelTab,
    sessionId,
    sessionData,
  ]);
  const displayedPanelTabs: PanelTab[] =
    legacyOwnerUnavailable && activePanelTab === "board"
      ? panelTabs.map((tab) =>
          tab.id === "board"
            ? {
                ...tab,
                content: (
                  <ProblemNotice message={ui.projectBoardCardUnavailable} />
                ),
              }
            : tab,
        )
      : panelTabs;

  const patchPanel = useCallback(
    (panel: components["schemas"]["Session"]["panel"]): void => {
      if (!panel) return;
      cache.setQueryData<components["schemas"]["Session"]>(
        ["session", sessionId],
        (current) => (current ? { ...current, panel } : current),
      );
      void api
        .PATCH("/sessions/{session_id}", {
          params: { path: { session_id: sessionId } },
          headers: { "Content-Type": "application/merge-patch+json" },
          body: { panel },
        })
        .then((result) => {
          if (result.data)
            cache.setQueryData(["session", sessionId], result.data);
        })
        .catch(() => {
          // The optimistic state keeps the panel usable when the patch fails.
        });
    },
    [api, cache, sessionId],
  );

  function openPanel(): void {
    if (!fallbackTab) return;
    patchPanel({ open: true, tab: fallbackTab });
    pushRoute({ name: "session", sessionId, panelTab: fallbackTab });
  }

  function closePanel(): void {
    const tab = activePanelTab ?? fallbackTab;
    if (tab) patchPanel({ open: false, tab });
    replaceRoute({ name: "session", sessionId });
    panelToggleRef.current?.focus();
  }

  function selectPanelTab(id: string): void {
    patchPanel({ open: true, tab: id });
    pushRoute({ name: "session", sessionId, panelTab: id });
  }

  useSessionPanelEvents({
    connection,
    sessionId,
    projectId: sessionData?.project_id ?? null,
    enabled: panelTabs.some(
      (tab) => tab.id === "board" || tab.id === "openspec",
    ),
    onUnauthorized,
  });

  useEffect(() => {
    if (!sessionData || !panelContext || !panelTab || !routePanelAvailable)
      return;
    const key = `${sessionId}:${panelTab}:${storedPanel?.open}:${storedPanel?.tab}`;
    if (linkedPanel.current === key) return;
    linkedPanel.current = key;
    if (storedPanel?.open && storedPanel.tab === panelTab) return;
    patchPanel({ open: true, tab: panelTab });
  }, [
    panelContext,
    panelTab,
    patchPanel,
    routePanelAvailable,
    sessionData,
    sessionId,
    storedPanel?.open,
    storedPanel?.tab,
  ]);

  const hasPendingChangePlan =
    supportsChangePlanReview(connection) &&
    pendingChangePlans.data?.some((plan) => plan.session_id === sessionId);
  const agentParticipant = sessionData?.participants?.find(
    (participant) =>
      participant.kind === "agent" && participant.id === sessionData.agent_id,
  );
  const agentLabel = sessionData?.agent_id
    ? agentParticipant?.label || sessionData.agent_id
    : "";
  const participantAgentLabels = new Map(
    (sessionData?.participants ?? []).map((participant) => [
      participant.id,
      participant.label || participant.id,
    ]),
  );
  const participantLabelsMap = new Map(
    (sessionData?.participants ?? []).map((participant) => [
      participant.id,
      participant.label || participant.id,
    ]),
  );
  const membershipLabelsMap = new Map(
    (sessionData?.session_participants ?? [])
      .filter((participant) => participant.kind === "agent")
      .map((participant) => [
        participant.id,
        participant.display_name ||
          (participant.agent_id
            ? participantLabelsMap.get(participant.agent_id)
            : undefined) ||
          participant.agent_id ||
          participant.id,
      ]),
  );
  const interactiveRequest = userInput.pendingRequest;
  const waitingForUser =
    userInputEnabled &&
    Boolean(interactiveRequest || sessionData?.waiting_for_user);
  const closureKnown =
    Boolean(sessionData) && !sessionData?.active_turn_id && !turnId;
  const entries = useMemo(
    () =>
      buildTranscriptEntries(
        messages.data ?? [],
        pending,
        turnId ? draft : undefined,
        turnId,
        waitingForUser,
      ),
    [messages.data, pending, draft, turnId, waitingForUser],
  );
  const backendFailureEntries = useMemo(() => {
    const combined = new Map<string, BackendFailure>();
    for (const failure of backendErrors.data ?? [])
      combined.set(failure.turn_id, failure);
    for (const failure of Object.values(liveFailures))
      if (!combined.has(failure.turn_id))
        combined.set(failure.turn_id, failure);
    return [...combined.values()];
  }, [backendErrors.data, liveFailures]);
  const errorsAfterMessage = new Map<string, BackendFailure[]>();
  const unplacedErrors: BackendFailure[] = [];
  const visibleMessageIds = new Set(entries.map(({ message }) => message.id));
  for (const failure of backendFailureEntries) {
    const anchor = failure.after_message_id;
    if (anchor && visibleMessageIds.has(anchor)) {
      const anchored = errorsAfterMessage.get(anchor) ?? [];
      anchored.push(failure);
      errorsAfterMessage.set(anchor, anchored);
    } else unplacedErrors.push(failure);
  }
  const { questionPlan, resultCallLabels } = useMemo(() => {
    const callPrefixes = new Map<string, string>();
    const resultCallLabels = new Map<string, string>();
    for (const { message } of entries) {
      if (message.role === "user") callPrefixes.clear();
      if (message.role === "assistant") {
        for (const call of message.tool_calls ?? [])
          callPrefixes.set(
            call.id,
            call.label ? `${call.name}: ${call.label}` : call.name,
          );
      } else if (message.role === "tool") {
        const prefix = callPrefixes.get(message.tool_call_id);
        if (prefix) resultCallLabels.set(message.id, prefix);
      }
    }
    return {
      questionPlan: buildQuestionPlan(entries.map(({ message }) => message)),
      resultCallLabels,
    };
  }, [entries]);
  const boardEditEntries = useMemo<BoardEditEntry[]>(() => {
    const byRequest = new Map<string, BoardEditEntry>();
    for (const request of pendingApprovalRequests) {
      if (isArtifactApproval(request))
        byRequest.set(request.id, { kind: "artifact-pending", request });
      else if (isBoardEditApproval(request))
        byRequest.set(request.id, { kind: "pending", request });
      else if (isRelationApproval(request))
        byRequest.set(request.id, { kind: "relation-pending", request });
    }
    // A terminal review always supersedes an earlier pending copy.
    for (const review of boardEditReviews) {
      byRequest.set(review.request_id, { kind: "terminal", review });
    }
    for (const review of relationReviews) {
      byRequest.set(review.request_id, {
        kind: "relation-terminal",
        review,
      });
    }
    for (const review of artifactReviews) {
      byRequest.set(review.request_id, {
        kind: "artifact-terminal",
        review,
      });
    }
    return [...byRequest.values()];
  }, [
    pendingApprovalRequests,
    boardEditReviews,
    relationReviews,
    artifactReviews,
  ]);
  const boardEditPlan = useMemo(
    () =>
      buildBoardEditPlan(
        entries.map(({ message }) => message),
        boardEditEntries,
      ),
    [entries, boardEditEntries],
  );
  function boardEditParticipant(participantId: string): string {
    return (
      membershipLabelsMap.get(participantId) ??
      participantLabelsMap.get(participantId) ??
      participantId
    );
  }
  function boardEditNode(entry: BoardEditEntry): ReactNode {
    if (entry.kind === "pending") {
      const request = entry.request;
      return (
        <BoardEditPendingCard
          key={`pending:${request.id}`}
          request={request}
          participantLabel={boardEditParticipant(request.participant_id)}
          busy={Boolean(approvalBusy[request.id])}
          error={approvalErrors[request.id] ?? ""}
          onDecide={(decision) => answerToolApproval(request.id, decision)}
        />
      );
    }
    if (entry.kind === "relation-pending") {
      const request = entry.request;
      return (
        <BoardRelationPendingCard
          key={`relation-pending:${request.id}`}
          request={request}
          participantLabel={boardEditParticipant(request.participant_id)}
          busy={Boolean(approvalBusy[request.id])}
          error={approvalErrors[request.id] ?? ""}
          onDecide={(decision) => answerToolApproval(request.id, decision)}
        />
      );
    }
    if (entry.kind === "artifact-pending") {
      const request = entry.request;
      return (
        <BoardArtifactPendingCard
          key={`artifact-pending:${request.id}`}
          request={request}
          participantLabel={boardEditParticipant(request.participant_id)}
          busy={Boolean(approvalBusy[request.id])}
          error={approvalErrors[request.id] ?? ""}
          onDecide={(decision) => answerToolApproval(request.id, decision)}
        />
      );
    }
    if (entry.kind === "relation-terminal") {
      return (
        <BoardRelationHistoryCard
          key={`relation-terminal:${entry.review.request_id}`}
          review={entry.review}
          participantLabel={boardEditParticipant(entry.review.participant_id)}
        />
      );
    }
    if (entry.kind === "artifact-terminal") {
      return (
        <BoardArtifactHistoryCard
          key={`artifact-terminal:${entry.review.request_id}`}
          review={entry.review}
          participantLabel={boardEditParticipant(entry.review.participant_id)}
        />
      );
    }
    return (
      <BoardEditHistoryCard
        key={`terminal:${entry.review.request_id}`}
        review={entry.review}
        participantLabel={boardEditParticipant(entry.review.participant_id)}
      />
    );
  }
  function boardEditNodes(
    message: Message,
  ): Map<string, ReactNode | null> | undefined {
    const slots = boardEditPlan.byMessage.get(message.id);
    if (!slots || slots.size === 0) return undefined;
    const nodes = new Map<string, ReactNode | null>();
    for (const [callId, slotEntries] of slots) {
      nodes.set(
        callId,
        slotEntries.length === 1
          ? boardEditNode(slotEntries[0])
          : slotEntries.map((entry) => boardEditNode(entry)),
      );
    }
    return nodes;
  }
  const interactiveNode = interactiveRequest ? (
    <QuestionFormCard
      key={interactiveRequest.id}
      request={interactiveRequest}
      drafts={userInput.drafts}
      onDraftChange={userInput.setDraft}
      onSubmit={(answers) => {
        setAnswerBranchError(undefined);
        return userInput.submit(interactiveRequest, answers);
      }}
      onSubmitBranch={
        branching && !scenarioRunning
          ? (answers) =>
              submitBranch({
                kind: "answer",
                turn_id: interactiveRequest.turn_id,
                request_id: interactiveRequest.id,
                answer: { answers },
              })
          : undefined
      }
      onDismiss={() => {
        setAnswerBranchError(undefined);
        return userInput.dismiss(interactiveRequest);
      }}
      busy={userInput.busy || sending}
      error={
        (answerBranchError?.requestId === interactiveRequest.id &&
          answerBranchError.message) ||
        userInput.error
      }
      sourceLabel={agentLabel || undefined}
    />
  ) : null;
  // One actionable card per request, placed at the original call position
  // when it is identifiable and inline during recovery when it is not.
  const placement = interactiveRequest ? questionPlan.boundaries[0] : undefined;
  /** Card slots for one message's unresolved calls. */
  function questionNodes(
    message: Message,
  ): Map<string, ReactNode | null> | undefined {
    const info = questionPlan.byMessage.get(message.id);
    if (!info || info.boundaries.length === 0) return undefined;
    const nodes = new Map<string, ReactNode | null>();
    for (const boundary of info.boundaries) {
      const chosen =
        placement?.messageId === message.id &&
        placement.callId === boundary.callId;
      if (chosen) nodes.set(boundary.callId, interactiveNode);
      else if (interactiveRequest) nodes.set(boundary.callId, null);
      else if (closureKnown)
        nodes.set(
          boundary.callId,
          <QuestionHistoryCard
            key={boundary.callId}
            questions={boundary.questions}
            outcome={{ kind: "unanswered" }}
            sourceLabel={agentLabel || undefined}
          />,
        );
      else if (userInputEnabled) nodes.set(boundary.callId, null);
      // Servers without structured input keep the generic call rendering.
    }
    return nodes;
  }
  const sessionNotFound =
    session.error instanceof ApiError &&
    session.error.problem?.code === "session_not_found";
  const timeline = buildTranscriptTimeline(entries, systemCommands);
  const boundaries = transcriptBoundaries(timeline, questionPlan.byMessage);
  const scroll = useTranscriptScroll(
    contentRef,
    transcriptRef,
    !sessionNotFound,
    () => setPausedBoundaries([...completedBoundaries.current].reverse()),
    (pane) => {
      setPausedBoundaries([]);
      if (document.activeElement === jumpButtonRef.current)
        pane.focus({ preventScroll: true });
    },
  );
  useLayoutEffect(() => {
    completedBoundaries.current = boundaries.complete;
  });
  const anchor = scroll.following
    ? undefined
    : pausedBoundaries.find((key) => boundaries.locations.has(key));
  const dividerLocation = anchor
    ? boundaries.locations.get(anchor)
    : { row: -1 };
  const divider = scroll.following ? null : (
    <div className="chat-new-messages" ref={dividerRef}>
      <span>{ui.newMessages}</span>
    </div>
  );
  // Auto-grow the composer from one line up to the shared maximum, then let
  // the textarea scroll internally so the footer never pushes the page.
  useEffect(() => {
    const element = composerRef.current;
    if (!element) return;
    if (!input) {
      element.style.height = "var(--composer-line)";
      return;
    }
    element.style.height = "auto";
    element.style.height = `${element.scrollHeight}px`;
  }, [input]);
  // A disabled textarea drops keyboard focus, so a typed next prompt would be
  // lost. Return focus when a turn re-enables the composer, unless the user has
  // moved to another control in the meantime.
  const wasComposerEnabled = useRef(composerEnabled);
  useEffect(() => {
    const wasEnabled = wasComposerEnabled.current;
    wasComposerEnabled.current = composerEnabled;
    if (!composerEnabled || wasEnabled) return;
    const active = document.activeElement;
    if (active === document.body || active === composerRef.current)
      composerRef.current?.focus();
  }, [composerEnabled]);
  if (sessionNotFound) {
    return (
      <Page title={ui.sessionNotFound} focusKey={sessionId}>
        <p>
          <a href="#/">{ui.backToSessions}</a>
        </p>
      </Page>
    );
  }
  const taskLinks = sessionData ? (
    <LinkedTaskLinks
      api={api}
      connection={connection}
      sessionId={sessionId}
      session={sessionData}
      workspaceId={projectWorkspaceId(connection)}
      panelBoardAvailable={panelTabs.some((tab) => tab.id === "board")}
    />
  ) : null;
  const headerActions = (
    <div className="page-actions">
      {sessionData?.lineage && (
        <a
          className="chip"
          href={routeHref({
            name: "session",
            sessionId: sessionData.lineage.parent_session_id,
          })}
        >
          {ui.parentSession}
        </a>
      )}
      {assignment && (
        <output className="chip">
          {ui.assignmentStatus[assignment.status]}
        </output>
      )}
      {assignment?.status === "active" && (
        <Button
          type="button"
          disabled={stoppingAssignment}
          onClick={() => void stopAssignment()}
        >
          {ui.stopAssignment}
        </Button>
      )}
      {groupSession
        ? agentMemberships.map((participant) => {
            const label =
              participant.display_name ??
              participantAgentLabels.get(participant.agent_id ?? "") ??
              participant.agent_id ??
              participant.id;
            const isResponder = selectedRecipients.includes(participant.id);
            return (
              <span
                key={participant.id}
                className={`chip agent-chip${isResponder ? "" : " agent-chip-disabled"}`}
                title={`${ui.agent}: ${label}${isResponder ? "" : " (off)"}`}
              >
                {label}
                {!isResponder && <span className="agent-chip-state">off</span>}
              </span>
            );
          })
        : agentLabel && (
            <span
              className="chip agent-chip"
              title={`${ui.agent}: ${agentLabel}`}
            >
              {agentLabel}
            </span>
          )}
      {sessionData?.project_id ? (
        project.data ? (
          <>
            <a
              className="chip project-chip-link"
              href={routeHref({
                name: "project-workspace",
                projectId: sessionData.project_id,
              })}
              title={ui.project}
            >
              {project.data.name}
            </a>
            {taskLinks}
            {panelTabs.length > 0 && (
              <button
                ref={panelToggleRef}
                type="button"
                className="chip project-board-link"
                aria-expanded={panelOpen}
                title={panelOpen ? ui.closeSessionPanel : ui.openSessionPanel}
                aria-label={
                  panelOpen ? ui.closeSessionPanel : ui.openSessionPanel
                }
                onClick={panelOpen ? closePanel : openPanel}
              >
                <PanelRight size={14} aria-hidden="true" />
              </button>
            )}
          </>
        ) : project.isError ? (
          <>
            <output className="chip">{ui.projectUnavailable}</output>
            {taskLinks}
          </>
        ) : (
          taskLinks
        )
      ) : (
        taskLinks
      )}
      {sessionData && (
        <>
          <span>{formatMessageCount(sessionData.message_count)}</span>
          <span>{formatLastActivity(sessionData.updated_at)}</span>
        </>
      )}
      {sessionData && hasPendingChangePlan && (
        <button
          title={ui.pendingChangePlan}
          type="button"
          className="chip pending-plan-chip"
          onClick={() => changePlanSectionRef.current?.focus()}
        >
          {ui.pendingChangePlan}
        </button>
      )}
      <Menu.Root>
        <Menu.Trigger asChild>
          <button
            title={ui.moreActions}
            ref={moreActionsRef}
            type="button"
            className="icon-btn"
            aria-label={ui.moreActions}
          >
            <span aria-hidden="true">···</span>
          </button>
        </Menu.Trigger>
        <Menu.Content
          onCloseAutoFocus={(event) => {
            if (detailsOpen) {
              event.preventDefault();
              detailsCloseRef.current?.focus();
            }
          }}
        >
          {groupSession && (
            <Menu.Item
              onSelect={() => {
                setRespondersOpen(true);
                void session.refetch();
              }}
            >
              Responders
            </Menu.Item>
          )}
          {!assignment && (
            <Menu.Item onSelect={() => titleEditor.current?.startEditing()}>
              {ui.rename}
            </Menu.Item>
          )}
          {sessionData && (
            <Menu.Item onSelect={() => void copySessionId(sessionData.id)}>
              {ui.copySessionId}
            </Menu.Item>
          )}
          <Menu.Item
            onSelect={() => {
              setDetailsOpen(true);
              void session.refetch();
            }}
          >
            {ui.details}
          </Menu.Item>
          {sessionData && (
            <Menu.Item onSelect={() => requestDelete()}>{ui.delete}</Menu.Item>
          )}
        </Menu.Content>
      </Menu.Root>
      {respondersOpen && (
        <Dialog.Root open={respondersOpen} onOpenChange={setRespondersOpen}>
          <Dialog.Portal>
            <Dialog.Overlay className="ui-dialog-overlay" />
            <Dialog.Content className="ui-dialog responders-dialog">
              <Dialog.Title className="ui-dialog-title">
                Responders
              </Dialog.Title>
              <Dialog.Description className="ui-dialog-description">
                Choose which agents answer your next message.
              </Dialog.Description>
              <fieldset className="responders-list">
                <legend>Responders</legend>
                {agentMemberships.map((participant) => {
                  const label =
                    participant.display_name ??
                    participantAgentLabels.get(participant.agent_id ?? "") ??
                    participant.agent_id ??
                    participant.id;
                  return (
                    <label key={participant.id}>
                      <input
                        type="checkbox"
                        checked={selectedRecipients.includes(participant.id)}
                        disabled={Boolean(turnId)}
                        onChange={(event) =>
                          setSelectedRecipients((previous) =>
                            event.target.checked
                              ? [...previous, participant.id]
                              : previous.filter((id) => id !== participant.id),
                          )
                        }
                      />
                      {label}
                    </label>
                  );
                })}
              </fieldset>
              {session.data?.pending_turns?.length ? (
                <p>
                  Waiting:{" "}
                  {session.data.pending_turns
                    .map(
                      (item) =>
                        membershipLabelsMap.get(item.participant_id) ??
                        item.participant_id,
                    )
                    .join(", ")}
                </p>
              ) : null}
              {activeTurn.data?.participant_id ? (
                <p>
                  Answering:{" "}
                  {membershipLabelsMap.get(activeTurn.data.participant_id) ??
                    activeTurn.data.participant_id}
                </p>
              ) : null}
              {session.data?.cancelled_turns?.length ? (
                <p>
                  Cancelled before starting:{" "}
                  {session.data.cancelled_turns
                    .map(
                      (item) =>
                        membershipLabelsMap.get(item.participant_id) ??
                        item.participant_id,
                    )
                    .join(", ")}
                </p>
              ) : null}
              <FormActions
                optOut={
                  <Dialog.Close asChild>
                    <Button>{ui.close}</Button>
                  </Dialog.Close>
                }
              />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      {detailsOpen && (
        <div
          className="ui-popover conversation-details-panel"
          role="dialog"
          aria-label={ui.details}
          onKeyDown={(event) => {
            if (event.key === "Escape") closeDetails();
          }}
        >
          <button
            title={ui.closeDetails}
            ref={detailsCloseRef}
            type="button"
            className="conversation-details-close"
            onClick={closeDetails}
          >
            {ui.closeDetails}
          </button>
          <ConversationDetails
            session={sessionData}
            onCopySessionId={copySessionId}
          />
        </div>
      )}
      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={ui.deleteConfirm}
        description={
          deletionPreview && deletionPreview.session_count > 1
            ? ui.deleteSessionTree(deletionPreview.session_count)
            : ui.deleteConversation
        }
        cancelLabel={ui.cancel}
        confirmLabel={ui.delete}
        onConfirm={() => {
          if (sessionData) {
            void removeSession(sessionData.id, deletionPreview?.confirmation);
            setConfirmOpen(false);
          }
        }}
      />
    </div>
  );
  return (
    <Page
      title={
        assignment ? (
          sessionData?.title || ui.delegatedAssignment
        ) : (
          <EditableTitle
            ref={titleEditor}
            session={sessionData}
            api={api}
            client={cache}
            onSave={() => {
              /* Title saved by the editor; header derives from session query. */
            }}
          />
        )
      }
      actions={headerActions}
      panel={
        panelOpen && activePanelTab ? (
          legacyPanelPending ? (
            <aside className="session-panel" aria-label={ui.sessionPanel}>
              <output>{ui.loadingProjectBoardCard}</output>
            </aside>
          ) : (
            <SessionPanel
              tabs={displayedPanelTabs}
              activeTab={activePanelTab}
              onSelectTab={selectPanelTab}
              onClose={closePanel}
            />
          )
        ) : undefined
      }
      focusKey={sessionId}
      contentRef={contentRef}
      contentLabel={ui.chatTranscript}
      className={scroll.following ? "chat-page chat-following" : "chat-page"}
      footer={
        assignment || (delegationSupported && !sessionData) ? undefined : (
          <div className="composer">
            {!scroll.following && (
              <IconButton
                ref={jumpButtonRef}
                className="chat-jump-down"
                label={
                  scroll.dividerVisited
                    ? ui.jumpToChatEnd
                    : ui.jumpToNewMessages
                }
                onClick={() => scroll.jumpToLatest(dividerRef.current)}
              >
                <ArrowDown size={18} aria-hidden="true" />
              </IconButton>
            )}
            <div className="composer-input">
              {commandPicker.menu}
              <textarea
                {...commandPicker.inputProps}
                ref={composerRef}
                rows={1}
                data-autofocus
                aria-label={ui.message}
                value={input}
                disabled={!composerEnabled}
                onChange={(e) => {
                  commandPicker.onEdit();
                  setInput(e.target.value);
                  setComposerCursor(
                    e.target.selectionStart || e.target.value.length,
                  );
                  setMentionChoice(0);
                  setMentionDismissed(false);
                }}
                onKeyDown={(e) => {
                  commandPicker.onKeyDown(e);
                  if (!e.defaultPrevented && mentionOptions.length) {
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      setMentionChoice(
                        (choice) =>
                          (choice +
                            (e.key === "ArrowDown"
                              ? 1
                              : mentionOptions.length - 1)) %
                          mentionOptions.length,
                      );
                    } else if (e.key === "Escape") {
                      e.preventDefault();
                      setMentionDismissed(true);
                    } else if (e.key === "Tab" || e.key === "Enter") {
                      e.preventDefault();
                      const chosen = mentionOptions[mentionChoice];
                      const end = composerCursor;
                      const next = `${input.slice(0, mentionStart)}@${chosen} ${input.slice(end)}`;
                      setInput(next);
                      const caret = mentionStart + chosen.length + 2;
                      setComposerCursor(caret);
                      requestAnimationFrame(() =>
                        composerRef.current?.setSelectionRange(caret, caret),
                      );
                    }
                  }
                  if (
                    !e.defaultPrevented &&
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              {mentionOptions.length > 0 && (
                <div
                  className="mention-suggestions"
                  role="listbox"
                  aria-label="Mention participants"
                >
                  {mentionOptions.map((name, index) => (
                    <button
                      title={ui.mentionParticipant(name)}
                      type="button"
                      role="option"
                      aria-selected={index === mentionChoice}
                      key={name}
                      onMouseDown={(event) => event.preventDefault()}
                      onClick={() => {
                        const next = `${input.slice(0, mentionStart)}@${name} ${input.slice(composerCursor)}`;
                        const caret = mentionStart + name.length + 2;
                        setInput(next);
                        setComposerCursor(caret);
                        requestAnimationFrame(() =>
                          composerRef.current?.setSelectionRange(caret, caret),
                        );
                      }}
                    >
                      @{name}
                    </button>
                  ))}
                </div>
              )}
              <div
                className={
                  branching
                    ? "composer-actions composer-actions-branching"
                    : "composer-actions"
                }
              >
                {turnId ? (
                  <TooltipProvider>
                    <ChatStopButton onClick={() => void stop()} />
                    {groupSession && (
                      <Tooltip text={ui.stopAll}>
                        <Button
                          variant="secondary"
                          className="chat-action-icon"
                          onClick={() => void stopAll()}
                          disabled={
                            !activeTurn.data?.user_message_id && !pending?.id
                          }
                          aria-label={ui.stopAll}
                          title={ui.stopAll}
                        >
                          {/* Google Material Symbols: Filter None (Outlined, Apache-2.0). */}
                          <svg
                            width="24"
                            height="24"
                            viewBox="0 -960 960 960"
                            fill="currentColor"
                            aria-hidden="true"
                          >
                            <path d="M320-240q-33 0-56.5-23.5T240-320v-480q0-33 23.5-56.5T320-880h480q33 0 56.5 23.5T880-800v480q0 33-23.5 56.5T800-240H320Zm0-80h480v-480H320v480ZM160-80q-33 0-56.5-23.5T80-160v-560h80v560h560v80H160Zm160-720v480-480Z" />
                          </svg>
                        </Button>
                      </Tooltip>
                    )}
                  </TooltipProvider>
                ) : (
                  <ChatSubmissionActions
                    label={ui.send}
                    onSubmit={() => void send()}
                    disabled={
                      scenarioRunning ||
                      !input.trim() ||
                      sending ||
                      (groupSession && !selectedRecipients.length)
                    }
                    branch={
                      branching
                        ? {
                            label: ui.sendInNewBranch,
                            onSubmit: () => {
                              if (composerEnabled && input.trim())
                                void submitBranch({
                                  kind: "text",
                                  text: input,
                                });
                            },
                          }
                        : undefined
                    }
                  />
                )}
              </div>
            </div>
            <div className="composer-chip">
              <StatusDot
                className="chat-follow-status"
                status={scroll.following ? "ok" : "unknown"}
                label={
                  scroll.following
                    ? ui.chatAutoScrollOn
                    : ui.chatAutoScrollPaused
                }
              />
              <Menu.Root>
                <Menu.Trigger asChild>
                  <button
                    title={`${ui.turnBackend}: ${backend || ui.sessionDefault}`}
                    type="button"
                    className="chip"
                    aria-label={`${ui.turnBackend}: ${backend || ui.sessionDefault}`}
                  >
                    {backend || ui.sessionDefault}
                  </button>
                </Menu.Trigger>
                <Menu.Content>
                  <Menu.Item onSelect={() => setBackend("")}>
                    {ui.sessionDefault}
                  </Menu.Item>
                  {orderCatalog(backends.data ?? []).map((item) => (
                    <Menu.Item
                      key={item.id}
                      onSelect={() => setBackend(item.id)}
                    >
                      {item.id}
                    </Menu.Item>
                  ))}
                </Menu.Content>
              </Menu.Root>
            </div>
          </div>
        )
      }
    >
      <span className="sr-only" aria-live="polite">
        {[announcement, userInput.announcement].filter(Boolean).join(" ")}
      </span>
      {problem && <ProblemNotice problem={problem} />}
      {pendingApprovalRequests
        .filter(
          (item) =>
            !isArtifactApproval(item) &&
            !isBoardEditApproval(item) &&
            !isRelationApproval(item),
        )
        .map((item) => (
          <section
            className="question-card"
            aria-label="Tool approval request"
            key={item.id}
          >
            <h2>Allow {item.tool_name}?</h2>
            <p>
              Requested by{" "}
              {membershipLabelsMap.get(item.participant_id) ??
                item.participant_id}
              . This call is waiting for your decision.
            </p>
            <FormActions
              optOut={
                <ActionButton
                  icon={<X size={16} />}
                  onClick={() => void answerToolApproval(item.id, "deny")}
                >
                  {ui.denyToolApproval}
                </ActionButton>
              }
            >
              <ActionButton
                icon={<Check size={16} />}
                variant="primary"
                onClick={() => void answerToolApproval(item.id, "allow_once")}
              >
                {ui.allowToolOnce}
              </ActionButton>
              {item.eligible_for_reuse && (
                <ActionButton
                  icon={<CheckCheck size={16} />}
                  onClick={() =>
                    void answerToolApproval(item.id, "allow_in_session")
                  }
                >
                  {ui.allowToolInChat}
                </ActionButton>
              )}
            </FormActions>
          </section>
        ))}
      {boardEditHistoryError && (
        <p role="alert">
          {boardEditHistoryError}{" "}
          <button
            title={ui.retry}
            type="button"
            onClick={() => void reconcileToolApprovals()}
          >
            {ui.retry}
          </button>
        </p>
      )}
      {approvalsQuery.data?.length ? (
        <section aria-label="Active tool approvals">
          <h2>Active approvals</h2>
          <ul>
            {approvalsQuery.data.map((item) => (
              <li key={item.id}>
                {item.tool_name}{" "}
                <Button
                  variant="secondary"
                  onClick={() => void revokeToolApproval(item.id)}
                >
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {error && (
        <p role="alert">
          {error}{" "}
          <button
            title={ui.retry}
            type="button"
            onClick={() => {
              messages.refetch();
              session.refetch();
              void userInput.discover();
            }}
          >
            {ui.retry}
          </button>
        </p>
      )}
      {!interactiveRequest && userInput.error && (
        <p role="alert">
          {userInput.error}{" "}
          <button
            title={ui.retry}
            type="button"
            onClick={() => {
              messages.refetch();
              session.refetch();
            }}
          >
            {ui.retry}
          </button>
        </p>
      )}
      {userInput.loadError && (
        <p role="alert">
          {userInput.loadError}{" "}
          <button
            title={ui.retry}
            type="button"
            onClick={() => {
              void userInput.discover();
              session.refetch();
            }}
          >
            {ui.retry}
          </button>
        </p>
      )}
      {waitingForUser && (
        <output className="waiting-for-user">{ui.waitingForUser}</output>
      )}
      {supportsChangePlanReview(connection) && pendingChangePlans.isError && (
        <p role="alert">
          {ui.loadPendingChangePlansError}{" "}
          <button
            title={ui.retry}
            type="button"
            onClick={() => void pendingChangePlans.refetch()}
          >
            {ui.retry}
          </button>
        </p>
      )}
      <div className="transcript" ref={transcriptRef}>
        {scenario && (
          <section
            className="board-form ideas-progress"
            aria-label={
              scenario.review
                ? ui.reviewResult
                : scenario.debate
                  ? ui.debateResult
                  : ui.ideasResult
            }
          >
            {scenario.review ? (
              <ReviewProgress
                api={api}
                connection={connection}
                projectId={session.data?.project_id}
                sessionId={sessionId}
                scenario={scenario}
                reviewSupported={reviewSupported}
                onStop={() => void stopAll()}
              />
            ) : scenario.debate ? (
              <DebateProgress
                api={api}
                connection={connection}
                projectId={session.data?.project_id}
                sessionId={sessionId}
                scenario={scenario}
                debateSupported={debateSupported}
                onStop={() => void stopAll()}
              />
            ) : (
              <>
                {scenario.status === "running" && (
                  <div className="scenario-progress-line">
                    <output>
                      {ui.ideasRunning(
                        ui.boardTaskType(scenario.phase),
                        scenario.completed_steps,
                        scenario.total_steps,
                        scenario.failure_count,
                      )}
                    </output>
                    <ChatStopButton onClick={() => void stopAll()} />
                  </div>
                )}
                {scenario.status === "failed" && (
                  <output>
                    {scenario.phase === "proposal" &&
                    scenario.completed_steps === scenario.total_steps
                      ? ui.ideasNoProposals
                      : ui.ideasFailed}
                  </output>
                )}
                {scenario.status === "cancelled" && (
                  <output>{ui.ideasCancelled}</output>
                )}
              </>
            )}
            {scenario.status === "completed" && scenario.result_id && (
              <ScenarioResult
                api={api}
                workspaceId={projectWorkspaceId(connection)}
                projectId={session.data?.project_id}
                resultId={scenario.result_id}
                kindHint={
                  scenario.review
                    ? "review"
                    : scenario.debate
                      ? "debate"
                      : "ideas"
                }
              />
            )}
          </section>
        )}

        {sessionCommands.historyError && (
          <p role="alert">
            {ui.loadCommandHistoryError}
            <button
              title={ui.retry}
              type="button"
              onClick={() => sessionCommands.retry()}
            >
              {ui.retry}
            </button>
          </p>
        )}
        {messages.isError && (
          <p role="alert">
            {ui.loadMessagesErrorFull}
            <button
              title={ui.retry}
              type="button"
              onClick={() => messages.refetch()}
            >
              {ui.retry}
            </button>
          </p>
        )}
        {backendErrorCapability && backendErrors.isError && (
          <p role="alert">
            {ui.loadBackendErrorsError}{" "}
            <button
              title={ui.retry}
              type="button"
              onClick={() => void backendErrors.refetch()}
            >
              {ui.retry}
            </button>
          </p>
        )}
        {messages.isPending ? (
          <p>{ui.loadingMessages}</p>
        ) : entries.length === 0 && systemCommands.length === 0 ? (
          <p>{ui.noMessages}</p>
        ) : null}
        {dividerLocation?.row === -1 && divider}
        {timeline.map((entry, row) => {
          const location =
            dividerLocation?.row === row ? dividerLocation : undefined;
          const dividerAfterRow =
            location && !location.afterCall ? divider : null;
          if (entry.kind === "command")
            return (
              <Fragment key={`command-${entry.command.invocation_id}`}>
                <SystemCommandRow command={entry.command} />
                {dividerAfterRow}
              </Fragment>
            );
          const { message, showHeading, thinkingActive } = entry;
          return (
            <Fragment key={message.id}>
              {message.role === "user" &&
                message.delegation &&
                message.delegation.child_session_id !== sessionId && (
                  <a
                    href={routeHref({
                      name: "session",
                      sessionId: message.delegation.child_session_id,
                    })}
                  >
                    {ui.openAssignment}
                  </a>
                )}
              <TranscriptMessage
                message={message}
                mentionNames={mentionRosterNames}
                mentionsEnabled={mentionsEnabled}
                questions={questionPlan.byMessage.get(message.id)}
                questionNodes={questionNodes(message)}
                approvalNodes={boardEditNodes(message)}
                sourceLabel={agentLabel || undefined}
                showAuthorHeading={showHeading}
                authorLabel={
                  message.participant_id
                    ? membershipLabelsMap.get(message.participant_id) ||
                      (message.author
                        ? participantLabelsMap.get(message.author.id)
                        : undefined)
                    : message.author
                      ? participantLabelsMap.get(message.author.id)
                      : undefined
                }
                callLabel={resultCallLabels.get(message.id)}
                templateCommand={templateCommands.get(message.id)}
                thinkingActive={thinkingActive}
                dividerAfterCall={
                  location?.afterCall
                    ? { id: location.afterCall, divider }
                    : undefined
                }
              />
              {errorsAfterMessage.get(message.id)?.map((failure) => (
                <BackendErrorRow
                  key={failure.turn_id}
                  failure={failure}
                  participantLabel={
                    failure.participant_id
                      ? membershipLabelsMap.get(failure.participant_id)
                      : undefined
                  }
                />
              ))}
              {dividerAfterRow}
            </Fragment>
          );
        })}
        {unplacedErrors.map((failure) => (
          <BackendErrorRow
            key={failure.turn_id}
            failure={failure}
            unknownPosition
            participantLabel={
              failure.participant_id
                ? membershipLabelsMap.get(failure.participant_id)
                : undefined
            }
          />
        ))}
        {boardEditPlan.unplaced.map((entry) => boardEditNode(entry))}
        {!placement && interactiveNode}
        {draft.terminal?.status === "failed" &&
          draft.terminal.reason !== "backend_error" && (
            <p role="alert">
              {draft.terminal.reason}: {draft.terminal.detail}
            </p>
          )}
        {draft.terminal?.status === "cancelled" && <p>{ui.cancelled}</p>}
        {sessionData && supportsChangePlanReview(connection) && (
          <SessionChangePlans
            key={`${changePlanScope(connection)}/${sessionId}`}
            api={planApi}
            connection={connection}
            sessionId={sessionId}
            pending={pendingChangePlans.data}
            participantLabels={
              new Map(
                sessionData.participants
                  ?.filter((participant) => participant.kind === "agent")
                  .map((participant) => [participant.id, participant.label]),
              )
            }
            onUnauthorized={onUnauthorized}
            sectionRef={changePlanSectionRef}
          />
        )}
      </div>
    </Page>
  );
}
