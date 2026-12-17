import {
  infiniteQueryOptions,
  type QueryClient,
  queryOptions,
  useQuery,
} from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

type Api = ReturnType<typeof createApi>;
export type ChangePlan = components["schemas"]["ChangePlanMetadata"] & {
  family?: "configuration";
};
export type ConfigurationPlanDetail =
  components["schemas"]["ConfigurationPlanDetail"];
export type ChangePlanDetail =
  | components["schemas"]["ChangePlanDetail"]
  | ConfigurationPlanDetail;

export function reviewedStatus(plan: ChangePlan, detail?: ChangePlanDetail) {
  if (plan.status === "applied" || plan.status === "declined")
    return plan.status;
  if (plan.status === "applying" && detail?.status === "pending_review") {
    return plan.status;
  }
  return detail?.status ?? plan.status;
}

const connectionScopes = new WeakMap<ConnectionInfo, number>();
let nextScope = 0;

// ConnectionInfo is created on sign-in. Use an opaque cache scope so a new
// connection cannot see the previous reviewer's plans or put tokens in keys.
export function changePlanScope(connection: ConnectionInfo) {
  let scope = connectionScopes.get(connection);
  if (scope === undefined) {
    scope = ++nextScope;
    connectionScopes.set(connection, scope);
  }
  return scope;
}

export function supportsChangePlanReview(connection: ConnectionInfo) {
  return connection.capabilities.includes("change-plan-review");
}

export function supportsConfigurationPlans(connection: ConnectionInfo) {
  return connection.capabilities.includes("change-plan-edits");
}

export function useChangePlanApi(
  { baseUrl, token }: ConnectionInfo,
  onUnauthorized: () => void,
) {
  return useMemo(
    () => createApi(baseUrl, token, onUnauthorized, { reportStatus: false }),
    [baseUrl, token, onUnauthorized],
  );
}

export const changePlanKeys = {
  applied: (scope: number) => ["change-plans", scope, "applied"] as const,
  pending: (scope: number) => ["change-plans", scope, "pending"] as const,
  history: (scope: number, sessionId: string) =>
    ["change-plans", scope, "session", sessionId] as const,
  details: (scope: number) => ["change-plans", scope, "detail"] as const,
  detail: (scope: number, planId: string) =>
    ["change-plans", scope, "detail", planId] as const,
};

export function appliedChangePlansOptions(
  api: Api | null,
  connection: ConnectionInfo | null,
  configuration = false,
) {
  return infiniteQueryOptions({
    queryKey: connection
      ? [
          ...changePlanKeys.applied(changePlanScope(connection)),
          configuration ? "configuration" : "legacy",
        ]
      : ["change-plans", "disconnected", "applied"],
    enabled: Boolean(
      api &&
        connection &&
        supportsChangePlanReview(connection) &&
        (!configuration || supportsConfigurationPlans(connection)),
    ),
    initialPageParam: "",
    queryFn: async ({ pageParam, signal }) => {
      if (!api) throw new Error(ui.loadChangePlansError);
      const result = await api.GET(
        configuration ? "/configuration-plans" : "/change-plans",
        {
          params: {
            query: { status: "applied", cursor: pageParam || undefined },
          },
          signal,
        },
      );
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return {
        ...result.data,
        items: result.data.items.map(
          (plan): ChangePlan =>
            configuration ? { ...plan, family: "configuration" } : plan,
        ),
      };
    },
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
}

export async function refreshChangePlanQueries(
  cache: QueryClient,
  keys: readonly (readonly unknown[])[],
  signal: AbortSignal,
) {
  const filters = {
    predicate: ({ queryKey }: { queryKey: readonly unknown[] }) =>
      keys.some((key) => key.every((part, index) => queryKey[index] === part)),
  };
  // Invalidation alone can reuse an in-flight first read taken before the change.
  await cache.cancelQueries(filters);
  if (!signal.aborted) await cache.invalidateQueries(filters);
}

export function usePendingChangePlans(
  api: Api,
  connection: ConnectionInfo,
  refreshSidebar = false,
) {
  const enabled = supportsChangePlanReview(connection);
  const query = useQuery({
    queryKey: changePlanKeys.pending(changePlanScope(connection)),
    enabled,
    refetchOnWindowFocus: true,
    refetchInterval: refreshSidebar ? 30_000 : false,
    queryFn: async ({ signal }) => {
      const plans = new Map<string, ChangePlan>();
      const seenCursors = new Set<string>();
      let cursor: string | undefined;
      do {
        const result = await api.GET("/change-plans", {
          params: { query: { status: "pending_review", cursor } },
          signal,
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        for (const plan of result.data.items) {
          if (plan.status === "pending_review") plans.set(plan.id, plan);
        }
        cursor = result.data.next_cursor ?? undefined;
        if (cursor && seenCursors.has(cursor)) {
          throw new Error(ui.loadPendingChangePlansError);
        }
        if (cursor) seenCursors.add(cursor);
      } while (cursor);
      if (supportsConfigurationPlans(connection)) {
        cursor = undefined;
        seenCursors.clear();
        do {
          const result: {
            data?: components["schemas"]["ConfigurationPlanPage"];
            response: Response;
            error?: unknown;
          } = await api.GET("/configuration-plans", {
            params: { query: { status: "pending_review", cursor } },
            signal,
          });
          if (!result.data) throw new ApiError(result.response.status);
          for (const plan of result.data.items) {
            if (plan.status === "pending_review")
              plans.set(plan.id, { ...plan, family: "configuration" });
          }
          cursor = result.data.next_cursor ?? undefined;
          if (cursor && seenCursors.has(cursor))
            throw new Error(ui.loadPendingChangePlansError);
          if (cursor) seenCursors.add(cursor);
        } while (cursor);
      }
      return [...plans.values()];
    },
  });
  const { refetch } = query;
  useEffect(() => {
    if (!enabled || !refreshSidebar) return;
    const onFocus = () => void refetch({ cancelRefetch: false });
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [enabled, refreshSidebar, refetch]);
  return query;
}

export function sessionPlanHistoryOptions(
  api: Api,
  connection: ConnectionInfo,
  sessionId: string,
  configuration?: boolean,
) {
  return infiniteQueryOptions({
    queryKey: [
      ...changePlanKeys.history(changePlanScope(connection), sessionId),
      configuration ? "configuration" : "legacy",
    ],
    enabled:
      supportsChangePlanReview(connection) &&
      (!configuration || supportsConfigurationPlans(connection)),
    initialPageParam: "",
    queryFn: async ({ pageParam, signal }) => {
      const result = await api.GET(
        configuration
          ? "/sessions/{session_id}/configuration-plans"
          : "/sessions/{session_id}/change-plans",
        {
          params: {
            path: { session_id: sessionId },
            query: { status: "all", limit: 20, cursor: pageParam || undefined },
          },
          signal,
        },
      );
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return {
        ...result.data,
        items: result.data.items.map(
          (plan): ChangePlan =>
            configuration ? { ...plan, family: "configuration" } : plan,
        ),
      };
    },
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
}

export function changePlanDetailOptions(
  api: Api,
  connection: ConnectionInfo,
  planId: string,
  configuration?: boolean,
) {
  return queryOptions({
    queryKey: [
      ...changePlanKeys.detail(changePlanScope(connection), planId),
      configuration === undefined
        ? "auto"
        : configuration
          ? "configuration"
          : "legacy",
    ],
    enabled:
      supportsChangePlanReview(connection) &&
      (!configuration || supportsConfigurationPlans(connection)),
    queryFn: async ({ signal }): Promise<ChangePlanDetail> => {
      try {
        return await readChangePlan(
          api,
          planId,
          signal,
          configuration === true,
        );
      } catch (error) {
        if (
          configuration === undefined &&
          supportsConfigurationPlans(connection) &&
          error instanceof ApiError &&
          error.status === 404
        )
          return readChangePlan(api, planId, signal, true);
        throw error;
      }
    },
  });
}

export async function readChangePlan(
  api: Api,
  planId: string,
  signal: AbortSignal,
  configuration = false,
) {
  const result = await api.GET(
    configuration
      ? "/configuration-plans/{plan_id}"
      : "/change-plans/{plan_id}",
    {
      params: { path: { plan_id: planId } },
      signal,
    },
  );
  if (!result.data) throw new ApiError(result.response.status, result.error);
  return result.data;
}
