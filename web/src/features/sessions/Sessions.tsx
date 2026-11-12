import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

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
  const [backend, setBackend] = useState("");
  const [prompt, setPrompt] = useState("");
  const [steps, setSteps] = useState(8);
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
  const backends = useQuery({
    queryKey: ["backends", connection.baseUrl],
    queryFn: async () => {
      const result = await api.GET("/backends");
      if (!result.data) throw new ApiError(result.response.status);
      return result.data.backends;
    },
  });
  const create = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/sessions", {
        body: {
          backend_id: backend || backends.data?.[0]?.id || "",
          system_prompt: prompt,
          max_steps: steps,
        },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    onSuccess: (session) => {
      client.invalidateQueries({ queryKey: ["sessions"] });
      onSelect(session.id);
    },
    onError: (e) =>
      e instanceof ApiError && e.problem
        ? setProblem(e.problem)
        : setError(e.message),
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
  return (
    <aside>
      <h2>{ui.sessions}</h2>
      <details>
        <summary>{ui.newSession}</summary>
        <label>
          {ui.backend}
          <select value={backend} onChange={(e) => setBackend(e.target.value)}>
            <option value="">{ui.defaultBackend}</option>
            {backends.data?.map((item) => (
              <option key={item.id} value={item.id}>
                {item.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          {ui.systemPrompt}
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </label>
        <label>
          {ui.maxSteps}
          <input
            type="number"
            min="1"
            value={steps}
            onChange={(e) => setSteps(Number(e.target.value))}
          />
        </label>
        <button
          type="button"
          onClick={() => create.mutate()}
          disabled={!backends.data?.length || create.isPending}
        >
          {ui.create}
        </button>
      </details>
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {sessions.isPending && <p>{ui.loadingSessions}</p>}
      {sessions.isError && (
        <p role="alert">
          Could not load sessions.{" "}
          <button type="button" onClick={() => sessions.refetch()}>
            {ui.retry}
          </button>
        </p>
      )}
      {sessions.data?.pages.flatMap((page) => page.items).length === 0 && (
        <p>{ui.noSessions}</p>
      )}
      <ul>
        {sessions.data?.pages
          .flatMap((page) => page.items)
          .map((item) => (
            <li key={item.id}>
              <button
                type="button"
                aria-current={selected === item.id ? "page" : undefined}
                onClick={() => onSelect(item.id)}
              >
                {item.title || `${ui.untitled} · ${item.id.slice(0, 8)}`}{" "}
                <small>
                  {item.message_count} {ui.messages}{" "}
                  {item.active_turn_id ? `· ${ui.running}` : ""}
                </small>
              </button>
              <button
                type="button"
                aria-label={`${ui.rename} ${item.title || item.id}`}
                onClick={() => rename(item.id, item.title)}
              >
                {ui.rename}
              </button>
              <button
                type="button"
                aria-label={`${ui.delete} ${item.title || item.id}`}
                onClick={() => remove(item.id)}
              >
                {ui.delete}
              </button>
            </li>
          ))}
      </ul>
      {sessions.hasNextPage && (
        <button
          type="button"
          onClick={() => sessions.fetchNextPage()}
          disabled={sessions.isFetchingNextPage}
        >
          {ui.loadMore}
        </button>
      )}
    </aside>
  );
}
