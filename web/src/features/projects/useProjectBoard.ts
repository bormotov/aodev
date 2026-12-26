import {
  skipToken,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";

type Api = ReturnType<typeof createApi>;
type NewCard = components["schemas"]["ProjectBoardCardCreate"];
type ColumnPatch = components["schemas"]["ProjectBoardColumnPatch"];
type CardPatch = components["schemas"]["ProjectBoardCardPatch"];
type BoardChange =
  | { action: "create"; body: NewCard }
  | { action: "rename"; columnId: string; body: ColumnPatch }
  | { action: "type"; cardId: string; body: CardPatch }
  | {
      action: components["schemas"]["ProjectBoardTransition"]["action"];
      cardId: string;
    };

const boardPath = "/workspaces/{workspace_id}/projects/{project_id}/board";

export function boardKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
) {
  return ["project-board", baseUrl, workspaceId, projectId] as const;
}

export function boardAccessError(error: unknown): boolean {
  return error instanceof ApiError && [401, 403, 404].includes(error.status);
}

export function useProjectBoard(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: boardKey(baseUrl, workspaceId, projectId),
    queryFn: enabled
      ? async ({ signal }) => {
          const result = await api.GET(boardPath, {
            params: {
              path: { workspace_id: workspaceId, project_id: projectId },
            },
            signal,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          return result.data;
        }
      : skipToken,
    refetchOnMount: "always",
  });
}

export function boardCardKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId?: string,
) {
  return [
    ...boardKey(baseUrl, workspaceId, projectId),
    "cards",
    cardId,
  ] as const;
}

export function useBoardCard(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId: string | undefined,
) {
  return useQuery({
    queryKey: boardCardKey(baseUrl, workspaceId, projectId, cardId),
    queryFn: cardId
      ? async ({ signal }) => {
          const result = await api.GET(`${boardPath}/cards/{card_id}`, {
            params: {
              path: {
                workspace_id: workspaceId,
                project_id: projectId,
                card_id: cardId,
              },
            },
            signal,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          return result.data;
        }
      : skipToken,
    refetchOnMount: "always",
  });
}

export function useBoardRuns(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId: string | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: [
      ...boardCardKey(baseUrl, workspaceId, projectId, cardId),
      "runs",
    ],
    queryFn:
      cardId && enabled
        ? async ({ signal }) => {
            const result = await api.GET(`${boardPath}/cards/{card_id}/runs`, {
              params: {
                path: {
                  workspace_id: workspaceId,
                  project_id: projectId,
                  card_id: cardId,
                },
              },
              signal,
            });
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return result.data;
          }
        : skipToken,
    refetchOnMount: "always",
  });
}

export function useBoardResults(
  api: Api,
  workspaceId: string,
  projectId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["board-results", workspaceId, projectId],
    enabled,
    refetchOnMount: "always",
    queryFn: async () => {
      const result = await api.GET(`${boardPath}/results`, {
        params: { path: { workspace_id: workspaceId, project_id: projectId } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
}

export function useBoardResult(
  api: Api,
  workspaceId: string | null,
  projectId: string | null | undefined,
  resultId?: string | null,
) {
  return useQuery({
    queryKey: ["board-result", workspaceId, projectId, resultId],
    queryFn:
      workspaceId && projectId && resultId
        ? async () => {
            const result = await api.GET(`${boardPath}/results/{result_id}`, {
              params: {
                path: {
                  workspace_id: workspaceId,
                  project_id: projectId,
                  result_id: resultId,
                },
              },
            });
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            return result.data;
          }
        : skipToken,
  });
}

export async function startBoardRun(
  api: Api,
  workspaceId: string,
  projectId: string,
  cardId: string,
  body: components["schemas"]["ProjectBoardCardRunCreate"],
) {
  const result = await api.POST(`${boardPath}/cards/{card_id}/runs`, {
    params: {
      path: {
        workspace_id: workspaceId,
        project_id: projectId,
        card_id: cardId,
      },
    },
    body,
  });
  if (!result.data) throw new ApiError(result.response.status, result.error);
  return result.data;
}

export function useBoardMutation(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
) {
  const cache = useQueryClient();
  const path = { workspace_id: workspaceId, project_id: projectId };
  return useMutation({
    mutationFn: async (change: BoardChange) => {
      switch (change.action) {
        case "create": {
          const result = await api.POST(`${boardPath}/cards`, {
            params: { path },
            body: change.body,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          break;
        }
        case "rename": {
          const result = await api.PATCH(`${boardPath}/columns/{column_id}`, {
            params: { path: { ...path, column_id: change.columnId } },
            headers: { "Content-Type": "application/merge-patch+json" },
            body: change.body,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          break;
        }
        case "type": {
          const result = await api.PATCH(`${boardPath}/cards/{card_id}`, {
            params: { path: { ...path, card_id: change.cardId } },
            headers: { "Content-Type": "application/merge-patch+json" },
            body: change.body,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          break;
        }
        case "take":
        case "finish": {
          const result = await api.POST(
            `${boardPath}/cards/{card_id}/${change.action}`,
            {
              params: { path: { ...path, card_id: change.cardId } },
            },
          );
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          break;
        }
      }
    },
    onSettled: async (_, error) => {
      if (error && !(error instanceof ApiError && error.status === 409)) return;
      await cache.invalidateQueries({
        queryKey: boardKey(baseUrl, workspaceId, projectId),
      });
    },
  });
}
