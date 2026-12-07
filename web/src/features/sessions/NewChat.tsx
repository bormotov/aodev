import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import { Page } from "../../app/Page";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { projectWorkspaceId, useProjects } from "../projects/useProjects";

export const LAST_AGENT_KEY = "aodev.agent";
export function readLastAgent(baseUrl: string): string {
  try {
    return window.localStorage.getItem(`${LAST_AGENT_KEY}:${baseUrl}`) || "";
  } catch {
    return "";
  }
}
export function rememberAgent(baseUrl: string, id: string): void {
  try {
    window.localStorage.setItem(`${LAST_AGENT_KEY}:${baseUrl}`, id);
  } catch {
    /* Preference is optional. */
  }
}

export function NewChat({
  connection,
  initialProjectId,
  onCreated,
  onUnauthorized,
  notice = "",
  onRetry,
}: {
  connection: ConnectionInfo;
  initialProjectId?: string;
  onCreated: (id: string) => void;
  onUnauthorized: () => void;
  notice?: string;
  onRetry?: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const [agentId, setAgentId] = useState(() =>
    readLastAgent(connection.baseUrl),
  );
  const workspaceId = connection.active_workspace_id ?? null;
  const projectsSupported = projectWorkspaceId(connection) !== null;
  const nextInitialProject = initialProjectId ?? "";
  const [projectSelection, setProjectSelection] = useState<{
    workspaceId: string | null;
    id: string;
  } | null>(() =>
    projectsSupported && workspaceId && nextInitialProject
      ? { workspaceId, id: nextInitialProject }
      : null,
  );
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const projectId =
    projectSelection?.workspaceId === workspaceId ? projectSelection.id : "";
  const previousWorkspaceId = useRef(workspaceId);
  const previousInitialProject = useRef(nextInitialProject);
  const projectList = useProjects(api, connection);
  useEffect(() => {
    if (previousWorkspaceId.current !== workspaceId) {
      previousWorkspaceId.current = workspaceId;
      previousInitialProject.current = nextInitialProject;
      setProjectSelection(
        projectsSupported && workspaceId && nextInitialProject
          ? { workspaceId, id: nextInitialProject }
          : null,
      );
      return;
    }
    if (previousInitialProject.current !== nextInitialProject) {
      previousInitialProject.current = nextInitialProject;
      setProjectSelection(
        projectsSupported && workspaceId && nextInitialProject
          ? { workspaceId, id: nextInitialProject }
          : null,
      );
    }
  }, [workspaceId, projectsSupported, nextInitialProject]);
  useEffect(() => {
    if (!projectId) return;
    if (projectList.projects.some((project) => project.id === projectId))
      return;
    const query = projectList.query;
    if (query.hasNextPage && !query.isFetchingNextPage && !query.isError)
      void query.fetchNextPage();
  }, [projectId, projectList.projects, projectList.query]);
  useEffect(() => {
    if (!projectId) return;
    const query = projectList.query;
    if (!query.isSuccess || query.hasNextPage) return;
    if (!projectList.projects.some((project) => project.id === projectId))
      setProjectSelection(null);
  }, [projectId, projectList.projects, projectList.query]);
  const agents = useInfiniteQuery({
    queryKey: ["agents", connection.baseUrl, workspaceId],
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/agents", {
        params: { query: pageParam ? { cursor: pageParam } : {} },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  const all = Array.from(
    new Map(
      (agents.data?.pages.flatMap((page) => page.items) ?? []).map((agent) => [
        agent.id,
        agent,
      ]),
    ).values(),
  );
  const active = all.filter((agent) => !agent.archived);
  const selectedAgentEligible = active.some((agent) => agent.id === agentId);
  useEffect(() => {
    if (agents.hasNextPage && !agents.isFetchingNextPage && !agents.isError)
      void agents.fetchNextPage();
  }, [
    agents.hasNextPage,
    agents.isFetchingNextPage,
    agents.isError,
    agents.fetchNextPage,
  ]);
  useEffect(() => {
    if (
      agents.isSuccess &&
      !agents.hasNextPage &&
      agentId &&
      !active.some((agent) => agent.id === agentId)
    )
      setAgentId("");
  }, [agents.isSuccess, agents.hasNextPage, agentId, active]);
  const create = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/sessions", {
        body: {
          agent_id: agentId,
          ...(projectsSupported && projectId ? { project_id: projectId } : {}),
        },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    onSuccess: (session) => {
      rememberAgent(connection.baseUrl, agentId);
      void cache.invalidateQueries({ queryKey: ["sessions"] });
      onCreated(session.id);
    },
    onError: (e) => {
      if (
        e instanceof ApiError &&
        (e.problem?.code === "agent_archived" ||
          e.problem?.code === "agent_not_found")
      ) {
        setAgentId("");
        void agents.refetch();
      }
      if (e instanceof ApiError && e.problem?.code === "project_not_found") {
        setProjectSelection(null);
        void projectList.query.refetch();
      }
      e instanceof ApiError && e.problem
        ? setProblem(e.problem)
        : setError(e.message || ui.createError);
    },
  });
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
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {agents.isPending && <p>{ui.loadingAgents}</p>}
      {agents.isError && (
        <p role="alert">
          {ui.agentsLoadError}{" "}
          <button type="button" onClick={() => void agents.refetch()}>
            {ui.retry}
          </button>
        </p>
      )}
      {agents.isSuccess && active.length === 0 && (
        <p>
          {ui.noActiveAgents} <a href="#/agents">{ui.createAgent}</a>
        </p>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setError("");
          setProblem(undefined);
          create.mutate();
        }}
      >
        <label>
          {ui.agent}
          <select
            value={agentId}
            onChange={(event) => setAgentId(event.target.value)}
            disabled={agents.isPending || agents.isError || active.length === 0}
            required
          >
            <option value="">{ui.selectAgent}</option>
            {active.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </select>
        </label>
        {projectsSupported && (
          <label>
            {ui.project}
            <select
              value={projectId}
              onChange={(event) =>
                setProjectSelection(
                  event.target.value
                    ? { workspaceId, id: event.target.value }
                    : null,
                )
              }
              disabled={projectList.query.isPending}
            >
              <option value="">{ui.noProject}</option>
              {projectList.projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {projectsSupported && projectList.query.isError && (
          <p role="alert">
            {ui.projectsLoadError}{" "}
            <button
              type="button"
              onClick={() => void projectList.query.refetch()}
            >
              {ui.retry}
            </button>
          </p>
        )}
        {projectsSupported && projectList.query.hasNextPage && (
          <button
            type="button"
            onClick={() => void projectList.query.fetchNextPage()}
            disabled={projectList.query.isFetchingNextPage}
          >
            {projectList.query.isFetchingNextPage
              ? ui.loadingProjects
              : ui.loadMoreProjects}
          </button>
        )}
        <button
          type="submit"
          disabled={
            !agentId ||
            create.isPending ||
            agents.isPending ||
            agents.isError ||
            !selectedAgentEligible
          }
        >
          {create.isPending ? ui.creating : ui.create}
        </button>
      </form>
    </Page>
  );
}
