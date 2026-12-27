import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import { Page } from "../../app/Page";
import { FormActions, InlineActions } from "../../components/actions";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { catalogSort, orderCatalog } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { projectWorkspaceId, useProjects } from "../projects/useProjects";

export const LAST_AGENT_KEY = "aodev.agent";
type GroupMemberDraft = {
  key: string;
  agentId: string;
  displayName: string;
  displayNameEdited: boolean;
  roleIds: string[];
};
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

function foldMentionName(value: string): string {
  return value
    .toLowerCase()
    .replaceAll("ß", "ss")
    .replaceAll("ς", "σ")
    .replaceAll("ſ", "s");
}

function isMentionableName(value: string): boolean {
  const name = value.trim();
  return (
    /^[\p{L}\p{Nd}][\p{L}\p{Nd}\p{M}_-]{0,63}$/u.test(name) &&
    foldMentionName(name) !== "user" &&
    foldMentionName(name) !== "all"
  );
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
  const [extraRoleIds, setExtraRoleIds] = useState<string[]>([]);
  const [groupMembers, setGroupMembers] = useState<GroupMemberDraft[]>([]);
  const multiAgentSupported =
    connection.capabilities.includes("multi-agent-chats");
  const sessionRolesSupported =
    connection.capabilities.includes("session-roles");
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
    queryKey: [
      "agents",
      connection.baseUrl,
      workspaceId,
      ...(catalogSort(connection.capabilities) ? [{ sort: "name" }] : []),
    ],
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/agents", {
        params: {
          query: {
            ...(catalogSort(connection.capabilities)
              ? { sort: "name" as const }
              : {}),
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
  const all = Array.from(
    new Map(
      (agents.data?.pages.flatMap((page) => page.items) ?? []).map((agent) => [
        agent.id,
        agent,
      ]),
    ).values(),
  );
  const active = all.filter((agent) => !agent.archived);
  const selectedAgent = active.find((agent) => agent.id === agentId);
  const inheritedRoleId = selectedAgent?.settings?.role_id ?? "";
  const inheritedRoleName = selectedAgent?.settings?.role_name ?? "";
  const roles = useInfiniteQuery({
    queryKey: [
      "roles",
      connection.baseUrl,
      "session-roles",
      ...(catalogSort(connection.capabilities) ? [{ sort: "name" }] : []),
    ],
    enabled: sessionRolesSupported,
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/roles", {
        params: {
          query: {
            limit: 100,
            ...(catalogSort(connection.capabilities)
              ? { sort: "name" as const }
              : {}),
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
  const roleItems = Array.from(
    new Map(
      (roles.data?.pages.flatMap((page) => page.items) ?? []).map((role) => [
        role.id,
        role,
      ]),
    ).values(),
  );
  const availableRoles = roleItems.filter(
    (role) => !role.archived && role.id !== inheritedRoleId,
  );
  useEffect(() => {
    setExtraRoleIds((previous) =>
      previous.filter((id) => id !== inheritedRoleId),
    );
  }, [inheritedRoleId]);
  const selectedAgentEligible = active.some((agent) => agent.id === agentId);
  const normalizedNames = groupMembers.map((member) =>
    foldMentionName(member.displayName.trim()),
  );
  const groupValid =
    groupMembers.length >= 2 &&
    groupMembers.length <= 4 &&
    groupMembers.every(
      (member) =>
        active.some((agent) => agent.id === member.agentId) &&
        isMentionableName(member.displayName) &&
        member.roleIds.every((id) =>
          roleItems.some((role) => role.id === id && !role.archived),
        ),
    ) &&
    new Set(normalizedNames).size === normalizedNames.length;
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
  async function refreshRejectedRoles() {
    await roles.refetch();
    const selectable = new Set<string>();
    let cursor: string | undefined;
    do {
      const result = await api.GET("/roles", {
        params: {
          query: { limit: 100, ...(cursor ? { cursor } : {}) },
        },
      });
      if (!result.data) break;
      for (const role of result.data.items) {
        if (!role.archived && role.id !== inheritedRoleId)
          selectable.add(role.id);
      }
      cursor = result.data.next_cursor ?? undefined;
    } while (cursor);
    setExtraRoleIds((previous) => previous.filter((id) => selectable.has(id)));
  }
  const create = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/sessions", {
        body: {
          ...(groupMembers.length
            ? {
                agent_participants: groupMembers.map((member) => ({
                  agent_id: member.agentId,
                  display_name: member.displayName.trim(),
                  ...(member.roleIds.length
                    ? { session_role_ids: member.roleIds }
                    : {}),
                })),
                ...(projectsSupported && projectId
                  ? { project_id: projectId }
                  : {}),
              }
            : {
                agent_id: agentId,
                ...(projectsSupported && projectId
                  ? { project_id: projectId }
                  : {}),
                ...(sessionRolesSupported && extraRoleIds.length
                  ? { session_role_ids: extraRoleIds }
                  : {}),
              }),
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
      if (
        e instanceof ApiError &&
        (e.problem?.code === "role_not_found" ||
          e.problem?.code === "role_archived")
      ) {
        void refreshRejectedRoles();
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
            <button title={ui.retry} type="button" onClick={onRetry}>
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
          <button
            title={ui.retry}
            type="button"
            onClick={() => void agents.refetch()}
          >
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
        className="new-chat-form"
        onSubmit={(event) => {
          event.preventDefault();
          setError("");
          setProblem(undefined);
          create.mutate();
        }}
      >
        {multiAgentSupported && groupMembers.length > 0 ? (
          <fieldset>
            <legend>Chat participants</legend>
            {groupMembers.map((member, index) => (
              <fieldset key={member.key}>
                <legend>Participant {index + 1}</legend>
                <label>
                  Agent
                  <select
                    value={member.agentId}
                    onChange={(event) => {
                      const nextAgentId = event.target.value;
                      const nextAgentName =
                        active.find((agent) => agent.id === nextAgentId)
                          ?.name ?? "";
                      setGroupMembers((previous) =>
                        previous.map((item, itemIndex) =>
                          itemIndex === index
                            ? {
                                ...item,
                                agentId: nextAgentId,
                                ...(item.displayNameEdited
                                  ? {}
                                  : { displayName: nextAgentName }),
                              }
                            : item,
                        ),
                      );
                    }}
                    required
                  >
                    <option value="">{ui.selectAgent}</option>
                    {orderCatalog(active).map((agent) => (
                      <option key={agent.id} value={agent.id}>
                        {agent.name}
                      </option>
                    ))}
                  </select>
                </label>
                {!isMentionableName(member.displayName) && (
                  <output>
                    Use a unique name starting with a letter or number. Names
                    may also contain combining marks, underscores, and hyphens;
                    “user” and “all” are reserved.
                  </output>
                )}
                <label>
                  Display name
                  <input
                    value={member.displayName}
                    maxLength={64}
                    onChange={(event) =>
                      setGroupMembers((previous) =>
                        previous.map((item, itemIndex) =>
                          itemIndex === index
                            ? {
                                ...item,
                                displayName: event.target.value,
                                displayNameEdited: true,
                              }
                            : item,
                        ),
                      )
                    }
                    required
                  />
                </label>
                {sessionRolesSupported &&
                  roleItems
                    .filter((role) => !role.archived)
                    .map((role) => (
                      <label key={role.id}>
                        <input
                          type="checkbox"
                          checked={member.roleIds.includes(role.id)}
                          onChange={(event) =>
                            setGroupMembers((previous) =>
                              previous.map((item, itemIndex) =>
                                itemIndex !== index
                                  ? item
                                  : {
                                      ...item,
                                      roleIds: event.target.checked
                                        ? [...item.roleIds, role.id]
                                        : item.roleIds.filter(
                                            (id) => id !== role.id,
                                          ),
                                    },
                              ),
                            )
                          }
                        />
                        {role.name}
                      </label>
                    ))}
                {groupMembers.length > 2 && (
                  <InlineActions>
                    <Button
                      size="sm"
                      type="button"
                      onClick={() =>
                        setGroupMembers((previous) =>
                          previous.filter((_, i) => i !== index),
                        )
                      }
                    >
                      {ui.removeParticipant}
                    </Button>
                  </InlineActions>
                )}
              </fieldset>
            ))}
            <InlineActions>
              <Button
                size="sm"
                type="button"
                onClick={() => setGroupMembers([])}
              >
                {ui.useOneAgent}
              </Button>
              {groupMembers.length < 4 && (
                <Button
                  size="sm"
                  type="button"
                  onClick={() =>
                    setGroupMembers((previous) => [
                      ...previous,
                      {
                        key: crypto.randomUUID(),
                        agentId: "",
                        displayName: "",
                        displayNameEdited: false,
                        roleIds: [],
                      },
                    ])
                  }
                >
                  {ui.addParticipant}
                </Button>
              )}
            </InlineActions>
          </fieldset>
        ) : (
          <label>
            {ui.agent}
            <select
              value={agentId}
              onChange={(event) => setAgentId(event.target.value)}
              disabled={
                agents.isPending || agents.isError || active.length === 0
              }
              required
            >
              <option value="">{ui.selectAgent}</option>
              {orderCatalog(active).map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {multiAgentSupported && groupMembers.length === 0 && (
          <InlineActions>
            <Button
              size="sm"
              type="button"
              disabled={!selectedAgentEligible}
              onClick={() =>
                setGroupMembers([
                  {
                    key: crypto.randomUUID(),
                    agentId,
                    displayName: selectedAgent?.name ?? "Agent 1",
                    displayNameEdited: false,
                    roleIds: [...extraRoleIds],
                  },
                  {
                    key: crypto.randomUUID(),
                    agentId: "",
                    displayName: "",
                    displayNameEdited: false,
                    roleIds: [],
                  },
                ])
              }
            >
              {ui.addAnotherAgent}
            </Button>
          </InlineActions>
        )}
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
              title={ui.retry}
              type="button"
              onClick={() => void projectList.query.refetch()}
            >
              {ui.retry}
            </button>
          </p>
        )}
        {projectsSupported && projectList.query.hasNextPage && (
          <button
            title={
              projectList.query.isFetchingNextPage
                ? ui.loadingProjects
                : ui.loadMoreProjects
            }
            type="button"
            onClick={() => void projectList.query.fetchNextPage()}
            disabled={projectList.query.isFetchingNextPage}
          >
            {projectList.query.isFetchingNextPage
              ? ui.loadingProjects
              : ui.loadMoreProjects}
          </button>
        )}
        {sessionRolesSupported && groupMembers.length === 0 && (
          <fieldset>
            <legend>{ui.sessionRoles}</legend>
            <p>
              {ui.agentRole}:{" "}
              {inheritedRoleName ? inheritedRoleName : ui.noAgentRole}
            </p>
            {roles.isPending && <p>{ui.loadingRoles}</p>}
            {roles.isError && (
              <p role="alert">
                {ui.rolesLoadError}{" "}
                <button
                  title={ui.retry}
                  type="button"
                  onClick={() => void roles.refetch()}
                >
                  {ui.retry}
                </button>
              </p>
            )}
            {roles.isSuccess && availableRoles.length === 0 && (
              <p>{ui.noAvailableRoles}</p>
            )}
            {orderCatalog(availableRoles).map((role) => (
              <label key={role.id}>
                <input
                  type="checkbox"
                  checked={extraRoleIds.includes(role.id)}
                  onChange={(event) =>
                    setExtraRoleIds((previous) =>
                      event.target.checked
                        ? [...previous, role.id]
                        : previous.filter((id) => id !== role.id),
                    )
                  }
                />
                {role.name}
              </label>
            ))}
            {roles.hasNextPage && (
              <button
                title={
                  roles.isFetchingNextPage ? ui.loadingRoles : ui.loadMoreRoles
                }
                type="button"
                onClick={() => void roles.fetchNextPage()}
                disabled={roles.isFetchingNextPage}
              >
                {roles.isFetchingNextPage ? ui.loadingRoles : ui.loadMoreRoles}
              </button>
            )}
          </fieldset>
        )}
        <FormActions>
          <Button
            variant="primary"
            type="submit"
            disabled={
              (groupMembers.length ? !groupValid : !agentId) ||
              create.isPending ||
              agents.isPending ||
              agents.isError ||
              !selectedAgentEligible
            }
          >
            {create.isPending ? ui.creating : ui.create}
          </Button>
        </FormActions>
      </form>
    </Page>
  );
}
