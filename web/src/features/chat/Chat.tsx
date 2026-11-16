import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { streamTurn } from "../../api/stream";
import { Page } from "../../app/Page";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  type Event,
  emptyTurn,
  reduceTurn,
  type TurnState,
} from "./turnReducer";

type Message = components["schemas"]["Message"];
function formatToolResult(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}
function MarkdownText({ value }: { value: string }) {
  return (
    <ReactMarkdown
      skipHtml
      components={{
        img: () => null,
        a: ({ href, children }) => (
          <a href={href} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
        ),
        pre: ({ children }) => (
          <div className="code-block">
            <button
              type="button"
              onClick={(event) => {
                void navigator.clipboard.writeText(
                  event.currentTarget.nextElementSibling?.textContent || "",
                );
              }}
            >
              {ui.copyCode}
            </button>
            <pre>{children}</pre>
          </div>
        ),
      }}
    >
      {value}
    </ReactMarkdown>
  );
}
export function TranscriptMessage({ message }: { message: Message }) {
  const text = message.content
    .filter((p) => p.type === "text" && typeof p.text === "string")
    .map((p) => p.text as string)
    .join("");
  const generation =
    message.role === "assistant" ? message.generation : undefined;
  return (
    <article>
      <strong>{message.role}</strong>
      {message.role === "assistant" ? (
        message.content.map((part, i) =>
          part.type === "reasoning" && typeof part.text === "string" ? (
            // biome-ignore lint/suspicious/noArrayIndexKey: Parts are immutable and have no contract identifiers.
            <details key={`${message.id}-${i}`}>
              <summary>{ui.thinking}</summary>
              {part.text}
            </details>
          ) : part.type === "text" && typeof part.text === "string" ? (
            // biome-ignore lint/suspicious/noArrayIndexKey: Parts are immutable and have no contract identifiers.
            <MarkdownText key={`${message.id}-${i}`} value={part.text} />
          ) : null,
        )
      ) : message.role === "tool" ? (
        <details>
          <summary>{ui.toolResult}</summary>
          <pre>{formatToolResult(text)}</pre>
        </details>
      ) : (
        <p>{text}</p>
      )}
      {message.role === "assistant" &&
        message.tool_calls?.map((call) => (
          <details key={call.id}>
            <summary>{ui.toolName(call.name)}</summary>
            <pre>{JSON.stringify(call.arguments, null, 2)}</pre>
          </details>
        ))}
      {generation && (
        <small>
          {[
            generation.backend_id,
            generation.model,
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
  const [announcement, setAnnouncement] = useState("");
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
          await new Promise((resolve) => setTimeout(resolve, 1000));
        }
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
  ]);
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
        setDraft(emptyTurn);
        if (r.data.user_message_id)
          setPending({
            id: r.data.user_message_id,
            role: "user",
            content: [{ type: "text", text }],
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
  const title = session.data?.title || ui.conversation;
  // biome-ignore lint/correctness/useExhaustiveDependencies: Scrolling depends on rendered transcript content, not on the ref.
  useEffect(() => {
    const element = contentRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [shown.length, pending, draft.order.length, turnId]);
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
  return (
    <Page
      title={title}
      focusKey={sessionId}
      contentRef={contentRef}
      footer={
        <div className="composer">
          <label>
            {ui.message}
            <textarea
              data-autofocus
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
          </label>
          <details>
            <summary>{ui.advanced}</summary>
            <label>
              {ui.turnBackend}
              <select
                value={backend}
                onChange={(e) => setBackend(e.target.value)}
              >
                <option value="">{ui.sessionDefault}</option>
                {backends.data?.map((item) => (
                  <option value={item.id} key={item.id}>
                    {item.id}
                  </option>
                ))}
              </select>
            </label>
          </details>
          {turnId ? (
            <button type="button" onClick={stop}>
              {ui.stop}
            </button>
          ) : (
            <button
              type="button"
              onClick={send}
              disabled={!input.trim() || sending}
            >
              {ui.send}
            </button>
          )}
        </div>
      }
    >
      <span className="sr-only" aria-live="polite">
        {announcement}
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
            }}
          >
            {ui.retry}
          </button>
        </p>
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
          <TranscriptMessage key={m.id} message={m} />
        ))}
        {pending && !shown.some((m) => m.id === pending.id) && (
          <TranscriptMessage message={pending} />
        )}
        {turnId &&
          draft.order.map((block) =>
            block.kind === "step"
              ? (() => {
                  const step = draft.steps.find(
                    (item) => item.step === block.step,
                  );
                  if (!step) return null;
                  return (
                    <article key={`step-${step.step}`}>
                      <strong>{ui.assistant}</strong>
                      {step.reasoning && (
                        <details>
                          <summary>{ui.thinking}</summary>
                          {step.reasoning}
                        </details>
                      )}
                      <p>{step.text || ui.waiting}</p>
                    </article>
                  );
                })()
              : (() => {
                  const tool = draft.tools.find((item) => item.id === block.id);
                  if (!tool) return null;
                  return (
                    <details key={`tool-${tool.id}`}>
                      <summary>{ui.toolName(tool.name)}</summary>
                      <pre>{JSON.stringify(tool.arguments, null, 2)}</pre>
                      <pre>
                        {tool.result === undefined
                          ? ""
                          : formatToolResult(tool.result)}
                      </pre>
                    </details>
                  );
                })(),
          )}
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
