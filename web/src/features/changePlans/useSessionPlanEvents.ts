import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { components } from "../../api/schema";
import type { SSEFrame } from "../../api/sse";
import { streamEvents } from "../../api/stream";
import type { ConnectionInfo } from "../connection/Connection";
import {
  changePlanKeys,
  changePlanScope,
  refreshChangePlanQueries,
  supportsChangePlanReview,
} from "./queries";

type PlanEvent = components["schemas"]["ChangePlanSessionEvent"];
type ConfigurationEvent =
  components["schemas"]["ConfigurationPlanSessionEvent"];

const transitionStatus = {
  "change_plan.submitted": "pending_review",
  "change_plan.applied": "applied",
  "change_plan.declined": "declined",
} satisfies Record<PlanEvent["type"], PlanEvent["status"]>;

const configurationStatus = {
  "configuration_plan.submitted": "pending_review",
  "configuration_plan.applied": "applied",
  "configuration_plan.declined": "declined",
} satisfies Record<ConfigurationEvent["type"], ConfigurationEvent["status"]>;

function planFromEvent(frame: SSEFrame, sessionId: string) {
  const statuses: Record<string, string> = {
    ...transitionStatus,
    ...configurationStatus,
  };
  if (!Object.hasOwn(statuses, frame.event)) return undefined;
  try {
    const event: Partial<PlanEvent | ConfigurationEvent> | null = JSON.parse(
      frame.data,
    );
    if (
      event?.type === frame.event &&
      event.status === statuses[event.type] &&
      event.session_id === sessionId &&
      typeof event.plan_id === "string" &&
      event.plan_id
    ) {
      return event.plan_id;
    }
  } catch {
    // A malformed notification has no effect on durable reads.
  }
}

export function useSessionPlanEvents(
  connection: ConnectionInfo,
  sessionId: string,
  onUnauthorized: () => void,
) {
  const cache = useQueryClient();
  const [ready, setReady] = useState(false);
  const [streamError, setStreamError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  // biome-ignore lint/correctness/useExhaustiveDependencies: A manual retry opens a new subscription.
  useEffect(() => {
    if (!supportsChangePlanReview(connection)) return;
    const controller = new AbortController();
    const scope = changePlanScope(connection);
    const receivedIds = new Set<string>();

    function reconcile(planId?: string) {
      const keys = [
        changePlanKeys.pending(scope),
        changePlanKeys.history(scope, sessionId),
        planId
          ? changePlanKeys.detail(scope, planId)
          : changePlanKeys.details(scope),
      ];
      void refreshChangePlanQueries(cache, keys, controller.signal);
    }

    // Durable history also stays available if the connection cannot open SSE.
    const fallback = window.setTimeout(() => setReady(true), 3_000);
    void streamEvents({
      url: `${connection.baseUrl}/sessions/${encodeURIComponent(sessionId)}/events`,
      token: connection.token,
      signal: controller.signal,
      onOpen: () => {
        window.clearTimeout(fallback);
        reconcile();
        setReady(true);
      },
      onFrame: (frame) => {
        const planId = planFromEvent(frame, sessionId);
        if (planId && !receivedIds.has(frame.id)) {
          if (frame.id) {
            receivedIds.add(frame.id);
            if (receivedIds.size > 256) {
              const oldestId = receivedIds.values().next().value;
              if (oldestId) receivedIds.delete(oldestId);
            }
          }
          reconcile(planId);
        }
        return false;
      },
      // The fresh stream starts at its current tail. Read after it opens.
      onExpired: async () => "reconnect",
      onDisconnect: () => setReady(true),
      onUnauthorized,
      onError: () => {
        setReady(true);
        setStreamError(true);
      },
    });
    return () => {
      window.clearTimeout(fallback);
      controller.abort();
    };
  }, [attempt, cache, connection, onUnauthorized, sessionId]);

  return {
    ready,
    streamError,
    retryStream: () => {
      setStreamError(false);
      setAttempt((value) => value + 1);
    },
  };
}
