import {
  skipToken,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRef } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";

type Api = ReturnType<typeof createApi>;

export function newBoardRequestId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
type NewCard = components["schemas"]["ProjectBoardCardCreate"];
type ColumnPatch = components["schemas"]["ProjectBoardColumnPatch"];
type CardPatch = components["schemas"]["ProjectBoardCardPatch"];
export type TaskChatTurn = components["schemas"]["Turn"] & {
  user_message_id: string;
};
export type TakeIntoChatBody = components["schemas"]["TakeIntoChatInput"];
type BoardChange =
  | { action: "create"; body: NewCard }
  | { action: "rename"; columnId: string; body: ColumnPatch }
  | { action: "type"; cardId: string; body: CardPatch }
  | {
      action: components["schemas"]["ProjectBoardTransition"]["action"];
      cardId: string;
    };

const boardPath = "/workspaces/{workspace_id}/projects/{project_id}/board";
export const BOARD_REFRESH_MS = 15_000;

const boardPolling = {
  refetchOnWindowFocus: false,
  refetchIntervalInBackground: false,
  refetchInterval: (query: { state: { error: unknown } }) =>
    boardAccessError(query.state.error) ? false : BOARD_REFRESH_MS,
} as const;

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
  live = false,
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
    ...(enabled && live ? boardPolling : {}),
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

export function boardOpenSpecTasksKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  change: string,
  archived: boolean,
) {
  return [
    ...boardKey(baseUrl, workspaceId, projectId),
    "openspec-tasks",
    change,
    archived,
  ] as const;
}

/** Reverse navigation from an exact OpenSpec change to linked board cards. */
export function useBoardOpenSpecTasks(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  change: string,
  archived: boolean,
  enabled: boolean,
) {
  return useQuery({
    queryKey: boardOpenSpecTasksKey(
      baseUrl,
      workspaceId,
      projectId,
      change,
      archived,
    ),
    queryFn: enabled
      ? async ({ signal }) => {
          const result = await api.GET(`${boardPath}/openspec/tasks`, {
            params: {
              path: { workspace_id: workspaceId, project_id: projectId },
              query: { change, archived },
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
      ? ({ signal }) =>
          readBoardCard(api, workspaceId, projectId, cardId, signal)
      : skipToken,
    refetchOnMount: "always",
  });
}

export async function readBoardCard(
  api: Api,
  workspaceId: string,
  projectId: string,
  cardId: string,
  signal?: AbortSignal,
) {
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
  if (!result.data) throw new ApiError(result.response.status, result.error);
  return result.data;
}

export function cardOwnerKey(
  baseUrl: string,
  workspaceId: string,
  cardId: string,
) {
  return ["board-card-owner", baseUrl, workspaceId, cardId] as const;
}

export function useBoardCardOwner(
  api: Api,
  baseUrl: string,
  workspaceId: string | null,
  cardId: string | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: cardOwnerKey(baseUrl, workspaceId ?? "", cardId ?? ""),
    queryFn:
      workspaceId && cardId && enabled
        ? async ({ signal }) => {
            const result = await api.GET(
              "/workspaces/{workspace_id}/board-cards/{card_id}",
              {
                params: {
                  path: { workspace_id: workspaceId, card_id: cardId },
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

export function cardSessionsKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId: string,
) {
  return [
    ...boardCardKey(baseUrl, workspaceId, projectId, cardId),
    "sessions",
  ] as const;
}

export function useBoardCardSessions(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId: string,
  enabled: boolean,
  live = false,
) {
  return useInfiniteQuery({
    queryKey: cardSessionsKey(baseUrl, workspaceId, projectId, cardId),
    initialPageParam: "",
    queryFn: enabled
      ? async ({ pageParam, signal }) => {
          const result = await api.GET(
            `${boardPath}/cards/{card_id}/sessions`,
            {
              params: {
                path: {
                  workspace_id: workspaceId,
                  project_id: projectId,
                  card_id: cardId,
                },
                query: {
                  ...(pageParam ? { cursor: pageParam } : {}),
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
    getNextPageParam: (page) => page.next_cursor || undefined,
    refetchOnMount: "always",
    ...(enabled && live ? boardPolling : {}),
  });
}

export function sessionTasksKey(
  baseUrl: string,
  workspaceId: string | null,
  sessionId: string,
) {
  return ["session-tasks", baseUrl, workspaceId ?? "", sessionId] as const;
}

export function useAllSessionTasks(
  api: Api,
  baseUrl: string,
  workspaceId: string | null,
  sessionId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: sessionTasksKey(baseUrl, workspaceId, sessionId),
    queryFn: enabled
      ? async ({ signal }) => {
          const all: components["schemas"]["LinkedTask"][] = [];
          let cursor: string | undefined;
          do {
            const result = await api.GET("/sessions/{session_id}/tasks", {
              params: {
                path: { session_id: sessionId },
                query: {
                  ...(cursor ? { cursor } : {}),
                },
              },
              signal,
            });
            if (!result.data)
              throw new ApiError(result.response.status, result.error);
            all.push(...result.data.items);
            cursor = result.data.next_cursor || undefined;
          } while (cursor);
          return all;
        }
      : skipToken,
    enabled,
    refetchOnMount: "always",
  });
}

export async function takeProjectBoardCardIntoChat(
  api: Api,
  workflowApi: Api,
  taskResultHistory: boolean,
  workspaceId: string,
  projectId: string,
  cardId: string,
  body: TakeIntoChatBody,
) {
  const result = taskResultHistory
    ? await workflowApi.POST(
        "/v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/take-into-chat",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              project_id: projectId,
              card_id: cardId,
            },
          },
          body,
        },
      )
    : await api.POST(`${boardPath}/cards/{card_id}/take-into-chat`, {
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
  return result.data as TaskChatTurn;
}

export function boardRunSkillsKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  agentId: string,
  roleIds: readonly string[],
) {
  return [
    "board-run-skills",
    baseUrl,
    workspaceId,
    projectId,
    agentId,
    ...roleIds,
  ] as const;
}

export function useBoardRunSkills(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  agentId: string,
  roleIds: readonly string[],
  enabled: boolean,
) {
  return useQuery({
    queryKey: boardRunSkillsKey(
      baseUrl,
      workspaceId,
      projectId,
      agentId,
      roleIds,
    ),
    enabled: enabled && !!agentId,
    queryFn: async ({ signal }) => {
      const result = await api.GET(
        "/workspaces/{workspace_id}/projects/{project_id}/board/run-skills",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              project_id: projectId,
            },
            query: {
              agent_id: agentId,
              ...(roleIds.length ? { session_role_ids: [...roleIds] } : {}),
            },
          },
          signal,
        },
      );
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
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
  live = false,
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
    ...(enabled && live ? boardPolling : {}),
  });
}

export function cardResultsKey(
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId: string,
) {
  return [
    ...boardCardKey(baseUrl, workspaceId, projectId, cardId),
    "results",
  ] as const;
}

export function useBoardCardResults(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  cardId: string,
  enabled: boolean,
  live = false,
) {
  return useInfiniteQuery({
    queryKey: cardResultsKey(baseUrl, workspaceId, projectId, cardId),
    initialPageParam: "",
    queryFn: enabled
      ? async ({ pageParam, signal }) => {
          const result = await api.GET(`${boardPath}/cards/{card_id}/results`, {
            params: {
              path: {
                workspace_id: workspaceId,
                project_id: projectId,
                card_id: cardId,
              },
              query: {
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
    getNextPageParam: (page) => page.next_cursor || undefined,
    refetchOnMount: "always",
    ...(enabled && live ? boardPolling : {}),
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
  workflowApi: Api,
  taskResultHistory: boolean,
  workspaceId: string,
  projectId: string,
  cardId: string,
  body: components["schemas"]["ProjectBoardCardRunCreateV2"],
) {
  const result = taskResultHistory
    ? await workflowApi.POST(
        "/v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/runs",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              project_id: projectId,
              card_id: cardId,
            },
          },
          body,
        },
      )
    : await api.POST(`${boardPath}/cards/{card_id}/runs`, {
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

export async function finishBoardCardWork(
  workflowApi: Api,
  workspaceId: string,
  projectId: string,
  cardId: string,
  body: components["schemas"]["ProjectBoardFinishInput"],
) {
  const result = await workflowApi.POST(
    "/v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/finish",
    {
      params: {
        path: {
          workspace_id: workspaceId,
          project_id: projectId,
          card_id: cardId,
        },
      },
      body,
    },
  );
  if (!result.data) throw new ApiError(result.response.status, result.error);
  return result.data;
}

export async function closeBoardReviewComment(
  api: Api,
  workspaceId: string,
  projectId: string,
  cardId: string,
  launchId: string,
  commentId: string,
) {
  const result = await api.POST(
    `${boardPath}/cards/{card_id}/runs/{launch_id}/comments/{comment_id}/close`,
    {
      params: {
        path: {
          workspace_id: workspaceId,
          project_id: projectId,
          card_id: cardId,
          launch_id: launchId,
          comment_id: commentId,
        },
      },
    },
  );
  if (!result.data) throw new ApiError(result.response.status, result.error);
  return result.data;
}

export async function continueBoardDebate(
  api: Api,
  workspaceId: string,
  projectId: string,
  cardId: string,
  launchId: string,
  body: components["schemas"]["DebateContinue"],
) {
  const result = await api.POST(
    `${boardPath}/cards/{card_id}/runs/{launch_id}/debate/continue`,
    {
      params: {
        path: {
          workspace_id: workspaceId,
          project_id: projectId,
          card_id: cardId,
          launch_id: launchId,
        },
      },
      body,
    },
  );
  if (!result.data) throw new ApiError(result.response.status, result.error);
  return result.data;
}

function useScenarioRunLocation(
  api: Api,
  baseUrl: string,
  workspaceId: string | null,
  projectId: string | null | undefined,
  sessionId: string,
  taskType: "review" | "debate",
  enabled: boolean,
) {
  return useQuery({
    queryKey: [
      `${taskType}-run-location`,
      baseUrl,
      workspaceId,
      projectId,
      sessionId,
    ],
    enabled: Boolean(enabled && workspaceId && projectId),
    queryFn: async () => {
      if (!workspaceId || !projectId) return null;
      const path = { workspace_id: workspaceId, project_id: projectId };
      const board = await api.GET(boardPath, { params: { path } });
      if (!board.data) {
        if (board.response.status === 404) return null;
        throw new ApiError(board.response.status, board.error);
      }
      for (const card of board.data.cards) {
        const runs = await api.GET(`${boardPath}/cards/{card_id}/runs`, {
          params: { path: { ...path, card_id: card.id } },
        });
        if (!runs.data) {
          if (runs.response.status === 404) continue;
          throw new ApiError(runs.response.status, runs.error);
        }
        const match = runs.data.items.find(
          (run) => run.session_id === sessionId && run.task_type === taskType,
        );
        if (match) return { cardId: card.id, launchId: match.launch_id };
      }
      return null;
    },
  });
}

export function useReviewRunLocation(
  api: Api,
  baseUrl: string,
  workspaceId: string | null,
  projectId: string | null | undefined,
  sessionId: string,
  enabled: boolean,
) {
  return useScenarioRunLocation(
    api,
    baseUrl,
    workspaceId,
    projectId,
    sessionId,
    "review",
    enabled,
  );
}

export function useDebateRunLocation(
  api: Api,
  baseUrl: string,
  workspaceId: string | null,
  projectId: string | null | undefined,
  sessionId: string,
  enabled: boolean,
) {
  return useScenarioRunLocation(
    api,
    baseUrl,
    workspaceId,
    projectId,
    sessionId,
    "debate",
    enabled,
  );
}

export function useBoardMutation(
  api: Api,
  baseUrl: string,
  workspaceId: string,
  projectId: string,
  options: { taskResultHistory?: boolean; workflowApi?: Api } = {},
) {
  const cache = useQueryClient();
  const takeAttempts = useRef(new Map<string, string>());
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
        case "take": {
          if (options.taskResultHistory) {
            if (!options.workflowApi)
              throw new Error("Workflow API client is unavailable");
            let requestId = takeAttempts.current.get(change.cardId);
            if (!requestId) {
              requestId = newBoardRequestId();
              takeAttempts.current.set(change.cardId, requestId);
            }
            const result = await options.workflowApi.POST(
              "/v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/take",
              {
                params: { path: { ...path, card_id: change.cardId } },
                body: { request_id: requestId },
              },
            );
            if (!result.data) {
              if (
                result.response.status === 409 &&
                result.error?.code === "board_work_request_conflict"
              )
                takeAttempts.current.delete(change.cardId);
              throw new ApiError(result.response.status, result.error);
            }
            takeAttempts.current.delete(change.cardId);
            break;
          }
          const result = await api.POST(`${boardPath}/cards/{card_id}/take`, {
            params: { path: { ...path, card_id: change.cardId } },
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          break;
        }
        case "finish": {
          const result = await api.POST(`${boardPath}/cards/{card_id}/finish`, {
            params: { path: { ...path, card_id: change.cardId } },
          });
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
