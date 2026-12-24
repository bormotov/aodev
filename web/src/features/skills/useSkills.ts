import { skipToken, useInfiniteQuery, useQueries } from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { catalogSort } from "../../lib/catalogOrdering";
import type { ConnectionInfo } from "../connection/Connection";

export type Skill = components["schemas"]["Skill"];
export type DiskSkill = components["schemas"]["DiskSkill"];
export type SkillCatalogEntry = components["schemas"]["SkillCatalogEntry"];
type Api = ReturnType<typeof createApi>;

/** Shared cursor catalogue and metadata lookup for IDs outside loaded pages. */
export function useSkills(
  api: Api,
  baseUrl: string,
  selectedIds: string[] = [],
  enabled = true,
  sort?: "name",
) {
  const pages = useInfiniteQuery({
    queryKey: ["skills", baseUrl, ...(sort ? [{ sort: "name" }] : [])],
    enabled,
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/skills", {
        params: {
          query: {
            ...(sort ? { sort } : {}),
            ...(pageParam ? { cursor: pageParam } : {}),
          },
        },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  const loaded = pages.data?.pages.flatMap((page) => page.items) ?? [];
  const skills = Array.from(
    new Map(loaded.map((item) => [item.id, item])).values(),
  );
  const byId = new Map(skills.map((item) => [item.id, item]));
  const unresolved = [...new Set(selectedIds)].filter((id) => !byId.has(id));
  const selected = useQueries({
    queries: unresolved.map((id) => ({
      queryKey: ["skills", baseUrl, id],
      enabled,
      queryFn: async () => {
        const result = await api.GET("/skills/{skill_id}", {
          params: { path: { skill_id: id } },
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        return result.data;
      },
    })),
  });
  const selectedById = new Map<string, Skill>();
  const selectedRefetch = new Map<string, () => Promise<unknown>>();
  unresolved.forEach((id, index) => {
    const item = selected[index]?.data;
    if (item) selectedById.set(id, item);
    selectedRefetch.set(id, async () => selected[index]?.refetch());
  });
  return {
    query: pages,
    skills,
    selectedById,
    refreshSelected: (id: string) => selectedRefetch.get(id)?.(),
    selectedErrors: new Set(
      unresolved.filter((_, index) => selected[index]?.isError),
    ),
  };
}

/** Independent startup snapshot query for read-only disk Skill metadata. */
export function useDiskSkills(
  api: Api,
  baseUrl: string,
  enabled = true,
  includeBuiltIn = false,
  sort?: "name",
  workspaceId: string | null = null,
) {
  const query = useInfiniteQuery({
    queryKey: [
      "disk-skills",
      baseUrl,
      workspaceId,
      includeBuiltIn,
      ...(sort ? [{ sort: "name" }] : []),
    ],
    enabled,
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/disk-skills", {
        params: {
          query: {
            limit: 50,
            ...(sort ? { sort } : {}),
            ...(includeBuiltIn ? { include_built_in: true } : {}),
            ...(pageParam ? { cursor: pageParam } : {}),
          },
        },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  const skills = Array.from(
    new Map(
      (query.data?.pages.flatMap((page) => page.items) ?? []).map((item) => [
        item.id,
        item,
      ]),
    ).values(),
  );
  return { query, skills };
}

/** Live, workspace-bound Skill names and qualified references for projects. */
export function useProjectSkillCatalog(
  api: Api,
  connection: ConnectionInfo,
  enabled = true,
  sort: "name" | null | undefined = catalogSort(connection.capabilities),
) {
  const workspaceId = connection.active_workspace_id ?? null;
  const supported =
    enabled &&
    workspaceId !== null &&
    connection.capabilities.includes("project-skill-catalog");
  const query = useInfiniteQuery({
    queryKey: [
      "skill-catalog",
      connection.baseUrl,
      workspaceId,
      ...(sort ? [{ sort: "name" }] : []),
    ],
    initialPageParam: "",
    queryFn: supported
      ? async ({ pageParam, signal }) => {
          const result = await api.GET("/skill-catalog", {
            params: {
              query: {
                limit: 50,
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
  const entries = Array.from(
    new Map(
      (query.data?.pages.flatMap((page) => page.items) ?? [])
        .filter((item) => item.origin === "project")
        .map((item) => [item.skill_ref, item]),
    ).values(),
  );
  return { query, entries, supported };
}
