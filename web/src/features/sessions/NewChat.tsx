import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import { Page } from "../../app/Page";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

export const LAST_BACKEND_KEY = "aodev.backend";

/** Read the backend that last created a session successfully. */
export function readLastBackend(): string {
  return window.localStorage.getItem(LAST_BACKEND_KEY) || "";
}

/** Remember a successfully used backend, clearing the value for the default. */
export function rememberBackend(id: string): void {
  if (id) window.localStorage.setItem(LAST_BACKEND_KEY, id);
  else window.localStorage.removeItem(LAST_BACKEND_KEY);
}

export function NewChat({
  connection,
  onCreated,
  onUnauthorized,
  notice = "",
  onRetry,
}: {
  connection: ConnectionInfo;
  onCreated: (id: string) => void;
  onUnauthorized: () => void;
  notice?: string;
  onRetry?: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const client = useQueryClient();
  const [backend, setBackend] = useState(readLastBackend);
  const [prompt, setPrompt] = useState("");
  const [steps, setSteps] = useState(8);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const backends = useQuery({
    queryKey: ["backends", connection.baseUrl],
    queryFn: async () => {
      const result = await api.GET("/backends");
      if (!result.data) throw new ApiError(result.response.status);
      return result.data.backends;
    },
  });
  const available = backends.data?.map((item) => item.id) ?? [];
  // Preselect the last successfully used backend, falling back to the first
  // backend the server offers. A stored backend that disappeared is replaced.
  useEffect(() => {
    if (!backends.data) return;
    const ids = backends.data.map((item) => item.id);
    if (!backend || !ids.includes(backend)) setBackend(ids[0] ?? "");
  }, [backends.data, backend]);
  const create = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/sessions", {
        body: { backend_id: backend, system_prompt: prompt, max_steps: steps },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    onSuccess: (session) => {
      rememberBackend(backend);
      client.invalidateQueries({ queryKey: ["sessions"] });
      onCreated(session.id);
    },
    onError: (e) =>
      e instanceof ApiError && e.problem
        ? setProblem(e.problem)
        : setError(e.message || ui.createError),
  });
  function submit() {
    setError("");
    setProblem(undefined);
    create.mutate();
  }
  return (
    <Page title={ui.newChat}>
      {notice && (
        <p role="alert">
          {notice}{" "}
          {onRetry && (
            <button type="button" onClick={onRetry}>
              {ui.retry}
            </button>
          )}
        </p>
      )}
      {backends.isError && (
        <p role="alert">
          {ui.backendLoadError}{" "}
          <button type="button" onClick={() => backends.refetch()}>
            {ui.retry}
          </button>
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <label>
          {ui.backend}
          <select
            value={backend}
            onChange={(event) => setBackend(event.target.value)}
            disabled={!available.length}
          >
            {available.length === 0 && (
              <option value="">{ui.defaultBackend}</option>
            )}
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
            onChange={(event) => setPrompt(event.target.value)}
          />
        </label>
        <label>
          {ui.maxSteps}
          <input
            type="number"
            min="1"
            value={steps}
            onChange={(event) => setSteps(Number(event.target.value))}
          />
        </label>
        <button type="submit" disabled={!available.length || create.isPending}>
          {ui.create}
        </button>
      </form>
    </Page>
  );
}
