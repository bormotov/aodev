import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";

type Api = ReturnType<typeof createApi>;
type Session = components["schemas"]["Session"];

export type AffectedChats = {
  recentTitles: { id: string; title: string }[];
  recentCount: number;
  earlierCount: number;
};

export async function fetchAffectedChats(
  api: Api,
  agentId: string,
  signal: AbortSignal,
  now = Date.now(),
): Promise<AffectedChats> {
  const cutoff = now - 24 * 60 * 60 * 1000;
  const seen = new Set<string>();
  const recentTitles: AffectedChats["recentTitles"] = [];
  let recentCount = 0;
  let earlierCount = 0;
  let cursor: string | undefined;

  do {
    const result = await api.GET("/sessions", {
      params: {
        query: { agent_id: agentId, limit: 200, ...(cursor ? { cursor } : {}) },
      },
      signal,
    });
    if (!result.data) throw new ApiError(result.response.status, result.error);
    for (const session of result.data.items as Session[]) {
      if (session.agent_id !== agentId) continue;
      if (seen.has(session.id)) continue;
      seen.add(session.id);
      if (Date.parse(session.updated_at) >= cutoff) {
        recentCount += 1;
        if (recentTitles.length < 5)
          recentTitles.push({ id: session.id, title: session.title || "" });
      } else {
        earlierCount += 1;
      }
    }
    cursor = result.data.next_cursor || undefined;
  } while (cursor && !signal.aborted);

  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  return { recentTitles, recentCount, earlierCount };
}
