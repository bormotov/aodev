import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import { routeHref } from "../../app/routes";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  filterSessions,
  groupSessions,
  type SessionGroupKey,
} from "./groupSessions";

const groupLabel: Record<SessionGroupKey, string> = {
  today: ui.groupToday,
  yesterday: ui.groupYesterday,
  previous7: ui.groupPrevious7,
  older: ui.groupOlder,
};

export function Sessions({
  connection,
  selected,
  onSelect,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  selected: string;
  onSelect: (id: string) => void;
  onUnauthorized: () => void;
}) {
  const api = createApi(connection.baseUrl, connection.token, onUnauthorized);
  const client = useQueryClient();
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const sessions = useInfiniteQuery({
    queryKey: ["sessions", connection.baseUrl],
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/sessions", {
        params: { query: pageParam ? { cursor: pageParam } : {} },
      });
      if (!result.data) throw new ApiError(result.response.status);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  async function rename(id: string, oldTitle: string) {
    setError("");
    setProblem(undefined);
    const title = window.prompt(ui.sessionTitle, oldTitle);
    if (title === null) return;
    try {
      const result = await api.PATCH("/sessions/{session_id}", {
        params: { path: { session_id: id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { title },
      });
      if (!result.response.ok)
        result.error ? setProblem(result.error) : setError(ui.renameError);
      else client.invalidateQueries({ queryKey: ["sessions"] });
    } catch {
      setError(ui.renameError);
    }
  }
  async function remove(id: string) {
    setError("");
    setProblem(undefined);
    if (!window.confirm(ui.deleteConfirm)) return;
    try {
      const result = await api.DELETE("/sessions/{session_id}", {
        params: { path: { session_id: id } },
      });
      if (!result.response.ok)
        result.response.status === 409
          ? setError(ui.busyDelete)
          : result.error
            ? setProblem(result.error)
            : setError(ui.deleteError);
      else {
        if (selected === id) onSelect("");
        client.invalidateQueries({ queryKey: ["sessions"] });
      }
    } catch {
      setError(ui.deleteError);
    }
  }
  const loaded = sessions.data?.pages.flatMap((page) => page.items) ?? [];
  const filtered = filterSessions(loaded, filter);
  const groups = groupSessions(filtered, new Date());
  const filtering = filter.trim() !== "";
  return (
    <div className="session-nav">
      <h2>{ui.sessions}</h2>
      <a className="new-chat-link" href={routeHref({ name: "new" })}>
        {ui.newChat}
      </a>
      <label className="filter">
        {ui.filterSessions}
        <input
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
      </label>
      {filtering && <p className="hint">{ui.filterLimited}</p>}
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {sessions.isPending && <p>{ui.loadingSessions}</p>}
      {sessions.isError && (
        <p role="alert">
          {ui.loadSessionsError}{" "}
          <Button size="sm" onClick={() => sessions.refetch()}>
            {ui.retry}
          </Button>
        </p>
      )}
      {!sessions.isPending && !sessions.isError && loaded.length === 0 && (
        <EmptyState title={ui.noSessions} headingLevel={3} />
      )}
      {!sessions.isPending &&
        !sessions.isError &&
        loaded.length > 0 &&
        filtered.length === 0 && (
          <EmptyState title={ui.noFilterMatches} headingLevel={3} />
        )}
      <div className="session-groups">
        {groups.map((group) => (
          <section key={group.key} aria-labelledby={`group-${group.key}`}>
            <h3 id={`group-${group.key}`}>{groupLabel[group.key]}</h3>
            <ul>
              {group.items.map((item) => (
                <li key={item.id}>
                  <Button
                    variant="ghost"
                    className="session-open"
                    aria-current={selected === item.id ? "page" : undefined}
                    onClick={() => onSelect(item.id)}
                  >
                    {item.title || `${ui.untitled} · ${item.id.slice(0, 8)}`}{" "}
                    <small>
                      {item.message_count} {ui.messages}{" "}
                      {item.active_turn_id ? `· ${ui.running}` : ""}
                    </small>
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`${ui.rename} ${item.title || item.id}`}
                    onClick={() => rename(item.id, item.title)}
                  >
                    {ui.rename}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`${ui.delete} ${item.title || item.id}`}
                    onClick={() => remove(item.id)}
                  >
                    {ui.delete}
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {sessions.hasNextPage && (
        <Button
          onClick={() => sessions.fetchNextPage()}
          disabled={sessions.isFetchingNextPage}
        >
          {ui.loadMore}
        </Button>
      )}
    </div>
  );
}
