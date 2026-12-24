import { skipToken, useQuery } from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import { catalogSort } from "../../lib/catalogOrdering";
import type { ConnectionInfo } from "../connection/Connection";

type Api = ReturnType<typeof createApi>;
type Item = { id: string };
type Page<T> = { items: T[]; next_cursor?: string | null };

async function readPages<T extends Item>(
  readPage: (cursor: string | undefined) => Promise<Page<T>>,
  signal: AbortSignal,
): Promise<T[]> {
  const items = new Map<string, T>();
  const seenCursors = new Set<string>();
  let cursor: string | undefined;
  do {
    signal.throwIfAborted();
    const page = await readPage(cursor);
    signal.throwIfAborted();
    for (const item of page.items) items.set(item.id, item);
    cursor = page.next_cursor || undefined;
    if (cursor) {
      if (seenCursors.has(cursor))
        throw new Error("Repeated pagination cursor");
      seenCursors.add(cursor);
    }
  } while (cursor);
  return [...items.values()];
}

function useRelationshipPages<T extends Item>(
  collection: string,
  connection: ConnectionInfo,
  selection: string | undefined,
  supported: boolean,
  readPage: (
    signal: AbortSignal,
    cursor: string | undefined,
  ) => Promise<Page<T>>,
) {
  return useQuery({
    queryKey: [
      collection,
      connection.baseUrl,
      connection.active_workspace_id ?? null,
      "settings-relationships",
      supported ? selection : undefined,
      ...(collection !== "sessions" && catalogSort(connection.capabilities)
        ? [{ sort: "name" }]
        : []),
    ],
    gcTime: 0,
    queryFn:
      supported && selection !== undefined
        ? ({ signal }) =>
            readPages((cursor) => readPage(signal, cursor), signal)
        : skipToken,
  });
}

const agentRelationshipCapabilities = {
  executor: "subagent-delegation",
  backend: "backends",
  integration: "integrations",
  skill: "skills",
} as const;

export function useRelationshipAgents(
  api: Api,
  connection: ConnectionInfo,
  kind: keyof typeof agentRelationshipCapabilities,
  selectedId?: string,
) {
  const supported =
    connection.capabilities.includes("agents") &&
    connection.capabilities.includes(agentRelationshipCapabilities[kind]);
  return useRelationshipPages(
    "agents",
    connection,
    selectedId === undefined ? undefined : `${kind}:${selectedId}`,
    supported,
    async (signal, cursor) => {
      const result = await api.GET("/agents", {
        params: {
          query: {
            limit: 200,
            cursor,
            sort: catalogSort(connection.capabilities),
          },
        },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  );
}

export function useRelationshipIntegrations(
  api: Api,
  connection: ConnectionInfo,
  selectedSkillId?: string,
) {
  return useQuery({
    // The integrations editor already reads the complete collection.
    queryKey: [
      "integrations",
      connection.baseUrl,
      ...(selectedSkillId && connection.capabilities.includes("integrations")
        ? []
        : ["settings-relationships-disabled"]),
    ],
    queryFn:
      selectedSkillId && connection.capabilities.includes("integrations")
        ? async ({ signal }) => {
            const result = await api.GET("/integrations", { signal });
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return result.data;
          }
        : skipToken,
    select: (items) => [
      ...new Map(items.map((item) => [item.id, item])).values(),
    ],
  });
}

export function useRelationshipProjectSessions(
  api: Api,
  connection: ConnectionInfo,
  projectId?: string,
) {
  return useRelationshipPages(
    "sessions",
    connection,
    projectId,
    Boolean(connection.active_workspace_id) &&
      connection.capabilities.includes("projects") &&
      connection.capabilities.includes("sessions"),
    async (signal, cursor) => {
      const result = await api.GET("/sessions", {
        params: { query: { project_id: projectId, limit: 200, cursor } },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  );
}

export function useRelationshipProjectSkills(
  api: Api,
  connection: ConnectionInfo,
  projectId?: string,
) {
  return useRelationshipPages(
    "skill-catalog",
    connection,
    projectId,
    Boolean(connection.active_workspace_id) &&
      connection.capabilities.includes("projects") &&
      connection.capabilities.includes("project-skill-catalog"),
    async (signal, cursor) => {
      const result = await api.GET("/skill-catalog", {
        params: {
          query: {
            project_id: projectId,
            limit: 200,
            cursor,
            sort: catalogSort(connection.capabilities),
          },
        },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  );
}
