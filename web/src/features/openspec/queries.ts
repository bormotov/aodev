import { skipToken, useQuery } from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { type CalendarDate, parseCalendarDate } from "./calendarDate";

type Api = ReturnType<typeof createApi>;
function withCalendarDate<T extends { created?: string | null }>(
  item: T,
): Omit<T, "created"> & { created: CalendarDate | null } {
  return { ...item, created: parseCalendarDate(item.created) };
}

type Artifact = components["parameters"]["openspecArtifactId"];

const openspecPath =
  "/workspaces/{workspace_id}/projects/{project_id}/openspec";

export function openspecKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
) {
  return ["openspec", baseUrl, workspaceId, projectId] as const;
}

export function openspecStateKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
) {
  return [...openspecKey(baseUrl, workspaceId, projectId), "state"] as const;
}

export function openspecArchiveKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
) {
  return [...openspecKey(baseUrl, workspaceId, projectId), "archive"] as const;
}

export function openspecChangeKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  changeName: string,
  archived: boolean,
) {
  return [
    ...openspecKey(baseUrl, workspaceId, projectId),
    archived ? "archived-change" : "change",
    changeName,
  ] as const;
}

export function openspecArtifactKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  changeName: string,
  archived: boolean,
  artifact: string,
  capability?: string,
) {
  return [
    ...openspecChangeKey(baseUrl, workspaceId, projectId, changeName, archived),
    "artifact",
    artifact,
    capability ?? "",
  ] as const;
}

function path(workspaceId: string, projectId: string) {
  return { workspace_id: workspaceId, project_id: projectId };
}

export function useOpenSpecState(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: openspecStateKey(baseUrl, workspaceId, projectId),
    queryFn: enabled
      ? async ({ signal }) => {
          const result = await api.GET(`${openspecPath}`, {
            params: { path: path(workspaceId, projectId) },
            signal,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          return {
            ...result.data,
            changes: result.data.changes.map(withCalendarDate),
          };
        }
      : skipToken,
    refetchOnMount: "always",
  });
}

export function useOpenSpecChange(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  changeName: string | undefined,
  archived: boolean,
  enabled: boolean,
) {
  return useQuery({
    queryKey: openspecChangeKey(
      baseUrl,
      workspaceId,
      projectId,
      changeName ?? "",
      archived,
    ),
    queryFn:
      enabled && changeName
        ? async ({ signal }) => {
            const result = archived
              ? await api.GET(`${openspecPath}/archive/{change_name}`, {
                  params: {
                    path: {
                      ...path(workspaceId, projectId),
                      change_name: changeName,
                    },
                  },
                  signal,
                })
              : await api.GET(`${openspecPath}/changes/{change_name}`, {
                  params: {
                    path: {
                      ...path(workspaceId, projectId),
                      change_name: changeName,
                    },
                  },
                  signal,
                });
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return withCalendarDate(result.data);
          }
        : skipToken,
    refetchOnMount: "always",
  });
}

export function useOpenSpecArchive(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: openspecArchiveKey(baseUrl, workspaceId, projectId),
    queryFn: enabled
      ? async ({ signal }) => {
          const result = await api.GET(`${openspecPath}/archive`, {
            params: { path: path(workspaceId, projectId) },
            signal,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          return {
            ...result.data,
            changes: result.data.changes.map(withCalendarDate),
          };
        }
      : skipToken,
    refetchOnMount: "always",
  });
}

export function useOpenSpecArtifact(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  changeName: string | undefined,
  artifact: Exclude<Artifact, "specs"> | undefined,
  archived: boolean,
  enabled: boolean,
) {
  return useQuery({
    queryKey: openspecArtifactKey(
      baseUrl,
      workspaceId,
      projectId,
      changeName ?? "",
      archived,
      artifact ?? "",
    ),
    queryFn:
      enabled && changeName && artifact
        ? async ({ signal }) => {
            const result = archived
              ? await api.GET(
                  `${openspecPath}/archive/{change_name}/artifacts/{artifact}`,
                  {
                    params: {
                      path: {
                        ...path(workspaceId, projectId),
                        change_name: changeName,
                        artifact,
                      },
                    },
                    signal,
                  },
                )
              : await api.GET(
                  `${openspecPath}/changes/{change_name}/artifacts/{artifact}`,
                  {
                    params: {
                      path: {
                        ...path(workspaceId, projectId),
                        change_name: changeName,
                        artifact,
                      },
                    },
                    signal,
                  },
                );
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return result.data;
          }
        : skipToken,
    refetchOnMount: "always",
  });
}

export function useOpenSpecDelta(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  changeName: string | undefined,
  capability: string | undefined,
  archived: boolean,
  enabled: boolean,
) {
  return useQuery({
    queryKey: openspecArtifactKey(
      baseUrl,
      workspaceId,
      projectId,
      changeName ?? "",
      archived,
      "specs",
      capability,
    ),
    queryFn:
      enabled && changeName && capability
        ? async ({ signal }) => {
            const result = archived
              ? await api.GET(
                  `${openspecPath}/archive/{change_name}/specs/{capability}`,
                  {
                    params: {
                      path: {
                        ...path(workspaceId, projectId),
                        change_name: changeName,
                        capability,
                      },
                    },
                    signal,
                  },
                )
              : await api.GET(
                  `${openspecPath}/changes/{change_name}/specs/{capability}`,
                  {
                    params: {
                      path: {
                        ...path(workspaceId, projectId),
                        change_name: changeName,
                        capability,
                      },
                    },
                    signal,
                  },
                );
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return result.data;
          }
        : skipToken,
    refetchOnMount: "always",
  });
}
