import {
  type InfiniteData,
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Archive, Save, X } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { routeHref } from "../../app/routes";
import { ActionButton, FormActions } from "../../components/actions";
import { ConfirmDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import {
  Button,
  EmptyState,
  KeyValueList,
  RelationshipList,
  StatusDot,
  Switch,
} from "../../components/ui";
import {
  catalogSort,
  orderByName,
  orderCatalog,
} from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import { useBackendModelCatalog } from "../backends/useBackendModelCatalog";
import type { ConnectionInfo } from "../connection/Connection";
import { useRelationshipAgents } from "../settings/useRelationshipCollections";
import {
  type DiskSkill,
  type Skill,
  type SkillCatalogEntry,
  useDiskSkills,
  useProjectSkillCatalog,
  useSkills,
} from "../skills/useSkills";
import { BackendsLayout } from "../system/BackendsLayout";
import { fetchAffectedChats } from "./affectedChats";
import { AgentLayeredSettings, SettingSwitch } from "./Roles";
import { settingsWriteOptions } from "./settingsWrites";

type Agent = components["schemas"]["Agent"];
type DelegationSettings = components["schemas"]["DelegationSettings"];
type SkillPage = components["schemas"]["SkillPage"];
type DiskSkillPage = components["schemas"]["DiskSkillPage"];
type SkillCatalogPage = components["schemas"]["SkillCatalogPage"];

type SkillSource = "built-in" | "system" | "workspace" | "project" | "unknown";

type SkillOption = {
  name: string;
  description: string;
  scope?: string;
  source: SkillSource;
};

/** Catalogue options shown by the picker, before retained fallback rows. */
function buildCatalogSkillOptions({
  skillRefsSupported,
  diskSkillsSupported,
  selectedWorkspace,
  managed,
  disk,
  project,
}: {
  skillRefsSupported: boolean;
  diskSkillsSupported: boolean;
  selectedWorkspace: string | null;
  managed: readonly Skill[];
  disk: readonly DiskSkill[];
  project: readonly SkillCatalogEntry[];
}) {
  const options = new Map<string, SkillOption>();
  for (const skill of managed) {
    const key = skillRefsSupported ? skill.skill_ref : skill.id;
    if (key)
      options.set(key, {
        name: skill.name,
        description: skill.description,
        scope: skillRefsSupported ? ui.globalScope : undefined,
        source: "system",
      });
  }
  for (const skill of disk) {
    const ref = skill.skill_ref;
    if (
      diskSkillsSupported &&
      ref &&
      (skill.origin === "built-in" ||
        !selectedWorkspace ||
        ref.split("/")[1] === selectedWorkspace)
    ) {
      options.set(ref, {
        name: skill.name,
        description: skill.description,
        source: skill.origin === "built-in" ? "built-in" : skill.origin,
        scope:
          skill.origin === "built-in"
            ? ui.builtInScope
            : ui.diskSkillScope(
                skill.origin === "project"
                  ? ui.projectScope
                  : ui.workspaceScope,
                skill.scope_label,
              ),
      });
    }
  }
  for (const skill of project) {
    options.set(skill.skill_ref, {
      name: skill.name,
      description: skill.description,
      scope: ui.diskSkillScope(ui.projectScope, skill.scope_label),
      source: "project",
    });
  }
  return options;
}

type PagedQuery<T> = {
  isPending: boolean;
  isError: boolean;
  refetch: () => Promise<{ isError: boolean; error?: unknown }>;
  fetchNextPage: () => Promise<{
    isError: boolean;
    error?: unknown;
    data?: { pages: T[] };
  }>;
};

/** Complete every loaded catalogue page so defaults and Select all see them. */
async function loadEveryPage<T>(query: PagedQuery<T>) {
  if (query.isPending || query.isError) {
    const refetched = await query.refetch();
    if (refetched.isError)
      throw refetched.error ?? new Error("page load failed");
  }
  let previousPages = 0;
  let data: { pages: T[] } | undefined;
  for (let page = 0; page < 500; page += 1) {
    const state = await query.fetchNextPage();
    if (state.isError) throw state.error ?? new Error("page load failed");
    data = state.data;
    const loaded = data?.pages.length ?? 0;
    if (loaded <= previousPages) break;
    previousPages = loaded;
  }
  return data;
}

function sameSelection(a: readonly string[], b: readonly string[]) {
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

const memoryToolOptions = [
  ["memory_read", ui.memoryReadTool],
  ["memory_add", ui.memoryAddTool],
  ["memory_update", ui.memoryUpdateTool],
  ["memory_delete", ui.memoryDeleteTool],
] as const;

const defaultMemoryTools = memoryToolOptions.map(([tool]) => tool);
type MemoryPermission = (typeof defaultMemoryTools)[number];

function legacyManagedId(ref: string): string | undefined {
  const separator = ref.lastIndexOf("~");
  if (!ref.startsWith("/*/") || separator < 0) return;
  try {
    return decodeURIComponent(ref.slice(separator + 1));
  } catch {
    return;
  }
}

const AGENT_LIST_WIDTH_KEY = "aodev.agentListWidth";

type AgentPage = components["schemas"]["AgentPage"];

export function Agents({
  connection,
  onUnauthorized,
  selectedId,
  onSelect,
  onClearSelection,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  selectedId?: string;
  onSelect: (agentId: string) => void;
  onClearSelection: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [archiving, setArchiving] = useState<Agent | null>(null);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const workspaceId = connection.active_workspace_id ?? null;
  const scopeSupported = connection.capabilities.includes("agent-scope");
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
  const backends = useQuery({
    queryKey: ["backends", connection.baseUrl],
    queryFn: async () => {
      const result = await api.GET("/backends");
      if (!result.data) throw new ApiError(result.response.status);
      return result.data.backends;
    },
  });
  const items = Array.from(
    new Map(
      (agents.data?.pages.flatMap((page) => page.items) ?? []).map((item) => [
        item.id,
        item,
      ]),
    ).values(),
  );
  const selectedFromList = selectedId
    ? items.find((item) => item.id === selectedId)
    : undefined;
  const detail = useQuery({
    queryKey: ["agent", connection.baseUrl, workspaceId, selectedId],
    enabled: !!selectedId && !selectedFromList,
    queryFn: async () => {
      const result = await api.GET("/agents/{agent_id}", {
        params: { path: { agent_id: selectedId ?? "" } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const selectedAgent = selectedFromList ?? detail.data;
  const eligible = (agent: Agent) =>
    !scopeSupported ||
    (agent.workspace_id ?? null) === null ||
    agent.workspace_id === workspaceId;
  // A different selection, browser history or workspace changes end any draft
  // so a stale form cannot sit beside another agent's identity.
  const previousSelection = useRef(selectedId);
  useEffect(() => {
    if (previousSelection.current === selectedId) return;
    previousSelection.current = selectedId;
    setCreating(false);
  }, [selectedId]);
  function selectAgent(agentId: string) {
    setCreating(false);
    onSelect(agentId);
  }
  const reconcile = (saved: Agent) => {
    cache.setQueryData(
      ["agent", connection.baseUrl, workspaceId, saved.id],
      saved,
    );
    cache.setQueryData<InfiniteData<AgentPage, string>>(
      [
        "agents",
        connection.baseUrl,
        workspaceId,
        ...(catalogSort(connection.capabilities) ? [{ sort: "name" }] : []),
      ],
      (current) =>
        current
          ? {
              ...current,
              pages: current.pages.map((page) => ({
                ...page,
                items: page.items.map((item) =>
                  item.id === saved.id ? saved : item,
                ),
              })),
            }
          : current,
    );
    void cache.invalidateQueries({ queryKey: ["agents", connection.baseUrl] });
  };
  function handleSaved(saved: Agent) {
    reconcile(saved);
    setCreating(false);
    if (saved.id !== selectedId) selectAgent(saved.id);
  }
  async function archive(agent: Agent) {
    setError("");
    setProblem(undefined);
    try {
      const result = await api.POST("/agents/{agent_id}/archive", {
        params: { path: { agent_id: agent.id } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      reconcile(result.data);
      setArchiving(null);
    } catch (e) {
      e instanceof ApiError && e.problem
        ? setProblem(e.problem)
        : setError(e instanceof Error ? e.message : ui.agentSaveError);
    }
  }

  let detailContent: ReactNode;
  if (creating) {
    detailContent = (
      <AgentForm
        executors={items}
        loadMoreExecutors={
          agents.hasNextPage ? () => void agents.fetchNextPage() : undefined
        }
        key="new"
        agent={null}
        backends={backends.data ?? []}
        api={api}
        connection={connection}
        onClose={() => setCreating(false)}
        onSaved={handleSaved}
      />
    );
  } else if (!selectedId) {
    detailContent =
      items.length > 0 ? (
        <EmptyState title={ui.agentsSelectPrompt} headingLevel={3} />
      ) : null;
  } else if (selectedAgent && !eligible(selectedAgent)) {
    detailContent = (
      <EmptyState
        title={ui.agentUnavailable}
        description={ui.agentUnavailableInWorkspace}
        headingLevel={3}
      />
    );
  } else if (selectedAgent?.archived) {
    detailContent = (
      <AgentDetail agent={selectedAgent} showScope={scopeSupported} />
    );
  } else if (selectedAgent) {
    detailContent = (
      <AgentForm
        executors={items}
        loadMoreExecutors={
          agents.hasNextPage ? () => void agents.fetchNextPage() : undefined
        }
        key={`${selectedAgent.id}:${connection.baseUrl}:${workspaceId}`}
        agent={selectedAgent}
        backends={backends.data ?? []}
        api={api}
        connection={connection}
        onClose={onClearSelection}
        onArchive={() => setArchiving(selectedAgent)}
        onSaved={handleSaved}
      />
    );
  } else if (detail.isPending) {
    detailContent = <p>{ui.loadingAgent}</p>;
  } else if (
    detail.isError &&
    detail.error instanceof ApiError &&
    detail.error.status === 404
  ) {
    detailContent = (
      <EmptyState
        title={ui.agentNotFound}
        description={ui.agentNotInList}
        headingLevel={3}
      />
    );
  } else if (detail.isError) {
    detailContent = (
      <p role="alert">
        {ui.agentLoadError}{" "}
        <Button size="sm" onClick={() => void detail.refetch()}>
          {ui.retry}
        </Button>
      </p>
    );
  } else {
    detailContent = (
      <EmptyState
        title={ui.agentNotFound}
        description={ui.agentNotInList}
        headingLevel={3}
      />
    );
  }

  return (
    <Page
      title={ui.agents}
      focusKey={selectedId ?? (creating ? "new" : "list")}
    >
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      <BackendsLayout
        storageKey={AGENT_LIST_WIDTH_KEY}
        resizeLabel={ui.resizeAgentList}
        list={
          <AgentList
            entries={items}
            selectedId={selectedId}
            creating={creating}
            loading={agents.isPending}
            failed={agents.isError && !agents.data}
            pageFailed={agents.isFetchNextPageError}
            hasNextPage={agents.hasNextPage}
            fetchingNextPage={agents.isFetchingNextPage}
            onCreate={() => {
              setCreating(true);
            }}
            onSelect={selectAgent}
            onRetry={() => void agents.refetch()}
            onLoadMore={() => void agents.fetchNextPage()}
          />
        }
      >
        <div className="backend-detail-pane">{detailContent}</div>
      </BackendsLayout>
      <ConfirmDialog
        open={!!archiving}
        onOpenChange={(open) => {
          if (!open) setArchiving(null);
        }}
        title={ui.archiveAgent}
        description={ui.archiveAgentDescription(archiving?.name ?? "")}
        cancelLabel={ui.cancel}
        confirmLabel={ui.archive}
        onConfirm={() => archiving && void archive(archiving)}
      />
    </Page>
  );
}

function AgentList({
  entries,
  selectedId,
  creating,
  loading,
  failed,
  pageFailed,
  hasNextPage,
  fetchingNextPage,
  onCreate,
  onSelect,
  onRetry,
  onLoadMore,
}: {
  entries: readonly Agent[];
  selectedId: string | undefined;
  creating: boolean;
  loading: boolean;
  failed: boolean;
  pageFailed: boolean;
  hasNextPage: boolean;
  fetchingNextPage: boolean;
  onCreate: () => void;
  onSelect: (agentId: string) => void;
  onRetry: () => void;
  onLoadMore: () => void;
}) {
  const [filter, setFilter] = useState("");
  const query = filter.trim().toLowerCase();
  const visible = query
    ? entries.filter(
        (entry) =>
          entry.id.toLowerCase().includes(query) ||
          entry.name.toLowerCase().includes(query),
      )
    : entries;
  return (
    <div className="backend-list-pane">
      <div className="backend-list-add">
        <Button variant="primary" onClick={onCreate}>
          {ui.createAgent}
        </Button>
      </div>
      <label className="backend-list-filter">
        <span>{ui.filterAgents}</span>
        <input
          type="search"
          size={1}
          value={filter}
          onChange={(event) => setFilter(event.currentTarget.value)}
        />
      </label>
      {loading ? (
        <p className="muted">{ui.loadingAgents}</p>
      ) : failed ? (
        <p role="alert">
          {ui.agentsLoadError}{" "}
          <Button size="sm" onClick={onRetry}>
            {ui.retry}
          </Button>
        </p>
      ) : entries.length === 0 ? (
        <p className="muted">{ui.noAgents}</p>
      ) : visible.length === 0 ? (
        <p className="muted">{ui.agentsFilterEmpty}</p>
      ) : (
        <ul className="backend-list" aria-label={ui.agentsListHeading}>
          {orderCatalog(visible).map((entry) => (
            <li key={entry.id} className="backend-list-item">
              <a
                className="backend-list-link"
                href={routeHref({ name: "agent", agentId: entry.id })}
                aria-current={
                  entry.id === selectedId && !creating ? "true" : undefined
                }
                onClick={(event) => {
                  if (
                    event.button !== 0 ||
                    event.metaKey ||
                    event.ctrlKey ||
                    event.shiftKey ||
                    event.altKey
                  )
                    return;
                  event.preventDefault();
                  onSelect(entry.id);
                }}
              >
                <span className="backend-list-main">
                  <StatusDot
                    status={entry.archived ? "unknown" : "ok"}
                    label={entry.archived ? ui.archived : ui.active}
                  />
                  <span className="backend-list-name">{entry.name}</span>
                </span>
              </a>
            </li>
          ))}
        </ul>
      )}
      {!loading && !failed && pageFailed && (
        <p role="alert">
          {ui.agentsLoadError}{" "}
          <Button size="sm" onClick={onLoadMore}>
            {ui.retry}
          </Button>
        </p>
      )}
      {!loading && !failed && !pageFailed && hasNextPage && (
        <Button size="sm" onClick={onLoadMore} disabled={fetchingNextPage}>
          {fetchingNextPage ? ui.loadingAgents : ui.loadMore}
        </Button>
      )}
    </div>
  );
}

function AgentDetail({
  agent,
  showScope,
}: {
  agent: Agent;
  showScope: boolean;
}) {
  return (
    <section className="agent-form agent-detail">
      <h2>{agent.name}</h2>
      <p className="session-meta">{ui.archived}</p>
      <KeyValueList
        items={[
          { label: ui.backend, value: agent.backend_id },
          {
            label: ui.agentModel,
            value: agent.model ?? ui.backendDefaultModel,
          },
          { label: ui.maxSteps, value: String(agent.max_steps) },
          ...(showScope
            ? [
                {
                  label: ui.agentScope,
                  value: agent.workspace_id
                    ? ui.workspaceScope
                    : ui.globalScope,
                },
              ]
            : []),
          {
            label: ui.systemPrompt,
            value: (
              <span className="agent-detail-prompt">
                {agent.system_prompt || ui.dash}
              </span>
            ),
          },
        ]}
      />
    </section>
  );
}

function AgentForm({
  agent,
  backends,
  api,
  connection,
  onClose,
  onArchive,
  onSaved,
  executors,
  loadMoreExecutors,
}: {
  agent: Agent | null;
  backends: components["schemas"]["Backend"][];
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  onClose: () => void;
  onArchive?: () => void;
  onSaved: (agent: Agent) => void;
  executors: readonly Agent[];
  loadMoreExecutors?: () => void;
}) {
  const [name, setName] = useState(agent?.name ?? "");
  const [backend, setBackend] = useState(
    agent?.backend_id ?? backends[0]?.id ?? "",
  );
  const [model, setModel] = useState(agent?.model ?? "");
  const [prompt, setPrompt] = useState(agent?.system_prompt ?? "");
  const [steps, setSteps] = useState(agent?.max_steps ?? 100);
  const scopeSupported = connection.capabilities.includes("agent-scope");
  const workspaceId = connection.active_workspace_id ?? null;
  const creating = agent === null;
  const rolesSupported = connection.capabilities.includes("agent-roles");
  const layeredEdit = rolesSupported && !!agent;
  const roles = useInfiniteQuery({
    queryKey: [
      "roles",
      connection.baseUrl,
      "agent-assignment",
      ...(catalogSort(connection.capabilities) ? [{ sort: "name" }] : []),
    ],
    enabled: rolesSupported,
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
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
  const [roleId, setRoleId] = useState(agent?.settings?.role_id ?? "");
  const roleItems = orderCatalog(
    roles.data?.pages.flatMap((page) => page.items) ?? [],
  );
  const selectedRole = roleItems.find((role) => role.id === roleId);
  const [savingRole, setSavingRole] = useState(false);
  async function saveRoleAssignment() {
    if (
      !agent ||
      !rolesSupported ||
      savingRole ||
      roleId === (agent.settings?.role_id ?? "")
    )
      return;
    setSavingRole(true);
    try {
      const result = await api.PATCH("/agents/{agent_id}", {
        ...settingsWriteOptions(connection),
        params: { path: { agent_id: agent.id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { settings: { role_id: roleId || null } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      onSaved(result.data);
    } catch (e) {
      setError(e instanceof Error ? e.message : ui.agentSaveError);
    } finally {
      setSavingRole(false);
    }
  }
  const delegationSupported = connection.capabilities.includes(
    "subagent-delegation",
  );
  const initialDelegation = {
    max_active: agent?.delegation?.max_active ?? 3,
    max_depth: agent?.delegation?.max_depth ?? 2,
    executors: agent?.delegation?.executors ?? [],
  };
  const [delegation, setDelegation] =
    useState<Required<DelegationSettings>>(initialDelegation);
  const delegationChanged =
    delegationSupported &&
    JSON.stringify(delegation) !== JSON.stringify(initialDelegation);
  const eligibleExecutors = executors.filter(
    (executor) =>
      !executor.archived &&
      (!executor.workspace_id || executor.workspace_id === workspaceId),
  );
  const availableExecutors = eligibleExecutors.filter(
    (executor) => !delegation.executors.some(({ id }) => id === executor.id),
  );
  const [scope, setScope] = useState<"global" | "workspace">(
    agent?.workspace_id ? "workspace" : "global",
  );
  const releaseDefaults = useQuery({
    queryKey: [
      "agent-defaults",
      connection.baseUrl,
      scope === "workspace" ? workspaceId : null,
    ],
    enabled: rolesSupported && creating,
    queryFn: async () => {
      const contextWorkspace = scope === "workspace" ? workspaceId : null;
      const result = await api.GET("/agent-defaults", {
        params: {
          query: contextWorkspace ? { workspace_id: contextWorkspace } : {},
        },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const skillsSupported = connection.capabilities.includes("skills");
  const integrationsSupported =
    connection.capabilities.includes("integrations");
  const memoryToolsSupported =
    connection.capabilities.includes("agent-memory-tools");
  const systemInformationSupported = connection.capabilities.includes(
    "agent-system-information",
  );
  const [systemInformation, setSystemInformation] = useState(
    agent
      ? (agent.system_information_enabled ?? false)
      : systemInformationSupported,
  );
  const [proposalPin, setProposalPin] = useState<boolean>();
  const proposalSettingSupported =
    typeof releaseDefaults.data?.values.change_plans === "boolean";
  const inheritedProposal =
    selectedRole?.effective?.change_plans ??
    releaseDefaults.data?.values.change_plans ??
    false;
  const mcpIntegrationsSupported =
    integrationsSupported &&
    connection.capabilities.includes("mcp-integrations");
  const integrationCatalogue = useQuery({
    queryKey: ["integrations", connection.baseUrl],
    enabled: integrationsSupported,
    queryFn: async () => {
      const result = await api.GET("/integrations");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const mcpIntegrationCatalogue = useQuery({
    queryKey: ["mcp-integrations", connection.baseUrl],
    enabled: mcpIntegrationsSupported,
    queryFn: async () => {
      const result = await api.GET("/mcp-integrations");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const integrationOptions = [
    ...(integrationCatalogue.data ?? []).map((item) => ({
      id: item.id,
      name: item.name,
      status: item.status,
      source: "native" as const,
    })),
    ...(mcpIntegrationsSupported
      ? (mcpIntegrationCatalogue.data ?? []).map((item) => ({
          id: item.id,
          name: item.name,
          status: item.status,
          source: "mcp" as const,
        }))
      : []),
  ];
  const originalIntegrations = agent?.integration_ids ?? [];
  const [integrationSelection, setIntegrationSelection] =
    useState<string[]>(originalIntegrations);
  const integrationsChanged =
    !layeredEdit &&
    (integrationSelection.length !== originalIntegrations.length ||
      integrationSelection.some(
        (id, index) => id !== originalIntegrations[index],
      ));
  const allIntegrationCatalogIds = integrationOptions.map((item) => item.id);
  const parentIntegrationValues =
    (rolesSupported ? selectedRole?.effective?.integrations : undefined) ??
    releaseDefaults.data?.values?.integrations ??
    {};
  const automaticIntegrationIds = !creating
    ? []
    : [
        ...(integrationCatalogue.data ?? []).map((item) => item.id),
        ...(mcpIntegrationsSupported
          ? (mcpIntegrationCatalogue.data ?? [])
              .filter((item) => Boolean(parentIntegrationValues[item.id]))
              .map((item) => item.id)
          : []),
      ];
  const automaticIntegrationKey = automaticIntegrationIds.join("\u0000");
  const automaticIntegrationIdsRef = useRef(automaticIntegrationIds);
  automaticIntegrationIdsRef.current = automaticIntegrationIds;
  const previousAutomaticIntegrations = useRef<string[]>([]);
  const manualIntegrationAdded = useRef(new Set<string>());
  const manualIntegrationRemoved = useRef(new Set<string>());
  const [integrationBulkBusy, setIntegrationBulkBusy] = useState(false);
  const [integrationBulkFailed, setIntegrationBulkFailed] = useState(false);
  const allIntegrationCatalogIdsRef = useRef(allIntegrationCatalogIds);
  allIntegrationCatalogIdsRef.current = allIntegrationCatalogIds;
  // biome-ignore lint/correctness/useExhaustiveDependencies: automatic selections follow catalog and role changes.
  useEffect(() => {
    if (agent || !integrationsSupported) {
      previousAutomaticIntegrations.current =
        automaticIntegrationIdsRef.current;
      return;
    }
    const automaticIds = automaticIntegrationIdsRef.current;
    setIntegrationSelection((current) => {
      const automatic = new Set(automaticIds);
      const previous = new Set(previousAutomaticIntegrations.current);
      const next = current.filter(
        (id) =>
          manualIntegrationAdded.current.has(id) ||
          automatic.has(id) ||
          (!manualIntegrationRemoved.current.has(id) && !previous.has(id)),
      );
      for (const id of automaticIds) {
        if (!next.includes(id) && !manualIntegrationRemoved.current.has(id))
          next.push(id);
      }
      return sameSelection(next, current) ? current : next;
    });
    previousAutomaticIntegrations.current = automaticIds;
  }, [
    agent,
    automaticIntegrationKey,
    integrationsSupported,
    mcpIntegrationsSupported,
  ]);
  function setIntegrationChecked(id: string, included: boolean) {
    if (included) {
      manualIntegrationAdded.current.add(id);
      manualIntegrationRemoved.current.delete(id);
    } else {
      manualIntegrationRemoved.current.add(id);
      manualIntegrationAdded.current.delete(id);
    }
    setIntegrationSelection((current) =>
      included
        ? current.includes(id)
          ? current
          : [...current, id]
        : current.filter((value) => value !== id),
    );
  }
  function applyIntegrationBulkSelection(
    ids: readonly string[],
    removedSnapshot: Set<string>,
  ) {
    const newerExclusions = new Set(
      [...manualIntegrationRemoved.current].filter(
        (id) => !removedSnapshot.has(id),
      ),
    );
    const additions = ids.filter((id) => !newerExclusions.has(id));
    for (const id of additions) {
      manualIntegrationRemoved.current.delete(id);
      manualIntegrationAdded.current.add(id);
    }
    setIntegrationSelection((current) => {
      const next = [...current];
      for (const id of additions) if (!next.includes(id)) next.push(id);
      return sameSelection(next, current) ? current : next;
    });
  }
  async function selectAllIntegrations() {
    setIntegrationBulkFailed(false);
    setIntegrationBulkBusy(true);
    const removedSnapshot = new Set(manualIntegrationRemoved.current);
    let ids = allIntegrationCatalogIdsRef.current;
    try {
      let nativeIds = (integrationCatalogue.data ?? []).map((item) => item.id);
      if (!integrationCatalogue.data) {
        const result = await integrationCatalogue.refetch();
        if (result.isError || !result.data)
          throw result.error ?? new Error("integration catalog unavailable");
        nativeIds = result.data.map((item) => item.id);
      }
      let mcpIds: string[] = [];
      if (mcpIntegrationsSupported) {
        let mcpData = mcpIntegrationCatalogue.data;
        if (!mcpData) {
          const result = await mcpIntegrationCatalogue.refetch();
          if (result.isError || !result.data)
            throw result.error ?? new Error("MCP catalog unavailable");
          mcpData = result.data;
        }
        mcpIds = mcpData.map((item) => item.id);
      }
      ids = [...nativeIds, ...mcpIds];
    } catch {
      setIntegrationBulkFailed(true);
      setIntegrationBulkBusy(false);
      return;
    }
    applyIntegrationBulkSelection(ids, removedSnapshot);
    setIntegrationBulkBusy(false);
  }
  function clearIntegrations() {
    for (const id of integrationSelection) {
      manualIntegrationRemoved.current.add(id);
      manualIntegrationAdded.current.delete(id);
    }
    setIntegrationSelection([]);
    setIntegrationBulkFailed(false);
  }
  const integrationDefaultsPending =
    creating &&
    integrationsSupported &&
    (integrationCatalogue.isPending ||
      (mcpIntegrationsSupported && mcpIntegrationCatalogue.isPending));
  const integrationDefaultsIncomplete =
    creating &&
    integrationsSupported &&
    !integrationDefaultsPending &&
    (integrationCatalogue.isError ||
      (mcpIntegrationsSupported && mcpIntegrationCatalogue.isError));
  const inheritedMemoryTools = defaultMemoryTools.filter(
    (tool) =>
      selectedRole?.effective?.tools?.[tool] ??
      releaseDefaults.data?.values.tools?.[tool] ??
      true,
  );
  const originalMemoryTools = !memoryToolsSupported
    ? []
    : agent
      ? (agent.memory_tools ?? []).filter((tool) =>
          defaultMemoryTools.includes(tool),
        )
      : inheritedMemoryTools;
  const [memoryPins, setMemoryPins] = useState<
    Partial<Record<MemoryPermission, boolean>>
  >({});
  const memoryToolSelection = [
    ...originalMemoryTools.filter((tool) => memoryPins[tool] !== false),
    ...(Object.keys(memoryPins) as MemoryPermission[]).filter(
      (tool) => memoryPins[tool] && !originalMemoryTools.includes(tool),
    ),
  ];
  const memoryToolsChanged =
    !layeredEdit && !sameSelection(memoryToolSelection, originalMemoryTools);
  const skillRefsSupported =
    connection.capabilities.includes("skill-references");
  const diskSkillsSupported =
    skillRefsSupported && connection.capabilities.includes("disk-skills");
  const builtInSkillsSupported =
    diskSkillsSupported && connection.capabilities.includes("built-in-skills");
  const originalSkills =
    (skillRefsSupported ? agent?.skill_refs : agent?.skill_ids) ?? [];
  const [skillSelection, setSkillSelection] =
    useState<string[]>(originalSkills);
  const [skillSources, setSkillSources] = useState<
    Set<Exclude<SkillSource, "unknown">>
  >(new Set());
  const selectedManagedIds = skillRefsSupported
    ? [
        ...new Set(
          skillSelection.map(legacyManagedId).filter((id) => id !== undefined),
        ),
      ]
    : skillSelection;
  // Creation loads all eligible defaults in legacy attachment order.
  const sort = creating ? undefined : catalogSort(connection.capabilities);
  const legacySkillCatalogue = useSkills(
    api,
    connection.baseUrl,
    selectedManagedIds,
    skillsSupported && !sort,
  );
  const legacyDiskCatalogue = useDiskSkills(
    api,
    connection.baseUrl,
    diskSkillsSupported && !sort,
    builtInSkillsSupported,
    undefined,
    workspaceId,
  );
  const legacyProjectCatalogue = useProjectSkillCatalog(
    api,
    connection,
    skillRefsSupported,
    null,
  );
  const sortedSkills = useSkills(
    api,
    connection.baseUrl,
    selectedManagedIds,
    skillsSupported && !!sort,
    sort,
  );
  const sortedDisk = useDiskSkills(
    api,
    connection.baseUrl,
    diskSkillsSupported && !!sort,
    builtInSkillsSupported,
    sort,
    workspaceId,
  );
  const sortedProjects = useProjectSkillCatalog(
    api,
    connection,
    skillRefsSupported && !!sort,
    sort,
  );
  const [revealLegacySkills, setRevealLegacySkills] = useState(false);
  const skillCatalogue = sort ? sortedSkills : legacySkillCatalogue;
  const diskCatalogue = sort ? sortedDisk : legacyDiskCatalogue;
  const projectCatalogue = sort ? sortedProjects : legacyProjectCatalogue;
  const selectedWorkspace = scope === "workspace" ? workspaceId : null;
  const catalogSkillOptions = buildCatalogSkillOptions({
    skillRefsSupported,
    diskSkillsSupported,
    selectedWorkspace,
    managed: [
      ...skillCatalogue.skills,
      ...(revealLegacySkills && sort ? legacySkillCatalogue.skills : []),
    ],
    disk: [
      ...diskCatalogue.skills,
      ...(revealLegacySkills && sort ? legacyDiskCatalogue.skills : []),
    ],
    project: [
      ...projectCatalogue.entries,
      ...(revealLegacySkills && sort ? legacyProjectCatalogue.entries : []),
    ],
  });
  const skillOptions = new Map(catalogSkillOptions);
  for (const key of [...originalSkills, ...skillSelection]) {
    if (skillOptions.has(key)) continue;
    const id = skillRefsSupported ? legacyManagedId(key) : key;
    const managed = id
      ? (skillCatalogue.skills.find((skill) => skill.id === id) ??
        skillCatalogue.selectedById.get(id))
      : undefined;
    const legacy = skillRefsSupported && key.startsWith("/*/");
    skillOptions.set(key, {
      name: managed?.name ?? key,
      description: managed?.description ?? (legacy ? "" : ui.skillUnavailable),
      scope: legacy ? ui.legacySkillLookup : undefined,
      source: managed ? "system" : "unknown",
    });
  }
  const automaticSkillOptions = buildCatalogSkillOptions({
    skillRefsSupported,
    diskSkillsSupported,
    selectedWorkspace,
    managed: legacySkillCatalogue.skills,
    disk: legacyDiskCatalogue.skills,
    project: legacyProjectCatalogue.entries,
  });
  const automaticSkillDefaults = creating
    ? [...automaticSkillOptions]
        .filter(
          ([, skill]) =>
            skill.source === "system" ||
            skill.source === "built-in" ||
            (selectedWorkspace !== null &&
              (skill.source === "workspace" || skill.source === "project")),
        )
        .map(([key]) => key)
    : [];
  const previousAutomaticSkills = useRef<string[]>([]);
  const manualSkillAdded = useRef(new Set<string>());
  const manualSkillRemoved = useRef(new Set<string>());
  const [skillBulkBusy, setSkillBulkBusy] = useState(false);
  const [skillBulkFailed, setSkillBulkFailed] = useState(false);
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  useEffect(() => {
    const defaults = automaticSkillDefaults;
    if (!creating) {
      previousAutomaticSkills.current = defaults;
      return;
    }
    setSkillSelection((current) => {
      const automatic = new Set(defaults);
      const previous = new Set(previousAutomaticSkills.current);
      const next = current.filter(
        (ref) =>
          manualSkillAdded.current.has(ref) ||
          automatic.has(ref) ||
          (!manualSkillRemoved.current.has(ref) && !previous.has(ref)),
      );
      for (const ref of defaults) {
        if (!next.includes(ref) && !manualSkillRemoved.current.has(ref))
          next.push(ref);
      }
      return sameSelection(next, current) ? current : next;
    });
    previousAutomaticSkills.current = defaults;
  }, [automaticSkillDefaults, creating]);
  // Complete the catalogues that can contribute defaults without extra clicks.
  useEffect(() => {
    if (!creating) return;
    if (
      skillsSupported &&
      legacySkillCatalogue.query.hasNextPage &&
      !legacySkillCatalogue.query.isFetchingNextPage &&
      !legacySkillCatalogue.query.isFetchNextPageError
    )
      void legacySkillCatalogue.query.fetchNextPage();
    if (
      diskSkillsSupported &&
      legacyDiskCatalogue.query.hasNextPage &&
      !legacyDiskCatalogue.query.isFetchingNextPage &&
      !legacyDiskCatalogue.query.isFetchNextPageError
    )
      void legacyDiskCatalogue.query.fetchNextPage();
    if (
      scope === "workspace" &&
      legacyProjectCatalogue.supported &&
      legacyProjectCatalogue.query.hasNextPage &&
      !legacyProjectCatalogue.query.isFetchingNextPage &&
      !legacyProjectCatalogue.query.isFetchNextPageError
    )
      void legacyProjectCatalogue.query.fetchNextPage();
  }, [
    creating,
    diskSkillsSupported,
    legacyDiskCatalogue.query,
    legacyProjectCatalogue.query,
    legacyProjectCatalogue.supported,
    scope,
    legacySkillCatalogue.query,
    skillsSupported,
  ]);
  const skillDefaultsPending =
    creating &&
    ((skillsSupported &&
      (legacySkillCatalogue.query.isPending ||
        legacySkillCatalogue.query.isFetchingNextPage ||
        (legacySkillCatalogue.query.hasNextPage &&
          !legacySkillCatalogue.query.isFetchNextPageError))) ||
      (diskSkillsSupported &&
        (legacyDiskCatalogue.query.isPending ||
          legacyDiskCatalogue.query.isFetchingNextPage ||
          (legacyDiskCatalogue.query.hasNextPage &&
            !legacyDiskCatalogue.query.isFetchNextPageError))) ||
      (scope === "workspace" &&
        legacyProjectCatalogue.supported &&
        (legacyProjectCatalogue.query.isPending ||
          legacyProjectCatalogue.query.isFetchingNextPage ||
          (legacyProjectCatalogue.query.hasNextPage &&
            !legacyProjectCatalogue.query.isFetchNextPageError))));
  const skillDefaultsIncomplete =
    creating &&
    ((skillsSupported &&
      (legacySkillCatalogue.query.isError ||
        legacySkillCatalogue.query.isFetchNextPageError)) ||
      (diskSkillsSupported &&
        (legacyDiskCatalogue.query.isError ||
          legacyDiskCatalogue.query.isFetchNextPageError)) ||
      (scope === "workspace" &&
        legacyProjectCatalogue.supported &&
        (legacyProjectCatalogue.query.isError ||
          legacyProjectCatalogue.query.isFetchNextPageError)));
  function markSkillChoice(ref: string, included: boolean) {
    if (included) {
      manualSkillAdded.current.add(ref);
      manualSkillRemoved.current.delete(ref);
    } else {
      manualSkillRemoved.current.add(ref);
      manualSkillAdded.current.delete(ref);
    }
  }
  function setSkillChecked(ref: string, included: boolean) {
    markSkillChoice(ref, included);
    setSkillSelection((current) =>
      included
        ? current.includes(ref)
          ? current
          : [...current, ref]
        : current.filter((value) => value !== ref),
    );
  }
  function applySkillBulkSelection(
    keys: readonly string[],
    removedSnapshot: Set<string>,
  ) {
    const newerExclusions = new Set(
      [...manualSkillRemoved.current].filter(
        (ref) => !removedSnapshot.has(ref),
      ),
    );
    const additions = keys.filter((ref) => !newerExclusions.has(ref));
    for (const ref of additions) {
      manualSkillRemoved.current.delete(ref);
      manualSkillAdded.current.add(ref);
    }
    setSkillSelection((current) => {
      const next = [...current];
      for (const ref of additions) if (!next.includes(ref)) next.push(ref);
      return sameSelection(next, current) ? current : next;
    });
  }
  async function selectAllSkills() {
    setSkillBulkFailed(false);
    setSkillBulkBusy(true);
    const removedSnapshot = new Set(manualSkillRemoved.current);
    let managedPage: { pages: SkillPage[] } | undefined;
    let diskPage: { pages: DiskSkillPage[] } | undefined;
    let projectPage: { pages: SkillCatalogPage[] } | undefined;
    try {
      [managedPage, diskPage, projectPage] = await Promise.all([
        skillsSupported
          ? loadEveryPage<SkillPage>(legacySkillCatalogue.query)
          : Promise.resolve(undefined),
        diskSkillsSupported
          ? loadEveryPage<DiskSkillPage>(legacyDiskCatalogue.query)
          : Promise.resolve(undefined),
        legacyProjectCatalogue.supported
          ? loadEveryPage<SkillCatalogPage>(legacyProjectCatalogue.query)
          : Promise.resolve(undefined),
      ]);
    } catch {
      setSkillBulkFailed(true);
      setSkillBulkBusy(false);
      return;
    }
    const currentOptions = buildCatalogSkillOptions({
      skillRefsSupported,
      diskSkillsSupported,
      selectedWorkspace: scopeRef.current === "workspace" ? workspaceId : null,
      managed: managedPage?.pages.flatMap((page) => page.items) ?? [],
      disk: diskPage?.pages.flatMap((page) => page.items) ?? [],
      project:
        projectPage?.pages
          .flatMap((page) => page.items)
          .filter((item) => item.origin === "project") ?? [],
    });
    applySkillBulkSelection([...currentOptions.keys()], removedSnapshot);
    setRevealLegacySkills(true);
    setSkillBulkBusy(false);
  }
  function clearSkills() {
    for (const ref of skillSelection) markSkillChoice(ref, false);
    setSkillSelection([]);
    setSkillBulkFailed(false);
  }
  const optionLabel = (option: { name: string; scope?: string }) =>
    JSON.stringify([option.name, option.scope]);
  const labelCounts = new Map<string, number>();
  for (const option of skillOptions.values()) {
    const label = optionLabel(option);
    labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1);
  }
  const visibleSkillOptions = [...skillOptions].filter(
    ([, skill]) =>
      skillSources.size === 0 ||
      skillSources.has(skill.source as Exclude<SkillSource, "unknown">),
  );
  function toggleSkillSource(source: Exclude<SkillSource, "unknown">) {
    setSkillSources((current) => {
      const next = new Set(current);
      if (next.has(source)) next.delete(source);
      else next.add(source);
      return next;
    });
  }
  function refreshSkills() {
    void skillCatalogue.query.refetch();
    if (diskSkillsSupported) void diskCatalogue.query.refetch();
    if (projectCatalogue.supported) void projectCatalogue.query.refetch();
  }
  const affectedChats = useQuery({
    queryKey: ["affected-chats", connection.baseUrl, agent?.id],
    enabled: !!agent,
    queryFn: ({ signal }) => fetchAffectedChats(api, agent?.id ?? "", signal),
  });
  const parentAgents = useRelationshipAgents(
    api,
    connection,
    "executor",
    agent?.id,
  );
  const parentRows = (parentAgents.data ?? [])
    .filter((candidate) =>
      candidate.delegation?.executors?.some(
        (executor) => executor.id === agent?.id,
      ),
    )
    .map((candidate) => ({
      id: candidate.id,
      label: candidate.name,
      status: candidate.archived ? ("archived" as const) : undefined,
    }));
  const skillsChanged =
    !layeredEdit &&
    (skillSelection.length !== originalSkills.length ||
      skillSelection.some((id, index) => id !== originalSkills[index]));
  const skillFields = skillRefsSupported
    ? { skill_refs: skillSelection }
    : { skill_ids: skillSelection };
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const selectedBackend = backends.find((item) => item.id === backend);
  const { supported: catalogSupported, catalog } = useBackendModelCatalog(
    api,
    connection,
    selectedBackend,
  );
  const llamaAgentModels = useQuery({
    queryKey: [
      "agent-model-suggestions",
      connection.baseUrl,
      workspaceId,
      selectedBackend?.id,
    ],
    enabled: selectedBackend?.kind === "llamacpp",
    queryFn: async () => {
      let cursor: string | undefined;
      const seenCursors = new Set<string>();
      const models = new Set<string>();
      do {
        const result = await api.GET("/agents", {
          params: { query: cursor ? { cursor } : {} },
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        for (const item of result.data.items) {
          if (item.backend_id === selectedBackend?.id && item.model)
            models.add(item.model);
        }
        cursor = result.data.next_cursor ?? undefined;
        if (cursor && seenCursors.has(cursor))
          throw new Error("Agent pagination did not advance");
        if (cursor) seenCursors.add(cursor);
      } while (cursor);
      return [...models].sort((a, b) => a.localeCompare(b));
    },
  });
  const llamaModelSuggestions = [
    ...new Set([
      ...(selectedBackend?.model ? [selectedBackend.model] : []),
      ...(agent?.backend_id === backend && agent.model ? [agent.model] : []),
      ...(llamaAgentModels.data ?? []),
    ]),
  ];
  const catalogModels =
    catalogSupported && !catalog.isError ? (catalog.data ?? []) : [];
  const savedBindingCanBeRetained =
    agent?.backend_id === backend && agent.model === model;
  const selectedCatalogModelUnavailable =
    catalogSupported &&
    !!model &&
    !catalogModels.includes(model) &&
    !savedBindingCanBeRetained;
  const draftChanged =
    !!agent &&
    (name.trim() !== agent.name ||
      backend !== agent.backend_id ||
      (model || null) !== agent.model ||
      prompt !== agent.system_prompt ||
      steps !== agent.max_steps ||
      (scopeSupported &&
        scope !== (agent.workspace_id ? "workspace" : "global")) ||
      (skillsSupported && skillsChanged) ||
      (integrationsSupported && integrationsChanged) ||
      delegationChanged ||
      (memoryToolsSupported && memoryToolsChanged) ||
      (!layeredEdit &&
        systemInformationSupported &&
        systemInformation !== (agent.system_information_enabled ?? false)));
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setError("");
    setProblem(undefined);
    if (!name.trim() || !Number.isInteger(steps) || steps < 1) {
      setError(ui.agentInvalidForm);
      return;
    }
    if (rolesSupported && creating && !releaseDefaults.data) {
      setError(
        releaseDefaults.isError
          ? ui.agentDefaultsLoadError
          : ui.loadingAgentDefaults,
      );
      return;
    }
    setSaving(true);
    try {
      if (!agent) {
        const parent = selectedRole?.effective ?? releaseDefaults.data?.values;
        const delegationExecutors = Object.fromEntries(
          delegation.executors.map(({ id, description }) => [id, description]),
        );
        const executorDefaults = parent?.delegation_executors ?? {};
        const executorDeltas = Object.fromEntries(
          [
            ...new Set([
              ...Object.keys(executorDefaults),
              ...Object.keys(delegationExecutors),
            ]),
          ].flatMap((id) => {
            const value =
              (delegationExecutors as Record<string, string>)[id] ?? false;
            return value ===
              (executorDefaults as Record<string, string | false>)[id]
              ? []
              : [[id, value]];
          }),
        );
        const memoryDeltas = Object.fromEntries(
          defaultMemoryTools.flatMap((tool) => {
            const value = memoryPins[tool];
            return memoryToolsSupported &&
              value !== undefined &&
              value !== inheritedMemoryTools.includes(tool)
              ? [[tool, value]]
              : [];
          }),
        );
        const inheritedSkills = parent?.skills ?? {};
        const skillDeltas = Object.fromEntries(
          [
            ...new Set([...Object.keys(inheritedSkills), ...skillSelection]),
          ].flatMap((key) => {
            const value = skillSelection.includes(key);
            return value === (inheritedSkills[key] ?? false)
              ? []
              : [[key, value]];
          }),
        );
        const inheritedIntegrations = parent?.integrations ?? {};
        const integrationDeltas = Object.fromEntries(
          [
            ...new Set([
              ...Object.keys(inheritedIntegrations),
              ...integrationSelection,
            ]),
          ].flatMap((key) => {
            const value = integrationSelection.includes(key);
            return value === (inheritedIntegrations[key] ?? false)
              ? []
              : [[key, value]];
          }),
        );
        const overrides: components["schemas"]["AgentSettingOverridesPatch"] = {
          ...(Object.keys(skillDeltas).length ? { skills: skillDeltas } : {}),
          ...(Object.keys(integrationDeltas).length
            ? { integrations: integrationDeltas }
            : {}),
          ...(Object.keys(memoryDeltas).length ? { tools: memoryDeltas } : {}),
          ...(systemInformation !== (parent?.system_information ?? false)
            ? { system_information: systemInformation }
            : {}),
          ...(proposalSettingSupported && proposalPin !== undefined
            ? { change_plans: proposalPin }
            : {}),
          ...(delegation.max_active !== (parent?.delegation_max_active ?? 3)
            ? { delegation_max_active: delegation.max_active }
            : {}),
          ...(delegation.max_depth !== (parent?.delegation_max_depth ?? 2)
            ? { delegation_max_depth: delegation.max_depth }
            : {}),
          ...(Object.keys(executorDeltas).length
            ? { delegation_executors: executorDeltas }
            : {}),
        };
        const body: components["schemas"]["AgentCreate"] = {
          name: name.trim(),
          backend_id: backend,
          model: model || null,
          system_prompt: prompt,
          max_steps: steps,
          ...(rolesSupported
            ? { settings: { role_id: roleId || null, overrides } }
            : delegationChanged
              ? { delegation }
              : {}),
          ...(scopeSupported && scope === "workspace" && workspaceId
            ? { workspace_id: workspaceId }
            : {}),
          ...(!rolesSupported && skillsSupported ? skillFields : {}),
          ...(!rolesSupported && integrationsSupported
            ? { integration_ids: integrationSelection }
            : {}),
          ...(!rolesSupported && memoryToolsSupported
            ? { memory_tools: memoryToolSelection }
            : {}),
          ...(!rolesSupported && systemInformationSupported
            ? { system_information_enabled: systemInformation }
            : {}),
        };
        const result = await api.POST("/agents", {
          ...settingsWriteOptions(connection),
          body,
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        onSaved(result.data);
      } else {
        const body: components["schemas"]["AgentPatch"] = {};
        if (name.trim() !== agent.name) body.name = name.trim();
        if (backend !== agent.backend_id) body.backend_id = backend;
        if ((model || null) !== agent.model || backend !== agent.backend_id)
          body.model = model || null;
        if (prompt !== agent.system_prompt) body.system_prompt = prompt;
        if (steps !== agent.max_steps) body.max_steps = steps;
        if (delegationChanged)
          body.delegation = {
            ...(delegation.max_active !== initialDelegation.max_active
              ? { max_active: delegation.max_active }
              : {}),
            ...(delegation.max_depth !== initialDelegation.max_depth
              ? { max_depth: delegation.max_depth }
              : {}),
            ...(JSON.stringify(delegation.executors) !==
            JSON.stringify(initialDelegation.executors)
              ? { executors: delegation.executors }
              : {}),
          };
        if (
          scopeSupported &&
          scope !== (agent.workspace_id ? "workspace" : "global")
        )
          body.workspace_id = scope === "workspace" ? workspaceId : null;
        if (!layeredEdit) {
          if (skillsSupported && skillsChanged)
            Object.assign(body, skillFields);
          if (integrationsSupported && integrationsChanged)
            body.integration_ids = integrationSelection;
          if (memoryToolsSupported && memoryToolsChanged)
            body.memory_tools = memoryToolSelection;
          if (
            systemInformationSupported &&
            systemInformation !== (agent.system_information_enabled ?? false)
          )
            body.system_information_enabled = systemInformation;
        }
        if (Object.keys(body).length) {
          const result = await api.PATCH("/agents/{agent_id}", {
            ...settingsWriteOptions(connection),
            params: { path: { agent_id: agent.id } },
            headers: { "Content-Type": "application/merge-patch+json" },
            body,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
          onSaved(result.data);
        } else {
          onSaved(agent);
        }
      }
    } catch (e) {
      e instanceof ApiError && e.problem
        ? setProblem(e.problem)
        : setError(e instanceof Error ? e.message : ui.agentSaveError);
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="agent-form">
      <h2>{agent ? ui.editAgent : ui.createAgent}</h2>
      {draftChanged && (
        <output className="config-restart">{ui.agentUnsavedChanges}</output>
      )}
      {error && <p role="alert">{error}</p>}
      {problem && (
        <ProblemNotice
          problem={problem}
          onRetry={
            problem.code === "skill_not_found" ? refreshSkills : undefined
          }
        />
      )}
      <form onSubmit={(event) => void submit(event)}>
        {rolesSupported && creating && releaseDefaults.isPending && (
          <p aria-live="polite">{ui.loadingAgentDefaults}</p>
        )}
        {rolesSupported && creating && releaseDefaults.isError && (
          <p role="alert">
            {ui.agentDefaultsLoadError}{" "}
            <Button
              type="button"
              size="sm"
              onClick={() => void releaseDefaults.refetch()}
            >
              {ui.retry}
            </Button>
          </p>
        )}
        {rolesSupported && (creating || agent) && (
          <fieldset className="role-assignment">
            <legend>{ui.agentRole}</legend>
            <label>
              {ui.agentRole}
              <select
                value={roleId}
                onChange={(event) => setRoleId(event.target.value)}
                disabled={!!agent?.archived}
              >
                <option value="">{ui.noRole}</option>
                {roleItems
                  .filter((role) => !role.archived)
                  .map((role) => (
                    <option key={role.id} value={role.id}>
                      {role.name}
                    </option>
                  ))}
              </select>
            </label>
            {roles.hasNextPage && (
              <Button type="button" onClick={() => void roles.fetchNextPage()}>
                {ui.loadMore}
              </Button>
            )}
            {agent && (
              <Button
                type="button"
                disabled={
                  savingRole ||
                  roleId === (agent.settings?.role_id ?? "") ||
                  agent.archived
                }
                onClick={() => void saveRoleAssignment()}
              >
                {ui.saveRoleAssignment}
              </Button>
            )}
          </fieldset>
        )}
        {rolesSupported && agent?.settings && (
          <AgentLayeredSettings
            agent={agent}
            api={api}
            connection={connection}
            onSaved={onSaved}
          />
        )}
        <label>
          {ui.agentName}
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
        </label>
        {scopeSupported && (
          <label>
            {ui.agentScope}
            <select
              value={scope}
              onChange={(event) =>
                setScope(event.target.value as "global" | "workspace")
              }
            >
              <option value="global">{ui.globalScope}</option>
              <option value="workspace" disabled={!workspaceId}>
                {ui.workspaceScope}
              </option>
            </select>
          </label>
        )}
        <label>
          {ui.backend}
          <select
            value={backend}
            onChange={(e) => {
              const next = e.target.value;
              if (next !== backend) setModel("");
              setBackend(next);
            }}
            required
          >
            {agent &&
              !backends.some((item) => item.id === agent.backend_id) && (
                <option value={agent.backend_id} key={agent.backend_id}>
                  {agent.backend_id}
                </option>
              )}
            {orderCatalog(backends).map((item) => (
              <option key={item.id} value={item.id}>
                {item.id}
              </option>
            ))}
          </select>
        </label>
        <label htmlFor="agent-model">{ui.agentModel}</label>
        {selectedBackend?.kind === "llamacpp" ? (
          <>
            <input
              id="agent-model"
              list="agent-model-suggestions"
              value={model}
              placeholder={ui.backendDefaultModel}
              onChange={(e) => setModel(e.target.value)}
            />
            <datalist id="agent-model-suggestions">
              {orderByName(
                llamaModelSuggestions,
                (id) => id,
                (id) => id,
              ).map((modelId) => (
                <option key={modelId} value={modelId} />
              ))}
            </datalist>
          </>
        ) : (
          <select
            id="agent-model"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          >
            <option value="">{ui.backendDefaultModel}</option>
            {!catalogSupported && selectedBackend?.model && (
              <option value={selectedBackend.model}>
                {selectedBackend.model}
              </option>
            )}
            {orderByName(
              catalogModels,
              (id) => id,
              (id) => id,
            ).map((modelId) => (
              <option key={modelId} value={modelId}>
                {modelId}
              </option>
            ))}
            {agent?.backend_id === backend &&
              agent.model &&
              !catalogModels.includes(agent.model) && (
                <option value={agent.model}>
                  {agent.model} ({ui.agentModelUnavailable})
                </option>
              )}
            {model &&
              selectedCatalogModelUnavailable &&
              model !== agent?.model && (
                <option value={model} disabled>
                  {model} ({ui.agentModelUnavailable})
                </option>
              )}
          </select>
        )}
        {selectedCatalogModelUnavailable && (
          <p role="alert">{ui.agentModelUnavailable}</p>
        )}
        {catalogSupported && model === "" && selectedBackend?.model == null && (
          <p role="note">{ui.agentModelNoDefault}</p>
        )}
        {skillsSupported && (!rolesSupported || !agent) && (
          <fieldset className="skill-selector">
            <legend>{ui.agentSkills}</legend>
            {skillRefsSupported && (
              <fieldset className="skill-source-filters">
                <legend className="sr-only">{ui.skillSourceFilters}</legend>
                <Button
                  type="button"
                  size="sm"
                  aria-pressed={skillSources.size === 0}
                  onClick={() => setSkillSources(new Set())}
                >
                  {ui.skillSourceAll}
                </Button>
                {(["built-in", "system", "workspace", "project"] as const).map(
                  (source) => (
                    <Button
                      key={source}
                      type="button"
                      size="sm"
                      aria-pressed={skillSources.has(source)}
                      onClick={() => toggleSkillSource(source)}
                    >
                      {ui.skillSourceLabels[source]}
                    </Button>
                  ),
                )}
              </fieldset>
            )}
            <fieldset className="skill-bulk-actions">
              <legend className="sr-only">{ui.skillBulkActions}</legend>
              <Button
                type="button"
                size="sm"
                onClick={() => void selectAllSkills()}
                disabled={skillBulkBusy}
              >
                {ui.selectAllSkills}
              </Button>{" "}
              <Button
                type="button"
                size="sm"
                onClick={clearSkills}
                disabled={skillBulkBusy}
              >
                {ui.clearSkills}
              </Button>
            </fieldset>
            {skillBulkFailed && (
              <p role="alert">
                {ui.skillBulkError}{" "}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void selectAllSkills()}
                >
                  {ui.retry}
                </Button>
              </p>
            )}
            {creating && skillDefaultsPending && (
              <p aria-live="polite">{ui.loadingSkillDefaults}</p>
            )}
            {creating && skillDefaultsIncomplete && (
              <p role="alert">
                {ui.skillDefaultsIncomplete}{" "}
                <Button type="button" size="sm" onClick={refreshSkills}>
                  {ui.retry}
                </Button>
              </p>
            )}
            {skillCatalogue.query.isPending && <p>{ui.loadingSkills}</p>}
            {skillCatalogue.query.isError && (
              <p role="alert">
                {ui.skillsLoadError}{" "}
                <Button
                  size="sm"
                  onClick={() => void skillCatalogue.query.refetch()}
                >
                  {ui.refresh}
                </Button>
              </p>
            )}
            {diskSkillsSupported && diskCatalogue.query.isPending && (
              <p>{ui.loadingDiskSkills}</p>
            )}
            {diskSkillsSupported && diskCatalogue.query.isError && (
              <p role="alert">
                {ui.diskSkillsLoadError}{" "}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void diskCatalogue.query.refetch()}
                >
                  {ui.refresh}
                </Button>
              </p>
            )}
            {orderByName(
              visibleSkillOptions,
              ([key]) => key,
              ([, skill]) => skill.name,
            ).map(([key, skill]) => (
              <label key={key} className="skill-option">
                <input
                  type="checkbox"
                  checked={skillSelection.includes(key)}
                  onChange={(event) =>
                    setSkillChecked(key, event.target.checked)
                  }
                />
                <span>
                  <strong>{skill.name}</strong>
                  {skill.scope && (
                    <span className="session-meta">{skill.scope}</span>
                  )}
                  {skillRefsSupported &&
                    (labelCounts.get(optionLabel(skill)) ?? 0) > 1 && (
                      <code className="session-meta">{key}</code>
                    )}
                  {skill.description && (
                    <span className="session-meta">{skill.description}</span>
                  )}
                </span>
              </label>
            ))}
            {!skillRefsSupported &&
              skillSelection
                .filter((id) => skillCatalogue.selectedErrors.has(id))
                .map((id) => (
                  <p key={id} role="alert">
                    {ui.selectedSkillUnavailable(id)}{" "}
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => void skillCatalogue.refreshSelected(id)}
                    >
                      {ui.refresh}
                    </Button>{" "}
                    <Button
                      type="button"
                      size="sm"
                      onClick={() =>
                        setSkillSelection((current) =>
                          current.filter((value) => value !== id),
                        )
                      }
                    >
                      {ui.removeSkill}
                    </Button>
                  </p>
                ))}
            {skillCatalogue.query.hasNextPage && (
              <Button
                type="button"
                size="sm"
                onClick={() => void skillCatalogue.query.fetchNextPage()}
                disabled={skillCatalogue.query.isFetchingNextPage}
              >
                {diskSkillsSupported ? ui.loadMoreManagedSkills : ui.loadMore}
              </Button>
            )}
            {diskSkillsSupported && diskCatalogue.query.hasNextPage && (
              <Button
                type="button"
                size="sm"
                onClick={() => void diskCatalogue.query.fetchNextPage()}
                disabled={diskCatalogue.query.isFetchingNextPage}
              >
                {ui.loadMoreDiskSkills}
              </Button>
            )}
            {projectCatalogue.supported &&
              projectCatalogue.query.hasNextPage && (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void projectCatalogue.query.fetchNextPage()}
                  disabled={projectCatalogue.query.isFetchingNextPage}
                >
                  {ui.loadMoreProjectSkills}
                </Button>
              )}
          </fieldset>
        )}
        {integrationsSupported && (!rolesSupported || !agent) && (
          <fieldset className="skill-selector">
            <legend>{ui.agentIntegrations}</legend>
            <fieldset className="skill-bulk-actions">
              <legend className="sr-only">{ui.integrationBulkActions}</legend>
              <Button
                type="button"
                size="sm"
                onClick={() => void selectAllIntegrations()}
                disabled={integrationBulkBusy}
              >
                {ui.selectAllIntegrations}
              </Button>{" "}
              <Button
                type="button"
                size="sm"
                onClick={clearIntegrations}
                disabled={integrationBulkBusy}
              >
                {ui.clearIntegrations}
              </Button>
            </fieldset>
            {integrationBulkFailed && (
              <p role="alert">
                {ui.integrationBulkError}{" "}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void selectAllIntegrations()}
                >
                  {ui.retry}
                </Button>
              </p>
            )}
            {creating && integrationDefaultsPending && (
              <p aria-live="polite">{ui.loadingIntegrationDefaults}</p>
            )}
            {creating && integrationDefaultsIncomplete && (
              <p role="alert">
                {ui.integrationDefaultsIncomplete}{" "}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    if (integrationCatalogue.isError)
                      void integrationCatalogue.refetch();
                    if (
                      mcpIntegrationsSupported &&
                      mcpIntegrationCatalogue.isError
                    )
                      void mcpIntegrationCatalogue.refetch();
                  }}
                >
                  {ui.retry}
                </Button>
              </p>
            )}
            {integrationCatalogue.isPending && <p>{ui.loadingIntegrations}</p>}
            {mcpIntegrationsSupported && mcpIntegrationCatalogue.isPending && (
              <p>{ui.loadingMcpIntegrations}</p>
            )}
            {integrationCatalogue.isError && (
              <p role="alert">
                {ui.integrationsLoadError}{" "}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void integrationCatalogue.refetch()}
                >
                  {ui.refresh}
                </Button>
              </p>
            )}
            {mcpIntegrationsSupported && mcpIntegrationCatalogue.isError && (
              <p role="alert">
                {ui.mcpIntegrationsLoadError}{" "}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void mcpIntegrationCatalogue.refetch()}
                >
                  {ui.refresh}
                </Button>
              </p>
            )}
            {orderCatalog(integrationOptions).map((integration) => (
              <label key={integration.id} className="skill-option">
                <input
                  type="checkbox"
                  checked={integrationSelection.includes(integration.id)}
                  onChange={(event) =>
                    setIntegrationChecked(integration.id, event.target.checked)
                  }
                />
                <span>
                  <strong>{integration.name}</strong>
                  <span className="session-meta">
                    {integration.source === "mcp"
                      ? `${ui.mcpIntegrations} · ${integration.status}`
                      : integration.status}
                  </span>
                </span>
              </label>
            ))}
            {integrationSelection
              .filter((id) => !allIntegrationCatalogIds.includes(id))
              .map((id) => (
                <label key={id} className="skill-option">
                  <input type="checkbox" checked disabled />
                  <span>
                    <strong>{id}</strong>
                    <span className="session-meta">
                      {ui.integrationUnavailable}
                    </span>
                  </span>
                </label>
              ))}
          </fieldset>
        )}
        {memoryToolsSupported && (!rolesSupported || !agent) && (
          <fieldset className="skill-selector">
            <legend>{ui.agentMemoryTools}</legend>
            {memoryToolOptions.map(([tool, label]) => (
              <label key={tool} className="skill-option">
                <input
                  type="checkbox"
                  checked={memoryToolSelection.includes(tool)}
                  onChange={(event) => {
                    const checked = event.target.checked;
                    setMemoryPins((current) => ({
                      ...current,
                      [tool]: checked,
                    }));
                  }}
                />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>
        )}
        {systemInformationSupported && (!rolesSupported || !agent) && (
          <fieldset className="skill-selector">
            <legend>{ui.agentSystemInformation}</legend>
            <Switch
              label={ui.agentSystemInformationReadOnly}
              checked={systemInformation}
              onChange={setSystemInformation}
              className="skill-option"
            />
          </fieldset>
        )}
        {creating && proposalSettingSupported && (
          <div className="layered-setting layered-scalar">
            <span>{ui.roleSettingScalar("change_plans")}</span>
            <SettingSwitch
              label={ui.roleSettingScalar("change_plans")}
              value={proposalPin ?? inheritedProposal}
              overridden={proposalPin !== undefined}
              onChange={setProposalPin}
              onReset={() => setProposalPin(undefined)}
            />
          </div>
        )}
        {catalogSupported && (
          <div className="agent-model-catalog" aria-live="polite">
            {catalog.isPending && <p>{ui.loadingMessages}</p>}
            {catalog.isError && (
              <p role="alert">
                {ui.backendModelsLoadError}{" "}
                <Button
                  size="sm"
                  onClick={() => void catalog.refetch()}
                  disabled={catalog.isFetching}
                >
                  {catalog.isFetching ? ui.refreshing : ui.refresh}
                </Button>
              </p>
            )}
            {!catalog.isPending &&
              !catalog.isError &&
              catalogModels.length === 0 && (
                <p>
                  {ui.backendModelsEmpty}{" "}
                  <Button
                    size="sm"
                    onClick={() => void catalog.refetch()}
                    disabled={catalog.isFetching}
                  >
                    {catalog.isFetching ? ui.refreshing : ui.refresh}
                  </Button>
                </p>
              )}
            {catalogModels.length > 0 && (
              <Button
                size="sm"
                onClick={() => void catalog.refetch()}
                disabled={catalog.isFetching}
              >
                {catalog.isFetching ? ui.refreshing : ui.refresh}
              </Button>
            )}
          </div>
        )}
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
            step="1"
            value={steps}
            onChange={(e) => setSteps(Number(e.target.value))}
          />
        </label>
        {delegationSupported && (
          <fieldset>
            <legend>{ui.agentDelegation}</legend>
            <label>
              {ui.delegationMaxActive}
              <input
                type="number"
                min="0"
                step="1"
                required
                value={delegation.max_active}
                onChange={(event) =>
                  setDelegation({
                    ...delegation,
                    max_active: event.target.valueAsNumber,
                  })
                }
              />
            </label>
            <label>
              {ui.delegationMaxDepth}
              <input
                type="number"
                min="0"
                step="1"
                required
                value={delegation.max_depth}
                onChange={(event) =>
                  setDelegation({
                    ...delegation,
                    max_depth: event.target.valueAsNumber,
                  })
                }
              />
            </label>
            {delegation.executors.map((executor) => (
              <div key={executor.id}>
                <label>
                  {ui.delegationGuidance(
                    eligibleExecutors.find(({ id }) => id === executor.id)
                      ?.name ?? executor.id,
                  )}
                  <input
                    required
                    maxLength={256}
                    pattern={".*\\S.*"}
                    value={executor.description}
                    onChange={(event) =>
                      setDelegation({
                        ...delegation,
                        executors: delegation.executors.map((entry) =>
                          entry.id === executor.id
                            ? { ...entry, description: event.target.value }
                            : entry,
                        ),
                      })
                    }
                  />
                </label>
                <Button
                  type="button"
                  onClick={() =>
                    setDelegation({
                      ...delegation,
                      executors: delegation.executors.filter(
                        ({ id }) => id !== executor.id,
                      ),
                    })
                  }
                >
                  {ui.delegationRemoveExecutor}
                </Button>
              </div>
            ))}
            <label>
              {ui.delegationAddExecutor}
              <select
                value=""
                onChange={(event) => {
                  if (event.target.value)
                    setDelegation({
                      ...delegation,
                      executors: [
                        ...delegation.executors,
                        { id: event.target.value, description: "" },
                      ],
                    });
                }}
              >
                <option value="">{ui.delegationChooseExecutor}</option>
                {orderCatalog(availableExecutors).map((executor) => (
                  <option key={executor.id} value={executor.id}>
                    {executor.name}
                  </option>
                ))}
              </select>
            </label>
            {loadMoreExecutors && (
              <Button type="button" onClick={loadMoreExecutors}>
                {ui.loadMore}
              </Button>
            )}
          </fieldset>
        )}
        {agent && (
          <>
            {parentAgents.isError ? (
              <p role="alert">{ui.relationshipLoadError(ui.executorParents)}</p>
            ) : (
              <RelationshipList
                heading={ui.executorParents}
                rows={parentRows}
              />
            )}
            <section className="affected-chats" aria-live="polite">
              <h3>{ui.affectedChats}</h3>
              <p>{ui.affectedChatsNextTurn}</p>
              {affectedChats.isPending && <p>{ui.loadingAffectedChats}</p>}
              {affectedChats.isError && (
                <p role="alert">
                  {ui.affectedChatsUnavailable}{" "}
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => void affectedChats.refetch()}
                    disabled={affectedChats.isFetching}
                  >
                    {affectedChats.isFetching ? ui.refreshing : ui.retry}
                  </Button>
                </p>
              )}
              {affectedChats.isSuccess && (
                <>
                  {affectedChats.data.recentTitles.length > 0 && (
                    <ul>
                      {affectedChats.data.recentTitles.map(({ id, title }) => (
                        <li key={id}>{title || ui.untitled}</li>
                      ))}
                    </ul>
                  )}
                  {affectedChats.data.recentCount > 5 && (
                    <p>
                      {ui.affectedChatsMore(affectedChats.data.recentCount - 5)}
                    </p>
                  )}
                  <p>
                    {ui.affectedChatsEarlier(affectedChats.data.earlierCount)}
                  </p>
                </>
              )}
            </section>
          </>
        )}
        <FormActions
          optOut={
            <ActionButton icon={<X size={16} />} onClick={onClose}>
              {ui.cancel}
            </ActionButton>
          }
        >
          <ActionButton
            type="submit"
            icon={<Save size={16} />}
            variant="primary"
            disabled={
              saving ||
              (rolesSupported && creating && !releaseDefaults.data) ||
              selectedCatalogModelUnavailable ||
              (creating && skillDefaultsPending) ||
              (creating && integrationDefaultsPending)
            }
          >
            {ui.save}
          </ActionButton>
          {agent && onArchive && (
            <ActionButton
              icon={<Archive size={16} />}
              variant="danger"
              onClick={onArchive}
              disabled={saving}
            >
              {ui.archive}
            </ActionButton>
          )}
        </FormActions>
      </form>
    </section>
  );
}
