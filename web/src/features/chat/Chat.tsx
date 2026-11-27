import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Copy } from "lucide-react";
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
import type { ConnectionInfo } from "../connection/Connection";
import { useProject } from "../projects/useProjects";
import {
  formatLastActivity,
  formatMessageCount,
} from "../sessions/sessionFormat";
import { QuestionFormCard, QuestionHistoryCard } from "./QuestionCard";
import { buildQuestionPlan, type MessageQuestions } from "./questionPlan";
import {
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
import { useUserInput } from "./useUserInput";

type Message = components["schemas"]["Message"];
type Author = components["schemas"]["Author"];

/**
 * The local viewer's identity. The server owns author assignment, so this only
 * fills the optimistic placeholder shown until the real message arrives.
 */
const VIEWER: Author = { kind: "human", id: "local-human" };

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

export function TranscriptMessage({
  message,
  questions,
  questionNodes,
  sourceLabel,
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
}) {
  if (questions?.hideResult) return null;
  const text = message.content
    .filter((p) => p.type === "text" && typeof p.text === "string")
    .map((p) => p.text as string)
    .join("");
  const generation =
    message.role === "assistant" ? message.generation : undefined;
  return (
    <article
      className={`transcript-message transcript-message-${message.role}`}
      data-message-role={message.role}
    >
      <strong>{message.role}</strong>
      {message.role === "assistant" ? (
        contentBlocks(message.content).map((block) =>
          block.kind === "reasoning" ? (
            <details
              key={`${message.id}-${block.key}`}
              className="transcript-block transcript-block-auxiliary"
            >
              <summary>{ui.thinking}</summary>
              {block.text}
            </details>
          ) : block.kind === "unknown" ? (
            <details
              key={`${message.id}-${block.key}`}
              className="transcript-block transcript-block-auxiliary"
            >
              <summary>{ui.unsupportedContent(block.type)}</summary>
            </details>
          ) : (
            <div
              key={`${message.id}-${block.key}`}
              className="transcript-block transcript-block-assistant"
            >
              <MarkdownText value={block.text} />
            </div>
          ),
        )
      ) : message.role === "tool" ? (
        <>
          {text && (
            <details className="transcript-block transcript-block-tool">
              <summary>{ui.toolResult}</summary>
              <pre>{formatToolResult(text)}</pre>
            </details>
          )}
          {contentBlocks(message.content)
            .filter((block) => block.kind === "unknown")
            .map((block) => (
              <details
                key={`${message.id}-${block.key}`}
                className="transcript-block transcript-block-auxiliary"
              >
                <summary>
                  {ui.unsupportedContent(
                    block.kind === "unknown" ? block.type : "unknown",
                  )}
                </summary>
              </details>
            ))}
        </>
      ) : (
        contentBlocks(message.content).map((block) =>
          block.kind === "unknown" ? (
            <details
              key={`${message.id}-${block.key}`}
              className="transcript-block transcript-block-auxiliary"
            >
              <summary>{ui.unsupportedContent(block.type)}</summary>
            </details>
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
            <details
              key={call.id}
              className="transcript-block transcript-block-auxiliary"
            >
              <summary>{ui.toolName(call.name)}</summary>
              <pre>{JSON.stringify(call.arguments, null, 2)}</pre>
            </details>
          );
        })}
      {generation && (
        <small className="transcript-block transcript-block-auxiliary">
          {[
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
            .join(" · ")}
        </small>
      )}
    </article>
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
    try {
      const r = await api.POST("/sessions/{session_id}/turns", {
        params: { path: { session_id: sessionId } },
        body: {
          text,
          ...(backend ? { overrides: { backend_id: backend } } : {}),
        },
      });
      if (r.data) {
        setInput("");
        setBackend("");
        setDraft(emptyTurn);
        if (r.data.user_message_id)
          setPending({
            id: r.data.user_message_id,
            role: "user",
            content: [{ type: "text", text }],
            author: VIEWER,
          });
        setTurnId(r.data.id);
      } else if (r.response.status === 409) {
        const current = await session.refetch();
        if (current.data?.active_turn_id) {
          setDraft(emptyTurn);
          setTurnId(current.data.active_turn_id);
        } else await messages.refetch();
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
  const persistedIds = new Set(shown.map((message) => message.id));
  const sessionData = session.data;
  const backendId = sessionData?.agent?.backend_id;
  const agentParticipant = sessionData?.participants?.find(
    (participant) =>
      participant.kind === "agent" && participant.id === sessionData.agent_id,
  );
  const agentLabel = sessionData?.agent_id
    ? agentParticipant?.label || sessionData.agent_id
    : "";
  const storedMessages = messages.data;
  const questionPlan = useMemo(
    () => buildQuestionPlan(storedMessages ?? []),
    [storedMessages],
  );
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
        tool.result === undefined &&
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
    (pending ? 1 : 0) +
    (interactiveRequest ? 1 : 0) +
    draft.order.length +
    draft.steps.reduce((n, s) => n + s.text.length + s.reasoning.length, 0);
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
            <textarea
              ref={composerRef}
              rows={1}
              data-autofocus
              aria-label={ui.message}
              value={input}
              disabled={!!turnId || sending}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (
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
      <div className="transcript">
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
        ) : shown.length === 0 && !pending ? (
          <p>{ui.noMessages}</p>
        ) : null}
        {shown.map((m) => (
          <TranscriptMessage
            key={m.id}
            message={m}
            questions={questionPlan.byMessage.get(m.id)}
            questionNodes={questionNodes(m)}
            sourceLabel={agentLabel || undefined}
          />
        ))}
        {pending && !shown.some((m) => m.id === pending.id) && (
          <TranscriptMessage message={pending} />
        )}
        {turnId &&
          draft.order.map((block) =>
            block.kind === "step"
              ? (() => {
                  const step = draft.steps[block.index];
                  if (!step) return null;
                  // A persisted message already shows this completed step.
                  if (step.message?.id && persistedIds.has(step.message.id))
                    return null;
                  return (
                    <article
                      className="transcript-message transcript-message-assistant"
                      data-message-role="assistant"
                      key={`step-${block.index}`}
                    >
                      <strong>{ui.assistant}</strong>
                      {step.reasoning && (
                        <details className="transcript-block transcript-block-auxiliary">
                          <summary>{ui.thinking}</summary>
                          {step.reasoning}
                        </details>
                      )}
                      <div className="transcript-block transcript-block-assistant">
                        <p>{step.text || ui.waiting}</p>
                      </div>
                    </article>
                  );
                })()
              : (() => {
                  const tool = draft.tools.find((item) => item.id === block.id);
                  if (!tool) return null;
                  // The stored transcript already shows this call.
                  if (questionPlan.knownCallIds.has(tool.id)) return null;
                  if (tool.name === ASK_USER_TOOL_NAME) {
                    const questions = parseAskUserArguments(tool.arguments);
                    if (questions) {
                      if (tool.result !== undefined) {
                        const outcome = parseAskUserResult(tool.result);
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
                    <details
                      key={`tool-${tool.id}`}
                      className="transcript-block transcript-block-auxiliary"
                    >
                      <summary>{ui.toolName(tool.name)}</summary>
                      <pre>{JSON.stringify(tool.arguments, null, 2)}</pre>
                      {tool.result !== undefined && (
                        <pre className="transcript-block transcript-block-tool">
                          {formatToolResult(tool.result)}
                        </pre>
                      )}
                    </details>
                  );
                })(),
          )}
        {placement?.kind === "tail" && interactiveNode}
        {draft.terminal?.status === "failed" && (
          <p role="alert">
            {draft.terminal.reason}: {draft.terminal.detail}
          </p>
        )}
        {draft.terminal?.status === "cancelled" && <p>{ui.cancelled}</p>}
      </div>
    </Page>
  );
}
