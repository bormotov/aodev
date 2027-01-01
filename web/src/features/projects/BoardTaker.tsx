import { useQuery } from "@tanstack/react-query";
import { Bot, UserRound } from "lucide-react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

export function BoardTaker({
  taker,
  api,
  connection,
  historical = false,
}: {
  taker: components["schemas"]["Author"];
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  historical?: boolean;
}) {
  const isAgent = taker.kind === "agent";
  const agent = useQuery({
    queryKey: [
      "agent",
      connection.baseUrl,
      connection.active_workspace_id ?? null,
      taker.id,
    ],
    enabled: isAgent && connection.capabilities.includes("agents"),
    queryFn: async ({ signal }) => {
      const result = await api.GET("/agents/{agent_id}", {
        params: { path: { agent_id: taker.id } },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const title = (historical ? ui.boardCardFirstTaker : ui.boardCardTaker)(
    taker.kind,
    isAgent ? agent.data?.name : undefined,
  );
  const Icon = taker.kind === "human" ? UserRound : Bot;
  if (historical) {
    return (
      <span className="board-card-taker board-card-taker-history">
        <Icon size={18} aria-hidden="true" />
        <span>{title}</span>
      </span>
    );
  }
  return (
    <span
      className="board-card-taker"
      role="img"
      aria-label={title}
      title={title}
    >
      <Icon size={18} aria-hidden="true" />
    </span>
  );
}
