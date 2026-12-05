import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import type { SSEFrame } from "../../api/sse";
import { streamEvents } from "../../api/stream";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

export type CommandInvocation = components["schemas"]["CommandInvocation"];
type CommandEvent = components["schemas"]["CommandSessionEvent"];
type CommandPage = components["schemas"]["CommandInvocationPage"];
type SystemReceipt = Extract<
  components["schemas"]["CommandReceipt"],
  { kind: "system" }
>;

function parseCommandEvent(
  frame: SSEFrame,
  sessionId: string,
): CommandEvent | undefined {
  if (
    !["command.invoked", "command.completed", "command.failed"].includes(
      frame.event,
    )
  )
    return;
  try {
    const event = JSON.parse(frame.data) as CommandEvent | null;
    if (
      event?.type !== frame.event ||
      event.session_id !== sessionId ||
      typeof event.invocation_id !== "string" ||
      typeof event.name !== "string" ||
      typeof event.created_at !== "string"
    )
      return;
    if (event.kind === "template") {
      if (
        typeof event.user_message_id === "string" &&
        typeof event.turn_id === "string"
      )
        return event;
    } else if (event.kind === "system" && event.source === "system") {
      if (event.type === "command.invoked" && event.status === "running")
        return event;
      if (
        event.status ===
          (event.type === "command.completed" ? "done" : "failed") &&
        "result" in event &&
        typeof event.result?.detail === "string"
      )
        return event;
    }
  } catch {
    // A malformed notification must not stop the subscription.
  }
}

function isTerminal(invocation: CommandInvocation) {
  return invocation.kind === "system" && invocation.status !== "running";
}

function reconcile(
  history: CommandInvocation[] = [],
  live?: Map<string, CommandInvocation>,
) {
  const rows = new Map(history.map((entry) => [entry.invocation_id, entry]));
  for (const [id, entry] of live ?? []) {
    const saved = rows.get(id);
    if (!saved) rows.set(id, entry);
    else if (isTerminal(entry) && !isTerminal(saved)) {
      rows.set(id, { ...entry, created_at: saved.created_at });
    }
  }
  return [...rows.values()];
}

export function useSessionCommands({
  api,
  connection,
  sessionId,
  enabled,
  onUnauthorized,
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  sessionId: string;
  enabled: boolean;
  onUnauthorized: () => void;
}) {
  const cache = useQueryClient();
  const scope = useId();
  const key = useMemo(
    () => ["command-invocations", scope, sessionId, connection.baseUrl],
    [scope, sessionId, connection.baseUrl],
  );
  const [live, setLive] = useState<{
    key: typeof key;
    rows: Map<string, CommandInvocation>;
  }>();
  const [connectedKey, setConnectedKey] = useState<typeof key>();
  const updates = live?.key === key ? live.rows : undefined;
  const history = useQuery({
    queryKey: key,
    enabled,
    queryFn: async ({ signal }) => {
      const all: CommandInvocation[] = [];
      const requestedCursors = new Set<string>();
      let cursor: string | null = null;
      do {
        if (cursor) {
          if (requestedCursors.has(cursor)) {
            throw new Error(ui.loadCommandHistoryError);
          }
          requestedCursors.add(cursor);
        }
        const { data }: { data?: CommandPage } = await api.GET(
          "/sessions/{session_id}/commands/invocations",
          {
            params: {
              path: { session_id: sessionId },
              query: cursor ? { cursor } : {},
            },
            signal,
          },
        );
        if (!data) throw new Error(ui.loadCommandHistoryError);
        all.push(...data.items);
        cursor = data.next_cursor;
      } while (cursor);
      return all;
    },
    refetchInterval: (query) => {
      if (connectedKey === key) return false;
      if (
        reconcile(query.state.data, updates).some(
          (entry) => entry.kind === "system" && entry.status === "running",
        )
      )
        return 1000;
      return false;
    },
  });

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const seen = new Set<string>();
    const refresh = () =>
      cache.invalidateQueries({ queryKey: key }, { cancelRefetch: false });
    const offline = () => {
      if (!controller.signal.aborted) setConnectedKey(undefined);
    };
    void streamEvents({
      url: `${connection.baseUrl}/sessions/${encodeURIComponent(sessionId)}/events`,
      token: connection.token,
      signal: controller.signal,
      onUnauthorized,
      onOpen: () => {
        if (controller.signal.aborted) return;
        setConnectedKey(key);
        // The initial snapshot may have started before the server chose the stream tail.
        void cache.cancelQueries({ queryKey: key }).then(() => {
          if (!controller.signal.aborted) return refresh();
        });
      },
      onDisconnect: offline,
      onError: offline,
      onExpired: async () => {
        offline();
        void refresh();
        return "reconnect";
      },
      onFrame: (frame) => {
        if (controller.signal.aborted || (frame.id && seen.has(frame.id)))
          return false;
        const event = parseCommandEvent(frame, sessionId);
        if (!event) return false;
        if (frame.id) {
          seen.add(frame.id);
          if (seen.size > 256) {
            const first = seen.values().next().value;
            if (first !== undefined) seen.delete(first);
          }
        }
        setLive((previous) => mergeUpdate(previous, key, event));
        if (event.kind === "template") {
          void cache.invalidateQueries({ queryKey: ["messages", sessionId] });
          void cache.invalidateQueries({ queryKey: ["session", sessionId] });
        }
        return false;
      },
    });
    return () => controller.abort();
  }, [
    cache,
    connection.baseUrl,
    connection.token,
    enabled,
    key,
    onUnauthorized,
    sessionId,
  ]);

  return {
    invocations: enabled ? reconcile(history.data, updates) : [],
    historyError: enabled && history.isError,
    retry: history.refetch,
    accept(receipt: SystemReceipt) {
      const entry = {
        ...receipt,
        session_id: sessionId,
        created_at: new Date().toISOString(),
        status: "running",
      } as const;
      setLive((previous) => mergeUpdate(previous, key, entry, true));
      void cache.invalidateQueries({ queryKey: key });
    },
  };
}

function mergeUpdate(
  previous: { key: string[]; rows: Map<string, CommandInvocation> } | undefined,
  key: string[],
  entry: CommandInvocation,
  receipt = false,
) {
  const rows = previous?.key === key ? previous.rows : undefined;
  const current = rows?.get(entry.invocation_id);
  if (current && (receipt || (isTerminal(current) && !isTerminal(entry))))
    return previous;
  return { key, rows: new Map(rows).set(entry.invocation_id, entry) };
}
