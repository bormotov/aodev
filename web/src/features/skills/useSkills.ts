import { useInfiniteQuery, useQueries } from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";

export type Skill = components["schemas"]["Skill"];
export type DiskSkill = components["schemas"]["DiskSkill"];
type Api = ReturnType<typeof createApi>;

/** Shared cursor catalogue and metadata lookup for IDs outside loaded pages. */
export function useSkills(
  api: Api,
  baseUrl: string,
  selectedIds: string[] = [],
  enabled = true,
) {
  const pages = useInfiniteQuery({
    queryKey: ["skills", baseUrl],
    enabled,
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/skills", {
        params: { query: pageParam ? { cursor: pageParam } : {} },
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
export function useDiskSkills(api: Api, baseUrl: string, enabled = true) {
  const query = useInfiniteQuery({
    queryKey: ["disk-skills", baseUrl],
    enabled,
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/disk-skills", {
        params: {
          query: {
            limit: 50,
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
