import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownToLine,
  ArrowUp,
  Bot,
  ChevronRight,
  Copy,
  FileText,
  Lightbulb,
  Wrench,
} from "lucide-react";
import {
  Fragment,
  forwardRef,
  type ReactNode,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { streamTurn } from "../../api/stream";
import { Page } from "../../app/Page";
import { MarkdownText } from "../../components/MarkdownText";
import { ConfirmDialog, Menu } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import {
  changePlanScope,
  supportsChangePlanReview,
  useChangePlanApi,
  usePendingChangePlans,
} from "../changePlans/queries";
import { SessionChangePlans } from "../changePlans/SessionChangePlans";
import type { ConnectionInfo } from "../connection/Connection";
import { useProject } from "../projects/useProjects";
import {
  formatLastActivity,
  formatMessageCount,
} from "../sessions/sessionFormat";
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
  type DraftStep,
  type DraftTool,
  type Event,
  emptyTurn,
  reduceTurn,
  type TurnState,
} from "./turnReducer";
import {
  ASK_USER_TOOL_NAME,
  parseAskUserArguments,
  parseAskUserResult,
} from "./userInput";
import { useSessionCommands } from "./useSessionCommands";
import { useUserInput } from "./useUserInput";

type Message = components["schemas"]["Message"];
type Author = components["schemas"]["Author"];

/**
 * The local viewer's identity. The server owns author assignment, so this only
 * fills the optimistic placeholder shown until the real message arrives.
 */
const VIEWER: Author = { kind: "human", id: "local-human" };

function authorsEqual(a?: Author, b?: Author): boolean {
  return Boolean(a && b && a.kind === b.kind && a.id === b.id);
}

function formatToolResult(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}

type ContentBlock =
  | { key: string; kind: "text"; text: string }
  | { key: string; kind: "reasoning"; text: string }
  | { key: string; kind: "unknown"; type: string };

/** Where the one actionable question card renders in the transcript. */
type Placement =
  | { kind: "message"; messageId: string; callId: string }
  | { kind: "draft"; id: string }
  | { kind: "tail" }
  | null;

/**
 * Group message content into renderable blocks.
 *
 * Consecutive text parts are joined into one block without inserting
 * whitespace, so a reply that arrived in fragments renders as a single
 * paragraph rather than a run of separate ones. Explicit Markdown paragraph
 * breaks inside the joined text are preserved. Reasoning and any non-text
 * typed part are boundaries: text runs never join across them, keeping
 * reasoning disclosures and typed structure intact.
 */
function contentBlocks(content: Message["content"]): ContentBlock[] {
  const blocks: ContentBlock[] = [];
  let textRun = "";
  let textStart = 0;
  const flush = () => {
    if (textRun) {
      blocks.push({ key: `text-${textStart}`, kind: "text", text: textRun });
      textRun = "";
    }
  };
  for (const [partIndex, part] of content.entries()) {
    if (part.type === "text" && typeof part.text === "string") {
      if (!textRun) textStart = partIndex;
      textRun += part.text;
    } else if (part.type === "reasoning" && typeof part.text === "string") {
      flush();
      blocks.push({
        key: `reasoning-${partIndex}`,
        kind: "reasoning",
        text: part.text,
      });
    } else {
      flush();
      blocks.push({
        key: `unknown-${partIndex}`,
        kind: "unknown",
        type: part.type,
      });
    }
  }
  flush();
  return blocks;
}

/**
 * Group persisted messages into transcript contributions.
 *
 * Consecutive assistant messages by the same author form one contribution
 * with a single author heading. Tool results belong to the current agent
 * contribution and do not start a new heading. A user message or any other
 * role starts a fresh contribution.
 */
function buildTranscriptGroups(messages: Message[]) {
  const groups: Array<{ author?: Author; messages: Message[] }> = [];
  let current: { author?: Author; messages: Message[] } | null = null;
  for (const message of messages) {
    if (message.role === "assistant") {
      if (current?.author && authorsEqual(current.author, message.author)) {
        current.messages.push(message);
      } else {
        if (current) groups.push(current);
        current = { author: message.author, messages: [message] };
      }
    } else if (message.role === "tool") {
      if (current) {
        current.messages.push(message);
      } else {
        groups.push({ author: undefined, messages: [message] });
      }
    } else {
      if (current) groups.push(current);
      current = null;
      groups.push({ author: undefined, messages: [message] });
    }
  }
  if (current) groups.push(current);
  return groups;
}

function buildTranscriptTimeline(
  messages: Message[],
  commands: SystemInvocation[],
) {
  const timeline: (
    | { kind: "command"; command: SystemInvocation }
    | { kind: "message"; message: Message; heading?: Author; grouped: boolean }
  )[] = [];
  let next = 0;
  for (const group of buildTranscriptGroups(messages)) {
    for (const [index, message] of group.messages.entries()) {
      while (
        message.created_at &&
        commands[next] &&
        compareAdmissionTime(commands[next].created_at, message.created_at) < 0
      ) {
        timeline.push({ kind: "command", command: commands[next++] });
      }
      timeline.push({
        kind: "message",
        message,
        heading: index === 0 ? group.author : undefined,
        grouped: Boolean(group.author),
      });
    }
  }
  for (const command of commands.slice(next))
    timeline.push({ kind: "command", command });
  return timeline;
}

export function TranscriptMessage({
  message,
  questions,
  questionNodes,
  sourceLabel,
  showAuthorHeading = true,
  authorLabel,
  callNames,
  templateCommand,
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
  /** Participant label attributed on rendered question cards. */
  sourceLabel?: string;
  /** Whether to render the author heading. Grouped contributions show it once. */
  showAuthorHeading?: boolean;
  /** Resolved display label for the message author, used in author headings. */
  authorLabel?: string;
  /** Call id -> call name, so tool results identify their matching call. */
  callNames?: Map<string, string>;
  templateCommand?: TemplateProvenance;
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
        <TranscriptAuthorHeading author={author} label={authorLabel} />
      )}
      {template ? (
        <TemplateCommandContent command={template} text={text} />
      ) : message.role === "assistant" ? (
        contentBlocks(message.content).map((block) =>
          block.kind === "reasoning" ? (
            <TranscriptThinking
              key={`${message.id}-${block.key}`}
              text={block.text}
            />
          ) : block.kind === "unknown" ? (
            <TranscriptUnknownPart
              key={`${message.id}-${block.key}`}
              type={block.type}
            />
          ) : (
            <TranscriptProse
              key={`${message.id}-${block.key}`}
              text={block.text}
            />
          ),
        )
      ) : message.role === "tool" ? (
        <>
          <TranscriptToolResult
            key={`${message.id}-text`}
            result={text}
            callName={callNames?.get(message.tool_call_id ?? "") ?? author?.id}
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
          ) : (
            <div
              key={`${message.id}-${block.key}`}
              className="transcript-block transcript-block-user"
            >
              <p>{block.text}</p>
            </div>
          ),
        )
      )}
      {message.role === "assistant" &&
        message.tool_calls?.map((call) => {
          const card = questions?.cards.get(call.id);
          if (card)
            return (
              <Fragment key={call.id}>
                <QuestionHistoryCard
                  questions={card.questions}
                  outcome={card.outcome}
                  sourceLabel={sourceLabel}
                />
              </Fragment>
            );
          if (questionNodes?.has(call.id))
            return (
              <Fragment key={call.id}>{questionNodes.get(call.id)}</Fragment>
            );
          return (
            <TranscriptToolCall
              key={call.id}
              name={call.name}
              arguments={call.arguments}
            />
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
  for (const key of ["path", "file", "target", "directory"]) {
    const value = args[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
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

/** Preview for the built-in exec result envelope produced by the server. */
function previewExecEnvelope(result: string): string | null {
  const lines = result.split("\n");
  const exitCode = lines[0].slice("exit_code=".length);
  const signal = lines
    .find((line) => line.startsWith("signal="))
    ?.slice("signal=".length);
  const timedOut = lines.some((line) => line.startsWith("timeout="));
  const stdoutStart = lines.indexOf("stdout:");
  const stderrStart = lines.indexOf("stderr:");
  const stdoutLines =
    stdoutStart >= 0
      ? lines.slice(
          stdoutStart + 1,
          stderrStart > stdoutStart ? stderrStart : undefined,
        )
      : [];
  const stdoutLine = stdoutLines.find(
    (line) => line.trim() && line !== "(empty)",
  );
  const failed =
    timedOut || signal !== undefined || (exitCode !== "" && exitCode !== "0");
  if (failed) {
    const outcome = timedOut
      ? "timeout"
      : signal !== undefined
        ? `signal ${signal}`
        : `exit ${exitCode}`;
    return stdoutLine ? `${outcome}: ${stdoutLine}` : outcome;
  }
  return stdoutLine ?? null;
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

function TranscriptProse({ text }: { text: string }) {
  return (
    <div className="transcript-block transcript-block-assistant">
      <MarkdownText value={text} />
    </div>
  );
}

function TranscriptToolCall({
  name,
  arguments: args,
}: {
  name: string;
  arguments?: Record<string, unknown>;
}) {
  const preview = previewToolCall(name, args);
  return (
    <TranscriptDisclosure
      icon={Wrench}
      title={ui.tool}
      label={preview ? `${name}: ${truncatePreview(preview)}` : name}
    >
      <pre>{JSON.stringify(args, null, 2)}</pre>
    </TranscriptDisclosure>
  );
}

function TranscriptToolResult({
  result,
  callName,
}: {
  result: string;
  callName?: string;
}) {
  const preview = previewToolResult(result);
  const label =
    callName && preview
      ? `${callName}: ${truncatePreview(preview)}`
      : callName || (preview ? truncatePreview(preview) : undefined);
  return (
    <TranscriptDisclosure
      icon={ArrowDownToLine}
      title={ui.toolResult}
      label={label}
    >
      <pre className="transcript-block transcript-block-tool">
        {formatToolResult(result)}
      </pre>
    </TranscriptDisclosure>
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
  onUnauthorized,
  onMissing,
}: {
  connection: ConnectionInfo;
  sessionId: string;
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
  const [pending, setPending] = useState<Message | null>(null);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);
  const contentRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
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
  const detailsCloseRef = useRef<HTMLButtonElement>(null);
  const moreActionsRef = useRef<HTMLButtonElement>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const titleEditor = useRef<{ startEditing: () => void } | null>(null);
  const session = useQuery({
    queryKey: ["session", sessionId],
    queryFn: async () => {
      const r = await api.GET("/sessions/{session_id}", {
        params: { path: { session_id: sessionId } },
      });
      if (!r.data) throw new ApiError(r.response.status, r.error);
      return r.data;
    },
  });
  const project = useProject(api, connection, session.data?.project_id ?? null);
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
    enabled: userInputEnabled,
    turnId,
  });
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
    if (session.data?.active_turn_id && !turnId)
      setTurnId(session.data.active_turn_id);
  }, [session.data?.active_turn_id, turnId]);
  useEffect(() => {
    if (!turnId) return;
    const controller = new AbortController();
    const path = { session_id: sessionId, turn_id: turnId };
    let expiredAttempts = 0;
    async function finish(outcome: string) {
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["messages", sessionId] }),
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
    onUnauthorized,
    userInputEnabled,
    onUserInputEvent,
    discoverUserInput,
  ]);
  async function removeSession(id: string) {
    setError("");
    setProblem(undefined);
    try {
      const result = await api.DELETE("/sessions/{session_id}", {
        params: { path: { session_id: id } },
      });
      if (!result.response.ok)
        result.response.status === 409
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
  function requestDelete() {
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
  async function send() {
    if (!input.trim() || turnId || sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    setAnnouncement("");
    setError("");
    setProblem(undefined);
    const text = input;
    const command = commandsEnabled && isSlashCommand(text);
    const options = {
      params: { path: { session_id: sessionId } },
      body: {
        text,
        ...(backend && !command ? { overrides: { backend_id: backend } } : {}),
      },
    };
    try {
      const r = commandInputApi
        ? await commandInputApi.POST("/v2/sessions/{session_id}/turns", options)
        : await api.POST("/sessions/{session_id}/turns", options);
      if (r.data) {
        setInput("");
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
        if (command && r.error) setProblem(r.error);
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
  const shown = messages.data || [];
  const systemCommands = sessionCommands.invocations
    .filter((entry) => entry.kind === "system")
    .sort((a, b) => compareAdmissionTime(a.created_at, b.created_at));
  const templateCommands = new Map(
    sessionCommands.invocations
      .filter((entry) => entry.kind === "template")
      .map((entry) => [entry.user_message_id, entry]),
  );
  const persistedIds = new Set(shown.map((message) => message.id));
  const sessionData = session.data;
  const hasPendingChangePlan =
    supportsChangePlanReview(connection) &&
    pendingChangePlans.data?.some((plan) => plan.session_id === sessionId);
  const backendId = sessionData?.agent?.backend_id;
  const agentParticipant = sessionData?.participants?.find(
    (participant) =>
      participant.kind === "agent" && participant.id === sessionData.agent_id,
  );
  const agentLabel = sessionData?.agent_id
    ? agentParticipant?.label || sessionData.agent_id
    : "";
  const participantLabelsMap = new Map(
    (sessionData?.participants ?? []).map((participant) => [
      participant.id,
      participant.label || participant.id,
    ]),
  );
  const storedMessages = messages.data;
  const questionPlan = useMemo(
    () => buildQuestionPlan(storedMessages ?? []),
    [storedMessages],
  );
  // Result labels identify their matching call by name, so persisted tool
  // messages resolve the call name from tool_call_id instead of the tool's
  // registry author identity (which differs for builtin tools).
  const callNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const message of storedMessages ?? []) {
      if (message.role !== "assistant") continue;
      for (const call of message.tool_calls ?? []) {
        map.set(call.id, call.name);
      }
    }
    return map;
  }, [storedMessages]);
  const interactiveRequest = userInput.pendingRequest;
  const waitingForUser =
    userInputEnabled &&
    Boolean(interactiveRequest || sessionData?.waiting_for_user);
  const closureKnown =
    Boolean(sessionData) && !sessionData?.active_turn_id && !turnId;
  const interactiveNode = interactiveRequest ? (
    <QuestionFormCard
      request={interactiveRequest}
      drafts={userInput.drafts}
      onDraftChange={userInput.setDraft}
      onSubmit={(answers) => void userInput.submit(interactiveRequest, answers)}
      onDismiss={() => void userInput.dismiss(interactiveRequest)}
      busy={userInput.busy}
      error={userInput.error}
      sourceLabel={agentLabel || undefined}
    />
  ) : null;
  // One actionable card per request, placed at the original call position
  // when it is identifiable and inline during recovery when it is not.
  const placement = ((): Placement => {
    if (!interactiveRequest) return null;
    const boundary = questionPlan.boundaries[0];
    if (boundary)
      return {
        kind: "message",
        messageId: boundary.messageId,
        callId: boundary.callId,
      };
    const draftBoundary = draft.tools.find(
      (tool) =>
        !draft.results.some((result) => result.id === tool.id) &&
        tool.name === ASK_USER_TOOL_NAME &&
        !questionPlan.knownCallIds.has(tool.id) &&
        parseAskUserArguments(tool.arguments) !== null,
    );
    if (draftBoundary) return { kind: "draft", id: draftBoundary.id };
    return { kind: "tail" };
  })();
  /** Card slots for one stored message's unresolved calls. */
  function questionNodes(
    message: Message,
  ): Map<string, ReactNode | null> | undefined {
    const info = questionPlan.byMessage.get(message.id);
    if (!info || info.boundaries.length === 0) return undefined;
    const nodes = new Map<string, ReactNode | null>();
    for (const boundary of info.boundaries) {
      const chosen =
        placement?.kind === "message" && placement.callId === boundary.callId;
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
  // Track rendered transcript growth so auto-scroll follows a live reply as its
  // text accumulates within a step, not only when new blocks appear.
  const transcriptSize =
    shown.length +
    systemCommands.reduce(
      (size, command) => size + (command.status === "running" ? 1 : 2),
      0,
    ) +
    (pending ? 1 : 0) +
    (interactiveRequest ? 1 : 0) +
    draft.order.length +
    draft.steps.reduce((n, s) => n + s.text.length + s.reasoning.length, 0);
  // One author heading per consecutive run of live steps by the same author.
  const liveBlocks: Array<{
    kind: "step" | "tool" | "tool-result";
    step?: DraftStep;
    stepIndex?: number;
    tool?: DraftTool;
    toolId?: string;
    showHeading?: boolean;
  }> = [];
  let lastStepAuthor: Author | undefined;
  for (const block of draft.order) {
    if (block.kind === "step") {
      const step = draft.steps[block.index];
      if (!step) continue;
      // A persisted message already shows this completed step.
      if (step.message?.id && persistedIds.has(step.message.id)) continue;
      liveBlocks.push({
        kind: "step",
        step,
        stepIndex: block.index,
        showHeading:
          !lastStepAuthor || !authorsEqual(lastStepAuthor, step.author),
      });
      lastStepAuthor = step.author;
    } else if (block.kind === "tool") {
      const tool = draft.tools.find((item) => item.id === block.id);
      if (!tool) continue;
      // The stored transcript already shows this call.
      if (questionPlan.knownCallIds.has(tool.id)) continue;
      liveBlocks.push({ kind: "tool", tool });
    } else {
      liveBlocks.push({ kind: "tool-result", toolId: block.toolId });
    }
  }
  // biome-ignore lint/correctness/useExhaustiveDependencies: Scrolling depends on rendered transcript content, not on the ref.
  useEffect(() => {
    const element = contentRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [transcriptSize, turnId]);
  // Auto-grow the composer from one line up to the shared maximum, then let
  // the textarea scroll internally so the footer never pushes the page.
  // biome-ignore lint/correctness/useExhaustiveDependencies: Re-measure whenever the composer text changes.
  useEffect(() => {
    const element = composerRef.current;
    if (!element || element.disabled) return;
    element.style.height = "auto";
    element.style.height = `${element.scrollHeight}px`;
  }, [input]);
  if (
    session.error instanceof ApiError &&
    session.error.problem?.code === "session_not_found"
  ) {
    return (
      <Page title={ui.sessionNotFound} focusKey={sessionId}>
        <p>
          <a href="#/">{ui.backToSessions}</a>
        </p>
      </Page>
    );
  }
  const headerActions = (
    <div className="page-actions">
      {backendId && (
        <span className="chip" title={`${ui.backend}: ${backendId}`}>
          {ui.backend} {backendId}
        </span>
      )}
      {agentLabel && (
        <span className="chip agent-chip" title={`${ui.agent}: ${agentLabel}`}>
          {ui.agent} {agentLabel}
        </span>
      )}
      {sessionData?.project_id &&
        (project.data ? (
          <span className="chip" title={`${ui.project}: ${project.data.name}`}>
            {ui.project} {project.data.name}
          </span>
        ) : project.isError ? (
          <output className="chip">{ui.projectUnavailable}</output>
        ) : null)}
      {sessionData && (
        <>
          <span>{formatMessageCount(sessionData.message_count)}</span>
          <span>{formatLastActivity(sessionData.updated_at)}</span>
        </>
      )}
      {sessionData && hasPendingChangePlan && (
        <button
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
          <Menu.Item onSelect={() => titleEditor.current?.startEditing()}>
            {ui.rename}
          </Menu.Item>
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
        description={ui.deleteConversation}
        cancelLabel={ui.cancel}
        confirmLabel={ui.delete}
        onConfirm={() => {
          if (sessionData) {
            removeSession(sessionData.id);
            setConfirmOpen(false);
          }
        }}
      />
    </div>
  );
  return (
    <Page
      title={
        <EditableTitle
          ref={titleEditor}
          session={sessionData}
          api={api}
          client={cache}
          onSave={() => {
            /* Title saved by the editor; header derives from session query. */
          }}
        />
      }
      actions={headerActions}
      focusKey={sessionId}
      contentRef={contentRef}
      footer={
        <div className="composer">
          <div className="composer-input">
            {commandPicker.menu}
            <textarea
              {...commandPicker.inputProps}
              ref={composerRef}
              rows={1}
              data-autofocus
              aria-label={ui.message}
              value={input}
              disabled={!!turnId || sending}
              onChange={(e) => {
                commandPicker.onEdit();
                setInput(e.target.value);
              }}
              onKeyDown={(e) => {
                commandPicker.onKeyDown(e);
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
            {turnId ? (
              <button
                type="button"
                className="composer-action composer-action-text"
                onClick={stop}
              >
                {ui.stop}
              </button>
            ) : (
              <button
                type="button"
                className="composer-action composer-action-icon"
                onClick={send}
                disabled={!input.trim() || sending}
                aria-label={ui.send}
              >
                {input.trim() ? (
                  <ArrowUp size={16} strokeWidth={1.5} aria-hidden="true" />
                ) : null}
              </button>
            )}
          </div>
          <div className="composer-chip">
            <Menu.Root>
              <Menu.Trigger asChild>
                <button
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
                {backends.data?.map((item) => (
                  <Menu.Item key={item.id} onSelect={() => setBackend(item.id)}>
                    {item.id}
                  </Menu.Item>
                ))}
              </Menu.Content>
            </Menu.Root>
          </div>
        </div>
      }
    >
      <span className="sr-only" aria-live="polite">
        {[announcement, userInput.announcement].filter(Boolean).join(" ")}
      </span>
      {problem && <ProblemNotice problem={problem} />}
      {error && (
        <p role="alert">
          {error}{" "}
          <button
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
            type="button"
            onClick={() => void pendingChangePlans.refetch()}
          >
            {ui.retry}
          </button>
        </p>
      )}
      <div className="transcript">
        {sessionCommands.historyError && (
          <p role="alert">
            {ui.loadCommandHistoryError}
            <button type="button" onClick={() => sessionCommands.retry()}>
              {ui.retry}
            </button>
          </p>
        )}
        {messages.isError && (
          <p role="alert">
            {ui.loadMessagesErrorFull}
            <button type="button" onClick={() => messages.refetch()}>
              {ui.retry}
            </button>
          </p>
        )}
        {messages.isPending ? (
          <p>{ui.loadingMessages}</p>
        ) : shown.length === 0 && systemCommands.length === 0 && !pending ? (
          <p>{ui.noMessages}</p>
        ) : null}
        {buildTranscriptTimeline(shown, systemCommands).map((entry) => {
          if (entry.kind === "command")
            return (
              <SystemCommandRow
                key={`command-${entry.command.invocation_id}`}
                command={entry.command}
              />
            );
          const { message: m, heading, grouped } = entry;
          return (
            <Fragment key={m.id}>
              {heading && (
                <TranscriptAuthorHeading
                  author={heading}
                  label={participantLabelsMap.get(heading.id)}
                />
              )}
              <TranscriptMessage
                message={m}
                questions={questionPlan.byMessage.get(m.id)}
                questionNodes={questionNodes(m)}
                sourceLabel={agentLabel || undefined}
                showAuthorHeading={!grouped}
                authorLabel={
                  m.author ? participantLabelsMap.get(m.author.id) : undefined
                }
                callNames={callNames}
                templateCommand={templateCommands.get(m.id)}
              />
            </Fragment>
          );
        })}
        {pending && !shown.some((m) => m.id === pending.id) && (
          <TranscriptMessage message={pending} />
        )}
        {turnId &&
          liveBlocks.map((block) => {
            if (block.kind === "step") {
              const step = block.step;
              if (!step) return null;
              return (
                <article
                  className="transcript-message transcript-message-assistant"
                  data-message-role="assistant"
                  key={`step-${block.stepIndex}`}
                >
                  {block.showHeading && (
                    <TranscriptAuthorHeading
                      author={step.author}
                      label={
                        step.author
                          ? participantLabelsMap.get(step.author.id)
                          : undefined
                      }
                    />
                  )}
                  {step.reasoning && (
                    <TranscriptThinking
                      text={step.reasoning}
                      pulsing={
                        block === liveBlocks.at(-1) &&
                        !step.message &&
                        !step.text &&
                        !draft.terminal &&
                        !waitingForUser
                      }
                    />
                  )}
                  {/* While streaming, show accumulated text or the waiting
                      placeholder; once the authoritative message arrives, show
                      its text and keep an empty step empty like history. */}
                  {step.message ? (
                    step.text ? (
                      <TranscriptProse text={step.text} />
                    ) : null
                  ) : (
                    <TranscriptProse text={step.text || ui.waiting} />
                  )}
                  {step.message?.role === "assistant" &&
                    step.message.generation && (
                      <TranscriptGenerationDetails
                        generation={step.message.generation}
                      />
                    )}
                </article>
              );
            }
            if (block.kind === "tool-result") {
              // A result at its own arrival position, associated with its call
              // by tool_call_id. Results without a matching call render as
              // standalone result rows.
              const tool = draft.tools.find((item) => item.id === block.toolId);
              const result = draft.results.find(
                (entry) => entry.id === block.toolId,
              );
              // Question results are rendered by their question cards.
              if (tool?.name === ASK_USER_TOOL_NAME) return null;
              return (
                <TranscriptToolResult
                  key={`tool-result-${block.toolId}`}
                  result={result?.result ?? ""}
                  callName={tool?.name}
                />
              );
            }
            const tool = block.tool;
            if (!tool) return null;
            // The stored transcript already shows this call.
            if (questionPlan.knownCallIds.has(tool.id)) return null;
            if (tool.name === ASK_USER_TOOL_NAME) {
              const questions = parseAskUserArguments(tool.arguments);
              if (questions) {
                const result = draft.results.find(
                  (entry) => entry.id === tool.id,
                );
                if (result) {
                  const outcome = parseAskUserResult(result.result);
                  if (outcome)
                    return (
                      <QuestionHistoryCard
                        key={`tool-${tool.id}`}
                        questions={questions}
                        outcome={outcome}
                        sourceLabel={agentLabel || undefined}
                      />
                    );
                } else if (
                  placement?.kind === "draft" &&
                  placement.id === tool.id
                ) {
                  return (
                    <Fragment key={`tool-${tool.id}`}>
                      {interactiveNode}
                    </Fragment>
                  );
                } else {
                  // Pending without its form: keep raw arguments hidden.
                  return null;
                }
              }
            }
            return (
              <TranscriptToolCall
                key={`tool-call-${tool.id}`}
                name={tool.name}
                arguments={tool.arguments}
              />
            );
          })}
        {placement?.kind === "tail" && interactiveNode}
        {draft.terminal?.status === "failed" && (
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
