import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { ConfirmDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { text as ui } from "../../strings";
import { useBackendModelCatalog } from "../backends/useBackendModelCatalog";
import type { ConnectionInfo } from "../connection/Connection";
import {
  useDiskSkills,
  useProjectSkillCatalog,
  useSkills,
} from "../skills/useSkills";
import { fetchAffectedChats } from "./affectedChats";

type Agent = components["schemas"]["Agent"];

const memoryToolOptions = [
  ["memory_search", ui.memorySearchTool],
  ["memory_read", ui.memoryReadTool],
  ["memory_add", ui.memoryAddTool],
  ["memory_update", ui.memoryUpdateTool],
  ["memory_delete", ui.memoryDeleteTool],
] as const;

function legacyManagedId(ref: string): string | undefined {
  const separator = ref.lastIndexOf("~");
  if (!ref.startsWith("/*/") || separator < 0) return;
  try {
    return decodeURIComponent(ref.slice(separator + 1));
  } catch {
    return;
  }
}

export function Agents({
  connection,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const [editing, setEditing] = useState<Agent | null>(null);
  const [creating, setCreating] = useState(false);
  const [archiving, setArchiving] = useState<Agent | null>(null);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const workspaceId = connection.active_workspace_id ?? null;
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
  async function archive(agent: Agent) {
    setError("");
    setProblem(undefined);
    try {
      const result = await api.POST("/agents/{agent_id}/archive", {
        params: { path: { agent_id: agent.id } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      cache.invalidateQueries({ queryKey: ["agents", connection.baseUrl] });
      setArchiving(null);
    } catch (e) {
      e instanceof ApiError && e.problem
        ? setProblem(e.problem)
        : setError(e instanceof Error ? e.message : ui.agentSaveError);
    }
  }
  return (
    <Page
      title={ui.agents}
      actions={
        <Button
          onClick={() => {
            setEditing(null);
            setCreating(true);
          }}
        >
          {ui.createAgent}
        </Button>
      }
    >
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {agents.isPending && <p>{ui.loadingAgents}</p>}
      {agents.isError && (
        <p role="alert">
          {ui.agentsLoadError}{" "}
          <Button size="sm" onClick={() => agents.refetch()}>
            {ui.retry}
          </Button>
        </p>
      )}
      {!agents.isPending && !agents.isError && items.length === 0 && (
        <EmptyState title={ui.noAgents} headingLevel={2} />
      )}
      <ul className="agent-list">
        {items.map((agent) => (
          <li className="agent-row" key={agent.id}>
            <div>
              <strong>{agent.name}</strong>
              <div className="session-meta">
                {agent.backend_id} · {agent.model ?? ui.backendDefaultModel} ·{" "}
                {agent.archived ? ui.archived : ui.active}
              </div>
            </div>
            {!agent.archived && (
              <div className="agent-actions">
                <Button
                  size="sm"
                  onClick={() => {
                    setEditing(agent);
                    setCreating(false);
                  }}
                >
                  {ui.edit}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  onClick={() => setArchiving(agent)}
                >
                  {ui.archive}
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {agents.hasNextPage && (
        <Button
          onClick={() => void agents.fetchNextPage()}
          disabled={agents.isFetchingNextPage}
        >
          {agents.isFetchingNextPage ? ui.loadingAgents : ui.loadMore}
        </Button>
      )}
      {(creating || editing) && (
        <AgentForm
          key={editing?.id ?? "new"}
          agent={editing}
          backends={backends.data ?? []}
          api={api}
          connection={connection}
          onClose={() => {
            setCreating(false);
            setEditing(null);
          }}
          onSaved={() => {
            setCreating(false);
            setEditing(null);
            cache.invalidateQueries({
              queryKey: ["agents", connection.baseUrl],
            });
          }}
        />
      )}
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

function AgentForm({
  agent,
  backends,
  api,
  connection,
  onClose,
  onSaved,
}: {
  agent: Agent | null;
  backends: components["schemas"]["Backend"][];
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  onClose: () => void;
  onSaved: () => void;
}) {
  const cache = useQueryClient();
  const [name, setName] = useState(agent?.name ?? "");
  const [backend, setBackend] = useState(
    agent?.backend_id ?? backends[0]?.id ?? "",
  );
  const [model, setModel] = useState(agent?.model ?? "");
  const [prompt, setPrompt] = useState(agent?.system_prompt ?? "");
  const [steps, setSteps] = useState(agent?.max_steps ?? 100);
  const scopeSupported = connection.capabilities.includes("agent-scope");
  const workspaceId = connection.active_workspace_id ?? null;
  const [scope, setScope] = useState<"global" | "workspace">(
    agent?.workspace_id ? "workspace" : "global",
  );
  const skillsSupported = connection.capabilities.includes("skills");
  const integrationsSupported =
    connection.capabilities.includes("integrations");
  const memoryToolsSupported =
    connection.capabilities.includes("agent-memory-tools");
  const systemInformationSupported = connection.capabilities.includes(
    "agent-system-information",
  );
  const [systemInformation, setSystemInformation] = useState(
    agent?.system_information_enabled ?? false,
  );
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
  const originalIntegrations = agent?.integration_ids ?? [];
  const [integrationSelection, setIntegrationSelection] =
    useState<string[]>(originalIntegrations);
  const integrationsChanged =
    integrationSelection.length !== originalIntegrations.length ||
    integrationSelection.some(
      (id, index) => id !== originalIntegrations[index],
    );
  const originalMemoryTools = agent?.memory_tools ?? [];
  const [memoryToolSelection, setMemoryToolSelection] =
    useState(originalMemoryTools);
  const memoryToolsChanged =
    memoryToolSelection.length !== originalMemoryTools.length ||
    memoryToolSelection.some(
      (tool, index) => tool !== originalMemoryTools[index],
    );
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
    Set<"built-in" | "system" | "workspace" | "project">
  >(new Set());
  const selectedManagedIds = skillRefsSupported
    ? [
        ...new Set(
          skillSelection.map(legacyManagedId).filter((id) => id !== undefined),
        ),
      ]
    : skillSelection;
  const skillCatalogue = useSkills(
    api,
    connection.baseUrl,
    selectedManagedIds,
    skillsSupported,
  );
  const diskCatalogue = useDiskSkills(
    api,
    connection.baseUrl,
    diskSkillsSupported,
    builtInSkillsSupported,
  );
  const projectCatalogue = useProjectSkillCatalog(
    api,
    connection,
    skillRefsSupported,
  );
  const selectedWorkspace = scope === "workspace" ? workspaceId : null;
  type SkillSource =
    | "built-in"
    | "system"
    | "workspace"
    | "project"
    | "unknown";
  const skillOptions = new Map<
    string,
    { name: string; description: string; scope?: string; source: SkillSource }
  >();
  for (const skill of skillCatalogue.skills) {
    const key = skillRefsSupported ? skill.skill_ref : skill.id;
    if (key)
      skillOptions.set(key, {
        name: skill.name,
        description: skill.description,
        scope: skillRefsSupported ? ui.globalScope : undefined,
        source: "system",
      });
  }
  for (const skill of diskCatalogue.skills) {
    const ref = skill.skill_ref;
    if (
      diskSkillsSupported &&
      ref &&
      (skill.origin === "built-in" ||
        !selectedWorkspace ||
        ref.split("/")[1] === selectedWorkspace)
    ) {
      skillOptions.set(ref, {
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
  for (const skill of projectCatalogue.entries) {
    skillOptions.set(skill.skill_ref, {
      name: skill.name,
      description: skill.description,
      scope: ui.diskSkillScope(ui.projectScope, skill.scope_label),
      source: "project",
    });
  }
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
  const skillsChanged =
    skillSelection.length !== originalSkills.length ||
    skillSelection.some((id, index) => id !== originalSkills[index]);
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
  const catalogModels =
    catalogSupported && !catalog.isError ? (catalog.data ?? []) : [];
  const savedBindingCanBeRetained =
    agent?.backend_id === backend && agent.model === model;
  const selectedCatalogModelUnavailable =
    catalogSupported &&
    !!model &&
    !catalogModels.includes(model) &&
    !savedBindingCanBeRetained;
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setError("");
    setProblem(undefined);
    if (!name.trim() || !Number.isInteger(steps) || steps < 1) {
      setError(ui.agentInvalidForm);
      return;
    }
    setSaving(true);
    try {
      if (!agent) {
        const body: components["schemas"]["AgentCreate"] = {
          name: name.trim(),
          backend_id: backend,
          model: model || null,
          system_prompt: prompt,
          max_steps: steps,
          ...(scopeSupported && scope === "workspace" && workspaceId
            ? { workspace_id: workspaceId }
            : {}),
          ...(skillsSupported ? skillFields : {}),
          ...(integrationsSupported
            ? { integration_ids: integrationSelection }
            : {}),
          ...(memoryToolsSupported
            ? { memory_tools: memoryToolSelection }
            : {}),
          ...(systemInformationSupported
            ? { system_information_enabled: systemInformation }
            : {}),
        };
        const result = await api.POST("/agents", {
          body,
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
      } else {
        const body: components["schemas"]["AgentPatch"] = {};
        if (name.trim() !== agent.name) body.name = name.trim();
        if (backend !== agent.backend_id) body.backend_id = backend;
        if ((model || null) !== agent.model || backend !== agent.backend_id)
          body.model = model || null;
        if (prompt !== agent.system_prompt) body.system_prompt = prompt;
        if (steps !== agent.max_steps) body.max_steps = steps;
        if (
          scopeSupported &&
          scope !== (agent.workspace_id ? "workspace" : "global")
        )
          body.workspace_id = scope === "workspace" ? workspaceId : null;
        if (skillsSupported && skillsChanged) Object.assign(body, skillFields);
        if (integrationsSupported && integrationsChanged)
          body.integration_ids = integrationSelection;
        if (memoryToolsSupported && memoryToolsChanged)
          body.memory_tools = memoryToolSelection;
        if (
          systemInformationSupported &&
          systemInformation !== (agent.system_information_enabled ?? false)
        )
          body.system_information_enabled = systemInformation;
        if (Object.keys(body).length) {
          const result = await api.PATCH("/agents/{agent_id}", {
            params: { path: { agent_id: agent.id } },
            headers: { "Content-Type": "application/merge-patch+json" },
            body,
          });
          if (!result.data)
            throw new ApiError(result.response.status, result.error);
        }
      }
      await cache.invalidateQueries({ queryKey: ["agents"] });
      onSaved();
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
            {backends.map((item) => (
              <option key={item.id} value={item.id}>
                {item.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          {ui.agentModel}
          <select value={model} onChange={(e) => setModel(e.target.value)}>
            <option value="">{ui.backendDefaultModel}</option>
            {!catalogSupported && selectedBackend?.model && (
              <option value={selectedBackend.model}>
                {selectedBackend.model}
              </option>
            )}
            {catalogModels.map((modelId) => (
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
        </label>
        {selectedCatalogModelUnavailable && (
          <p role="alert">{ui.agentModelUnavailable}</p>
        )}
        {catalogSupported &&
          model === "" &&
          selectedBackend?.model == null && (
          <p role="note">{ui.agentModelNoDefault}</p>
        )}
        {skillsSupported && (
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
            {visibleSkillOptions.map(([key, skill]) => (
              <label key={key} className="skill-option">
                <input
                  type="checkbox"
                  checked={skillSelection.includes(key)}
                  onChange={(event) =>
                    setSkillSelection((current) =>
                      event.target.checked
                        ? [...current, key]
                        : current.filter((ref) => ref !== key),
                    )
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
        {integrationsSupported && (
          <fieldset className="skill-selector">
            <legend>{ui.agentIntegrations}</legend>
            {integrationCatalogue.isPending && <p>{ui.loadingIntegrations}</p>}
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
            {integrationCatalogue.data?.map((integration) => (
              <label key={integration.id} className="skill-option">
                <input
                  type="checkbox"
                  checked={integrationSelection.includes(integration.id)}
                  onChange={(event) =>
                    setIntegrationSelection((current) =>
                      event.target.checked
                        ? [...current, integration.id]
                        : current.filter((id) => id !== integration.id),
                    )
                  }
                />
                <span>
                  <strong>{integration.name}</strong>
                  <span className="session-meta">{integration.status}</span>
                </span>
              </label>
            ))}
            {integrationSelection
              .filter(
                (id) =>
                  !integrationCatalogue.data?.some((item) => item.id === id),
              )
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
        {memoryToolsSupported && (
          <fieldset className="skill-selector">
            <legend>{ui.agentMemoryTools}</legend>
            {memoryToolOptions.map(([tool, label]) => (
              <label key={tool} className="skill-option">
                <input
                  type="checkbox"
                  checked={memoryToolSelection.includes(tool)}
                  onChange={(event) =>
                    setMemoryToolSelection((current) =>
                      event.target.checked
                        ? [...current, tool]
                        : current.filter((item) => item !== tool),
                    )
                  }
                />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>
        )}
        {systemInformationSupported && (
          <fieldset className="skill-selector">
            <legend>{ui.agentSystemInformation}</legend>
            <label className="skill-option">
              <input
                type="checkbox"
                checked={systemInformation}
                onChange={(event) => setSystemInformation(event.target.checked)}
              />
              <span>{ui.agentSystemInformationReadOnly}</span>
            </label>
          </fieldset>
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
        {agent && (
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
        )}
        <Button
          type="submit"
          disabled={saving || selectedCatalogModelUnavailable}
        >
          {ui.save}
        </Button>{" "}
        <Button type="button" onClick={onClose}>
          {ui.cancel}
        </Button>
      </form>
    </section>
  );
}
