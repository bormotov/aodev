import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { components } from "../../api/schema";
import type { SSEFrame } from "../../api/sse";
import { streamEvents } from "../../api/stream";
import type { ConnectionInfo } from "../connection/Connection";
import { boardKey } from "../projects/useProjectBoard";
import { projectWorkspaceId } from "../projects/useProjects";

type BoardEvent = Extract<
  components["schemas"]["SessionEvent"],
  { type: "board.updated" }
>;

function boardEvent(
  frame: SSEFrame,
  sessionId: string,
): BoardEvent | undefined {
  if (frame.event !== "board.updated") return undefined;
  try {
    const event: Partial<BoardEvent> | null = JSON.parse(frame.data);
    if (
      event?.type === "board.updated" &&
      event.session_id === sessionId &&
      typeof event.project_id === "string" &&
      event.project_id
    ) {
      return event as BoardEvent;
    }
  } catch {
    // A malformed notification has no effect on durable board reads.
  }
}

/**
 * Keeps the session panel's board fresh from durable session events.
 *
 * The stream replays retained `board.updated` rows after reconnect. A fresh or
 * reconnected stream also refetches once, so a change made while the
 * connection was down is not missed when replay has expired.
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
    const refresh = () =>
      void cache.invalidateQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
      });
    void streamEvents({
      url: `${connection.baseUrl}/sessions/${encodeURIComponent(sessionId)}/events`,
      token: connection.token,
      signal: controller.signal,
      onOpen: refresh,
      onFrame: (frame) => {
        const event = boardEvent(frame, sessionId);
        if (!event) return false;
        if (!frame.id || !received.has(frame.id)) {
          if (frame.id) {
            received.add(frame.id);
            if (received.size > 256) {
              const oldest = received.values().next().value;
              if (oldest) received.delete(oldest);
            }
          }
          refresh();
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
