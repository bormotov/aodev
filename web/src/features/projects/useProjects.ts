import { skipToken, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { catalogSort, orderCatalog } from "../../lib/catalogOrdering";
import type { ConnectionInfo } from "../connection/Connection";

export type Project = components["schemas"]["Project"];
type Api = ReturnType<typeof createApi>;

export function projectWorkspaceId(connection: ConnectionInfo): string | null {
  return connection.capabilities.includes("projects")
    ? (connection.active_workspace_id ?? null)
    : null;
}

export function supportsProjectBoard(connection: ConnectionInfo): boolean {
  return (
    !!projectWorkspaceId(connection) &&
    connection.capabilities.includes("project-kanban-board")
  );
}

export function supportsOpenSpec(connection: ConnectionInfo): boolean {
  return (
    !!projectWorkspaceId(connection) &&
    connection.capabilities.includes("openspec")
  );
}

export function supportsOpenSpecArtifactReferences(
  connection: ConnectionInfo,
): boolean {
  return (
    supportsOpenSpec(connection) &&
    connection.capabilities.includes("openspec-artifact-references")
  );
}

export function projectListKey(
  baseUrl: string,
  workspaceId: string | null,
  sort?: "name",
) {
  return [
    "projects",
    baseUrl,
    workspaceId,
    ...(sort ? [{ sort: "name" }] : []),
  ] as const;
}

export function projectDetailKey(
  baseUrl: string,
  workspaceId: string | null,
  projectId: string | null,
) {
  return [...projectListKey(baseUrl, workspaceId), projectId] as const;
}

export function useProjects(
  api: Api,
  connection: ConnectionInfo,
  directory = true,
) {
  const workspaceId = projectWorkspaceId(connection);
  const sort = directory ? catalogSort(connection.capabilities) : undefined;
  const query = useInfiniteQuery({
    queryKey: projectListKey(connection.baseUrl, workspaceId, sort),
    initialPageParam: "",
    queryFn: workspaceId
      ? async ({ pageParam, signal }) => {
          const result = await api.GET("/workspaces/{workspace_id}/projects", {
            params: {
              path: { workspace_id: workspaceId },
              query: {
                ...(sort ? { sort } : {}),
                ...(pageParam ? { cursor: pageParam } : {}),
              },
            },
            signal,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          return result.data;
        }
      : skipToken,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
  const projects = Array.from(
    new Map(
      (query.data?.pages.flatMap((page) => page.items) ?? []).map((item) => [
        item.id,
        item,
      ]),
    ).values(),
  );
  return { query, projects: directory ? orderCatalog(projects) : projects };
}

export function useProject(
  api: Api,
  connection: ConnectionInfo,
  projectId: string | null,
) {
  const workspaceId = projectWorkspaceId(connection);
  return useQuery({
    queryKey: projectDetailKey(
      connection.baseUrl,
      workspaceId,
      workspaceId ? projectId : null,
    ),
    queryFn:
      workspaceId && projectId
        ? async ({ signal }) => {
            const result = await api.GET(
              "/workspaces/{workspace_id}/projects/{project_id}",
              {
                params: {
                  path: { workspace_id: workspaceId, project_id: projectId },
                },
                signal,
              },
            );
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return result.data;
          }
        : skipToken,
  });
}
