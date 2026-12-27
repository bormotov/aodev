import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { components } from "../../api/schema";
import type { SSEFrame } from "../../api/sse";
import { streamEvents } from "../../api/stream";
import type { ConnectionInfo } from "../connection/Connection";
import { openspecKey } from "../openspec/queries";
import { boardKey } from "../projects/useProjectBoard";
import { projectWorkspaceId } from "../projects/useProjects";

type BoardEvent = Extract<
  components["schemas"]["SessionEvent"],
  { type: "board.updated" }
>;

type OpenSpecEvent = Extract<
  components["schemas"]["SessionEvent"],
  { type: "openspec.updated" }
>;

function projectEvent<T extends { type: string }>(
  frame: SSEFrame,
  sessionId: string,
  type: T["type"],
): T | undefined {
  if (frame.event !== type) return undefined;
  try {
    const event: Partial<T> | null = JSON.parse(frame.data);
    if (
      event?.type === type &&
      (event as { session_id?: unknown }).session_id === sessionId &&
      typeof (event as { project_id?: unknown }).project_id === "string" &&
      (event as { project_id?: string }).project_id
    ) {
      return event as T;
    }
  } catch {
    // A malformed notification has no effect on durable reads.
  }
}

function boardEvent(
  frame: SSEFrame,
  sessionId: string,
): BoardEvent | undefined {
  return projectEvent<BoardEvent>(frame, sessionId, "board.updated");
}

function openspecEvent(
  frame: SSEFrame,
  sessionId: string,
): OpenSpecEvent | undefined {
  return projectEvent<OpenSpecEvent>(frame, sessionId, "openspec.updated");
}

/**
 * Keeps the session panel's project tabs and the session snapshot fresh from
 * durable session events.
 *
 * One stream dispatches each frame to the invalidator for its type, so the
 * board, OpenSpec and chat progress share a subscription. The stream replays
 * retained rows after reconnect, and a fresh or reconnected stream also
 * refetches once, so a change made while the connection was down is not missed
 * when replay has expired.
 */
export function useSessionPanelEvents({
  connection,
  sessionId,
  projectId,
  enabled,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  sessionId: string;
  projectId: string | null;
  enabled: boolean;
  onUnauthorized: () => void;
}) {
  const cache = useQueryClient();
  useEffect(() => {
    if (!enabled || !projectId) return;
    const workspaceId = projectWorkspaceId(connection);
    if (!workspaceId) return;
    const controller = new AbortController();
    const received = new Set<string>();
    const refreshBoard = () =>
      void cache.invalidateQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
      });
    const refreshOpenSpec = () =>
      void cache.invalidateQueries({
        queryKey: openspecKey(connection.baseUrl, workspaceId, projectId),
      });
    const refreshSession = () =>
      void cache.invalidateQueries({ queryKey: ["session", sessionId] });
    const refresh = () => {
      refreshBoard();
      refreshOpenSpec();
      refreshSession();
    };
    void streamEvents({
      url: `${connection.baseUrl}/sessions/${encodeURIComponent(sessionId)}/events`,
      token: connection.token,
      signal: controller.signal,
      onOpen: refresh,
      onFrame: (frame) => {
        const board = boardEvent(frame, sessionId);
        const openspec = openspecEvent(frame, sessionId);
        if (!board && !openspec) return false;
        if (!frame.id || !received.has(frame.id)) {
          if (frame.id) {
            received.add(frame.id);
            if (received.size > 256) {
              const oldest = received.values().next().value;
              if (oldest) received.delete(oldest);
            }
          }
          if (board) {
            refreshBoard();
            refreshSession();
          }
          if (openspec) refreshOpenSpec();
        }
        return false;
      },
      onExpired: async () => "reconnect",
      onDisconnect: () => {},
      onUnauthorized,
    });
    return () => controller.abort();
  }, [cache, connection, enabled, onUnauthorized, projectId, sessionId]);
}
