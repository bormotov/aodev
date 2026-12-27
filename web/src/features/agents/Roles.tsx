import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  ArchiveRestore,
  Copy,
  Ellipsis,
  Plus,
  RotateCcw,
  Save,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { pushRoute, replaceRoute, routeHref } from "../../app/routes";
import { ActionButton, FormActions } from "../../components/actions";
import { Menu } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState, IconButton, Switch } from "../../components/ui";
import {
  catalogSort,
  orderByName,
  orderCatalog,
} from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BackendsLayout, CatalogListItem } from "../system/BackendsLayout";
import { settingsWriteOptions, visibleSettingKey } from "./settingsWrites";

type Role = components["schemas"]["Role"];
type RoleReference = components["schemas"]["RoleAgentReference"];

function availableBooleanSettings(
  defaults: components["schemas"]["AgentSettingValues"] | undefined,
) {
  return (
    ["system_information", "change_plans", "memory_save_on_events"] as const
  ).filter(
    (key) =>
      key !== "change_plans" || typeof defaults?.change_plans === "boolean",
  );
}

const EMPTY_INTEGRATION_NAMES = new Map<string, string>();

function useIntegrationNames(
  api: ReturnType<typeof createApi>,
  connection: ConnectionInfo,
) {
  const supported = connection.capabilities.includes("integrations");
  const mcpSupported = connection.capabilities.includes("mcp-integrations");
  const [names, setNames] = useState<ReadonlyMap<string, string> | null>(null);
  useEffect(() => {
    if (!supported) {
      setNames(EMPTY_INTEGRATION_NAMES);
      return;
    }
    let cancelled = false;
    async function load() {
      const next = new Map<string, string>();
      try {
        const native = await api.GET("/integrations");
        if (Array.isArray(native.data)) {
          for (const item of native.data) next.set(item.id, item.name);
        }
      } catch {
        // Names are an enhancement; keep the IDs usable when the catalog fails.
      }
      if (mcpSupported) {
        try {
          const mcp = await api.GET("/mcp-integrations");
          if (Array.isArray(mcp.data)) {
            for (const item of mcp.data) next.set(item.id, item.name);
          }
        } catch {
          // Keep the raw integration ID visible when the MCP catalog fails.
        }
      }
      if (!cancelled) setNames(next);
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [api, mcpSupported, supported]);
  return names ?? EMPTY_INTEGRATION_NAMES;
}

function settingLabel(
  group: "skills" | "integrations" | "tools",
  key: string,
  integrationNames?: ReadonlyMap<string, string>,
) {
  if (group === "integrations") return integrationNames?.get(key) ?? key;
  if (group !== "skills") return key;
  const encodedName = key.split("/").filter(Boolean).at(-1) ?? key;
  let name = encodedName;
  try {
    name = decodeURIComponent(encodedName);
  } catch {
    // Keep the canonical key readable even if a retained legacy value is malformed.
  }
  return name
    .replace(/[-_]+/g, " ")
    .replace(/^\p{L}/u, (letter) => letter.toLocaleUpperCase());
}

export function SettingSwitch({
  label,
  value,
  overridden,
  disabled,
  onChange,
  onReset,
}: {
  label: string;
  value: boolean;
  overridden: boolean;
  disabled?: boolean;
  onChange: (value: boolean) => void;
  onReset: () => void;
}) {
  return (
    <div
      className={`layered-setting setting-cell${overridden ? " is-overridden" : ""}`}
    >
      <Switch
        label={label}
        checked={value}
        disabled={disabled}
        hideLabel
        className="setting-switch"
        onChange={onChange}
      />
      <button
        title={`${ui.reset} ${label}`}
        type="button"
        className="setting-reset"
        aria-label={`${ui.reset} ${label}`}
        data-inherited={!overridden}
        disabled={disabled || !overridden}
        onClick={onReset}
      >
        {ui.reset}
      </button>
    </div>
  );
}

export function AgentLayeredSettings({
  agent,
  api,
  connection,
  onSaved,
}: {
  agent: components["schemas"]["Agent"];
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  onSaved: (agent: components["schemas"]["Agent"]) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const integrationNames = useIntegrationNames(api, connection);
  const settings = agent.settings;
  async function write(
    overrides: components["schemas"]["AgentSettingOverridesPatch"],
  ) {
    setBusy(true);
    setError("");
    try {
      const result = await api.PATCH("/agents/{agent_id}", {
        ...settingsWriteOptions(connection),
        params: { path: { agent_id: agent.id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { settings: { overrides } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      onSaved(result.data);
    } catch (e) {
      setError(e instanceof Error ? e.message : ui.agentSaveError);
    } finally {
      setBusy(false);
    }
  }
  if (!settings) return null;
  return (
    <section className="agent-layered-settings">
      <h3>{ui.layeredSettings}</h3>
      <p className="muted">{ui.layeredSettingsHelp}</p>
      {error && <p role="alert">{error}</p>}
      {(["skills", "integrations", "tools"] as const).map((group) => {
        const defaults = settings.defaults.values[group] ?? {};
        const role = settings.role_values?.[group] ?? defaults;
        const current = settings.effective[group] ?? role;
        const overrides = settings.overrides[group] ?? {};
        const keys = [
          ...new Set([
            ...Object.keys(defaults),
            ...Object.keys(role),
            ...Object.keys(current),
            ...Object.keys(overrides),
          ]),
        ]
          .filter((key) => visibleSettingKey(group, key, connection))
          .sort();
        return keys.length ? (
          <fieldset className="layered-group" key={group}>
            <legend>{ui.roleSettingGroup(group)}</legend>
            <div className="layered-bulk-actions">
              <Button
                type="button"
                disabled={busy || agent.archived}
                onClick={() =>
                  void write({
                    [group]: Object.fromEntries(keys.map((key) => [key, true])),
                  } as components["schemas"]["AgentSettingOverridesPatch"])
                }
              >
                {ui.enableAll}
              </Button>
              <Button
                type="button"
                disabled={busy || agent.archived}
                onClick={() =>
                  void write({
                    [group]: Object.fromEntries(
                      keys.map((key) => [key, false]),
                    ),
                  } as components["schemas"]["AgentSettingOverridesPatch"])
                }
              >
                {ui.disableAll}
              </Button>
              <Button
                type="button"
                disabled={busy || agent.archived}
                onClick={() =>
                  void write({
                    [group]: Object.fromEntries(keys.map((key) => [key, null])),
                  } as components["schemas"]["AgentSettingOverridesPatch"])
                }
              >
                {ui.resetGroup}
              </Button>
            </div>
            <div className="layered-columns">
              <span aria-hidden="true" />
              <span>{ui.systemDefaults}</span>
              <span>{settings.role_name ?? ui.noRole}</span>
              <span>{ui.agentValue}</span>
            </div>
            {(group === "tools"
              ? keys
              : orderByName(
                  keys,
                  (key) => key,
                  (key) => settingLabel(group, key, integrationNames),
                )
            ).map((key) => (
              <div className="layered-setting" key={key}>
                <span>
                  {settingLabel(group, key, integrationNames)}
                  {group === "skills" && (
                    <small className="session-meta">{key}</small>
                  )}
                </span>
                <Switch
                  label={`${settingLabel(group, key, integrationNames)} ${ui.systemDefaults}`}
                  checked={Boolean(defaults[key])}
                  disabled
                  hideLabel
                  className="layer-parent-switch"
                  onChange={() => {}}
                />
                {settings.role_name ? (
                  <Switch
                    label={`${settingLabel(group, key, integrationNames)} ${settings.role_name}`}
                    checked={Boolean(role[key])}
                    disabled
                    hideLabel
                    className="layer-parent-switch"
                    onChange={() => {}}
                  />
                ) : (
                  <span className="layer-empty">{ui.noRole}</span>
                )}
                <SettingSwitch
                  label={`${settingLabel(group, key, integrationNames)} ${ui.agentValue}`}
                  value={Boolean(current[key])}
                  overridden={Object.hasOwn(overrides, key)}
                  disabled={busy || agent.archived}
                  onChange={(value) =>
                    void write({ [group]: { [key]: value } })
                  }
                  onReset={() => void write({ [group]: { [key]: null } })}
                />
              </div>
            ))}
          </fieldset>
        ) : null;
      })}
      <div className="layered-columns">
        <span aria-hidden="true" />
        <span>{ui.systemDefaults}</span>
        <span>{settings.role_name ?? ui.noRole}</span>
        <span>{ui.agentValue}</span>
      </div>
      {availableBooleanSettings(settings.defaults.values).map((key) => {
        const defaults = settings.defaults.values[key] ?? false;
        const roleValue = settings.role_values?.[key] ?? defaults;
        const current = settings.effective[key] ?? roleValue;
        return (
          <div className="layered-setting layered-scalar" key={key}>
            <span>{ui.roleSettingScalar(key)}</span>
            <Switch
              label={`${ui.roleSettingScalar(key)} ${ui.systemDefaults}`}
              checked={defaults}
              disabled
              hideLabel
              className="layer-parent-switch"
              onChange={() => {}}
            />
            {settings.role_name ? (
              <Switch
                label={`${ui.roleSettingScalar(key)} ${settings.role_name}`}
                checked={Boolean(roleValue)}
                disabled
                hideLabel
                className="layer-parent-switch"
                onChange={() => {}}
              />
            ) : (
              <span className="layer-empty">{ui.noRole}</span>
            )}
            <SettingSwitch
              label={`${ui.roleSettingScalar(key)} ${ui.agentValue}`}
              value={current}
              overridden={Object.hasOwn(settings.overrides, key)}
              disabled={busy || agent.archived}
              onChange={(value) => void write({ [key]: value })}
              onReset={() => void write({ [key]: null })}
            />
          </div>
        );
      })}
      <Button
        type="button"
        disabled={busy || agent.archived}
        onClick={() =>
          void write({
            skills: Object.fromEntries(
              Object.keys(settings.overrides.skills ?? {}).map((key) => [
                key,
                null,
              ]),
            ),
            integrations: Object.fromEntries(
              Object.keys(settings.overrides.integrations ?? {}).map((key) => [
                key,
                null,
              ]),
            ),
            tools: Object.fromEntries(
              Object.keys(settings.overrides.tools ?? {})
                .filter((key) => visibleSettingKey("tools", key, connection))
                .map((key) => [key, null]),
            ),
            system_information: null,
            ...(Object.hasOwn(settings.overrides, "change_plans")
              ? { change_plans: null }
              : {}),
            memory_save_on_events: null,
            access_scope: null,
            delegation_max_active: null,
            delegation_max_depth: null,
            delegation_executors: Object.fromEntries(
              Object.keys(settings.overrides.delegation_executors ?? {}).map(
                (key) => [key, null],
              ),
            ),
          })
        }
      >
        {ui.resetAllOverrides}
      </Button>
      <fieldset className="layered-group">
        <legend>{ui.accessScope}</legend>
        <div className="layered-columns">
          <span aria-hidden="true" />
          <span>{ui.systemDefaults}</span>
          <span>{settings.role_name ?? ui.noRole}</span>
          <span>{ui.agentValue}</span>
        </div>
        <div className="layered-setting layered-scalar">
          <span>{ui.accessScope}</span>
          <span className="layer-value">
            {settings.defaults.values.access_scope ?? "—"}
          </span>
          <span className="layer-value">
            {settings.role_values?.access_scope ??
              settings.defaults.values.access_scope ??
              "—"}
          </span>
          <select
            aria-label={ui.accessScope}
            value={settings.effective.access_scope ?? "workspace"}
            disabled={busy || agent.archived}
            onChange={(event) =>
              void write({
                access_scope: event.target.value as
                  | "everywhere"
                  | "workspace"
                  | "project",
              })
            }
          >
            <option value="everywhere">{ui.everywhereScope}</option>
            <option value="workspace">{ui.workspaceScope}</option>
            <option value="project">{ui.projectScope}</option>
          </select>
          <button
            title={`${ui.reset} ${ui.accessScope}`}
            type="button"
            className="setting-reset"
            aria-label={`${ui.reset} ${ui.accessScope}`}
            disabled={
              busy ||
              agent.archived ||
              !Object.hasOwn(settings.overrides, "access_scope")
            }
            onClick={() => void write({ access_scope: null })}
          >
            {ui.reset}
          </button>
        </div>
      </fieldset>
    </section>
  );
}

export function Roles({
  connection,
  onUnauthorized,
  selectedRoleId,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  selectedRoleId?: string;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const integrationNames = useIntegrationNames(api, connection);
  const [selectedId, setSelectedId] = useState(selectedRoleId);
  const [name, setName] = useState("");
  const [newRoleName, setNewRoleName] = useState("");
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [problem, setProblem] = useState<Problem>();
  const [error, setError] = useState("");
  const [references, setReferences] = useState<RoleReference[]>([]);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [busy, setBusy] = useState(false);
  const roles = useInfiniteQuery({
    queryKey: [
      "roles",
      connection.baseUrl,
      showArchived,
      ...(catalogSort(connection.capabilities) ? [{ sort: "name" }] : []),
    ],
    queryFn: async ({ pageParam, signal }) => {
      const result = await api.GET("/roles", {
        params: {
          query: {
            limit: 100,
            include_archived: showArchived,
            ...(catalogSort(connection.capabilities)
              ? { sort: "name" as const }
              : {}),
            ...(pageParam ? { cursor: pageParam } : {}),
          },
        },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
  const items = roles.data?.pages.flatMap((page) => page.items) ?? [];
  const visibleItems = items.filter((role) =>
    role.name.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase()),
  );
  const selected = items.find((role) => role.id === selectedId);
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const loadedRoleId = selected?.id;
  useEffect(() => {
    setSelectedId(selectedRoleId);
    setCreating(false);
  }, [selectedRoleId]);
  useEffect(() => {
    const role = loadedRoleId ? selectedRef.current : undefined;
    setName(role?.name ?? "");
    setDraft((role?.overrides ?? {}) as Record<string, unknown>);
    setProblem(undefined);
    setError("");
    setReferences([]);
  }, [loadedRoleId]);
  useEffect(() => {
    if (
      selectedId &&
      !selected &&
      roles.hasNextPage &&
      !roles.isFetching &&
      !roles.isError
    )
      void roles.fetchNextPage();
  }, [selectedId, selected, roles]);

  function openRole(roleId: string) {
    setCreating(false);
    setSelectedId(roleId);
    pushRoute({ name: "roles", roleId });
  }

  async function refresh() {
    await cache.invalidateQueries({ queryKey: ["roles", connection.baseUrl] });
  }
  async function createRole(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setProblem(undefined);
    setBusy(true);
    try {
      const result = await api.POST("/roles", {
        ...settingsWriteOptions(connection),
        body: { name: newRoleName.trim() },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setCreating(false);
      setNewRoleName("");
      await refresh();
      openRole(result.data.id);
    } catch (e) {
      if (e instanceof ApiError && e.problem) setProblem(e.problem);
      else setError(e instanceof Error ? e.message : ui.roleSaveError);
    } finally {
      setBusy(false);
    }
  }
  async function saveName(event: React.FormEvent) {
    event.preventDefault();
    if (!selected || selected.archived || name.trim() === selected.name) return;
    setError("");
    setProblem(undefined);
    setBusy(true);
    try {
      const result = await api.PATCH("/roles/{role_id}", {
        ...settingsWriteOptions(connection),
        params: { path: { role_id: selected.id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { name: name.trim() },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setName(result.data.name);
      await refresh();
    } catch (e) {
      if (e instanceof ApiError && e.problem) setProblem(e.problem);
      else setError(e instanceof Error ? e.message : ui.roleSaveError);
    } finally {
      setBusy(false);
    }
  }
  async function saveSettings() {
    if (!selected || selected.archived) return;
    const original = selected.overrides as Record<string, unknown>;
    const overrides: Record<string, unknown> = {};
    for (const group of ["skills", "integrations", "tools"] as const) {
      const values = (draft[group] ?? {}) as Record<string, boolean>;
      const before = (original[group] ?? {}) as Record<string, boolean>;
      const delta: Record<string, boolean | null> = {};
      for (const key of new Set([
        ...Object.keys(values),
        ...Object.keys(before),
      ])) {
        if (
          visibleSettingKey(group, key, connection) &&
          values[key] !== before[key]
        )
          delta[key] = values[key] ?? null;
      }
      if (Object.keys(delta).length) overrides[group] = delta;
    }
    for (const key of [
      "system_information",
      "change_plans",
      "memory_save_on_events",
      "delegation_max_active",
      "delegation_max_depth",
      "access_scope",
    ] as const) {
      if (draft[key] !== original[key]) overrides[key] = draft[key] ?? null;
    }
    const executorValues = (draft.delegation_executors ?? {}) as Record<
      string,
      string | false
    >;
    const executorBefore = (original.delegation_executors ?? {}) as Record<
      string,
      string | false
    >;
    const executorDelta: Record<string, string | false | null> = {};
    for (const key of new Set([
      ...Object.keys(executorValues),
      ...Object.keys(executorBefore),
    ])) {
      if (executorValues[key] !== executorBefore[key])
        executorDelta[key] = executorValues[key] ?? null;
    }
    if (Object.keys(executorDelta).length)
      overrides.delegation_executors = executorDelta;
    setBusy(true);
    setError("");
    setProblem(undefined);
    try {
      const body = { overrides } as components["schemas"]["RolePatch"];
      const result = await api.PATCH("/roles/{role_id}", {
        ...settingsWriteOptions(connection),
        params: { path: { role_id: selected.id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setDraft(result.data.overrides as Record<string, unknown>);
      await refresh();
    } catch (e) {
      if (e instanceof ApiError && e.problem) setProblem(e.problem);
      else setError(e instanceof Error ? e.message : ui.roleSaveError);
    } finally {
      setBusy(false);
    }
  }
  function changeMap(
    group: "skills" | "integrations" | "tools",
    key: string,
    value: boolean | null,
  ) {
    setDraft((current) => {
      const next = { ...current };
      const values = { ...((next[group] ?? {}) as Record<string, boolean>) };
      if (value === null) delete values[key];
      else values[key] = value;
      next[group] = values;
      return next;
    });
  }
  async function duplicate(role: Role) {
    const copyName = window.prompt(ui.roleDuplicateName, `${role.name} copy`);
    if (!copyName?.trim()) return;
    try {
      const result = await api.POST("/roles/{role_id}/duplicate", {
        params: { path: { role_id: role.id } },
        body: { name: copyName.trim() },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      await refresh();
      openRole(result.data.id);
    } catch (e) {
      setProblem(e instanceof ApiError ? e.problem : undefined);
      setError(e instanceof Error ? e.message : ui.roleSaveError);
    }
  }
  async function archive(role: Role) {
    setProblem(undefined);
    setError("");
    setReferences([]);
    try {
      const result = await api.POST("/roles/{role_id}/archive", {
        params: { path: { role_id: role.id } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      await refresh();
      setSelectedId(undefined);
      replaceRoute({ name: "roles" });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setProblem(e.problem);
        await loadReferences(role);
      } else {
        setProblem(e instanceof ApiError ? e.problem : undefined);
        setError(e instanceof Error ? e.message : ui.roleSaveError);
      }
    }
  }
  async function loadReferences(role: Role) {
    try {
      let cursor: string | undefined;
      const found: RoleReference[] = [];
      do {
        const page = await api.GET("/roles/{role_id}/agents", {
          params: {
            path: { role_id: role.id },
            query: {
              limit: 100,
              ...(catalogSort(connection.capabilities)
                ? { sort: "name" as const }
                : {}),
              ...(cursor ? { cursor } : {}),
            },
          },
        });
        if (!page.data) throw new ApiError(page.response.status, page.error);
        found.push(...page.data.items);
        cursor = page.data.next_cursor ?? undefined;
      } while (cursor);
      setReferences(found);
    } catch (refError) {
      setError(
        refError instanceof Error ? refError.message : ui.roleReferencesError,
      );
    }
  }
  async function restore(role: Role) {
    try {
      const result = await api.POST("/roles/{role_id}/restore", {
        params: { path: { role_id: role.id } },
        body: {},
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      await refresh();
      setSelectedId(role.id);
    } catch (e) {
      setProblem(e instanceof ApiError ? e.problem : undefined);
      setError(e instanceof Error ? e.message : ui.roleSaveError);
    }
  }
  return (
    <Page
      title={ui.roles}
      focusKey={creating ? "create-role" : (selectedId ?? "roles")}
      actions={
        <Button
          variant="primary"
          onClick={() => {
            setCreating(true);
            setError("");
            setProblem(undefined);
          }}
        >
          {ui.createRole}
        </Button>
      }
    >
      <BackendsLayout
        storageKey="aodev.roleListWidth"
        resizeLabel={ui.resizeRoleList}
        list={
          <div className="backend-list-pane">
            <label className="backend-list-filter">
              <span>{ui.filterRoles}</span>
              <input
                type="search"
                size={1}
                value={filter}
                onChange={(event) => setFilter(event.currentTarget.value)}
              />
            </label>
            {roles.isPending ? (
              <p>{ui.loadingRoles}</p>
            ) : roles.isError ? (
              <p role="alert">{ui.rolesLoadError}</p>
            ) : visibleItems.length ? (
              <ul className="backend-list" aria-label={ui.roles}>
                {orderCatalog(visibleItems).map((role) => (
                  <CatalogListItem
                    key={role.id}
                    href={routeHref({ name: "roles", roleId: role.id })}
                    selected={role.id === selectedId}
                    onSelect={() => openRole(role.id)}
                  >
                    {role.name}
                    {role.archived ? ` · ${ui.archived}` : ""}
                  </CatalogListItem>
                ))}
              </ul>
            ) : filter.trim() ? (
              <p className="muted">{ui.rolesFilterEmpty}</p>
            ) : (
              <EmptyState title={ui.noRoles} />
            )}
            {roles.hasNextPage && (
              <Button
                disabled={roles.isFetchingNextPage}
                onClick={() => void roles.fetchNextPage()}
              >
                {ui.loadMore}
              </Button>
            )}
            <Switch
              label={ui.showArchived}
              checked={showArchived}
              onChange={setShowArchived}
            />
          </div>
        }
      >
        <section className="project-detail" aria-label={ui.roleDetails}>
          {error && <p role="alert">{error}</p>}
          {problem && <ProblemNotice problem={problem} />}
          {creating ? (
            <section className="catalog-form">
              <h2>{ui.createRole}</h2>
              <form onSubmit={(event) => void createRole(event)}>
                <label>
                  {ui.roleName}
                  <input
                    data-autofocus
                    value={newRoleName}
                    onChange={(event) => setNewRoleName(event.target.value)}
                    required
                  />
                </label>
                <FormActions
                  optOut={
                    <ActionButton
                      icon={<X size={16} />}
                      onClick={() => setCreating(false)}
                    >
                      {ui.cancel}
                    </ActionButton>
                  }
                >
                  <ActionButton
                    type="submit"
                    icon={<Plus size={16} />}
                    variant="primary"
                    disabled={busy || !newRoleName.trim()}
                  >
                    {ui.createRole}
                  </ActionButton>
                </FormActions>
              </form>
            </section>
          ) : !selected ? (
            <EmptyState title={ui.rolesSelectPrompt} headingLevel={2} />
          ) : (
            <>
              <section className="catalog-form">
                <h2>{selected.name}</h2>
                <form onSubmit={(event) => void saveName(event)}>
                  <label>
                    {ui.roleName}
                    <input
                      value={name}
                      disabled={selected.archived}
                      onChange={(event) => setName(event.target.value)}
                      required
                    />
                  </label>
                  {!selected.archived && (
                    <FormActions>
                      <ActionButton
                        icon={<Save size={16} />}
                        type="submit"
                        variant="primary"
                        disabled={busy || name.trim() === selected.name}
                      >
                        {ui.saveRole}
                      </ActionButton>
                    </FormActions>
                  )}
                </form>
              </section>
              <h3>{ui.roleReferences}</h3>
              <Button onClick={() => void loadReferences(selected)}>
                {ui.loadRoleReferences}
              </Button>
              {references.length ? (
                <ul>
                  {orderCatalog(references).map((agent) => (
                    <li key={agent.id}>
                      <a href={`#/agents/${encodeURIComponent(agent.id)}`}>
                        {agent.name}
                      </a>
                      {agent.archived ? ` · ${ui.archived}` : ""}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>{selected.archived ? ui.archived : ui.noRoleReferences}</p>
              )}
              <h3>{ui.agentSettings}</h3>
              {(["skills", "integrations", "tools"] as const).map((group) => {
                const defaults = (selected.defaults?.values?.[group] ??
                  {}) as Record<string, boolean>;
                const effective = (selected.effective[group] ?? {}) as Record<
                  string,
                  boolean
                >;
                const values = (draft[group] ?? {}) as Record<string, boolean>;
                const keys = [
                  ...new Set([
                    ...Object.keys(defaults),
                    ...Object.keys(effective),
                    ...Object.keys(values),
                  ]),
                ]
                  .filter((key) => visibleSettingKey(group, key, connection))
                  .sort();
                return keys.length ? (
                  <fieldset className="layered-group" key={group}>
                    <legend>{ui.roleSettingGroup(group)}</legend>
                    <div className="role-layer-columns">
                      <span aria-hidden="true" />
                      <span>{ui.systemDefaults}</span>
                      <span>{ui.roleValue}</span>
                    </div>
                    <div className="layered-bulk-actions">
                      <Button
                        type="button"
                        disabled={selected.archived || busy}
                        onClick={() =>
                          setDraft((current) => ({
                            ...current,
                            [group]: Object.fromEntries(
                              keys.map((key) => [key, true]),
                            ),
                          }))
                        }
                      >
                        {ui.enableAll}
                      </Button>
                      <Button
                        type="button"
                        disabled={selected.archived || busy}
                        onClick={() =>
                          setDraft((current) => ({
                            ...current,
                            [group]: Object.fromEntries(
                              keys.map((key) => [key, false]),
                            ),
                          }))
                        }
                      >
                        {ui.disableAll}
                      </Button>
                      <Button
                        type="button"
                        disabled={selected.archived || busy}
                        onClick={() =>
                          setDraft((current) => ({ ...current, [group]: {} }))
                        }
                      >
                        {ui.resetGroup}
                      </Button>
                    </div>
                    {(group === "tools"
                      ? keys
                      : orderByName(
                          keys,
                          (key) => key,
                          (key) => settingLabel(group, key, integrationNames),
                        )
                    ).map((key) => (
                      <div className="role-layer-row" key={key}>
                        <span>
                          {settingLabel(group, key, integrationNames)}
                          {group === "skills" && (
                            <small className="session-meta">{key}</small>
                          )}
                        </span>
                        <Switch
                          label={`${settingLabel(group, key, integrationNames)} ${ui.systemDefaults}`}
                          checked={Boolean(defaults[key])}
                          disabled
                          hideLabel
                          className="layer-parent-switch"
                          onChange={() => {}}
                        />
                        <SettingSwitch
                          label={`${settingLabel(group, key, integrationNames)} ${ui.roleValue}`}
                          value={values[key] ?? defaults[key] ?? false}
                          overridden={Object.hasOwn(values, key)}
                          disabled={selected.archived || busy}
                          onChange={(value) => changeMap(group, key, value)}
                          onReset={() => changeMap(group, key, null)}
                        />
                      </div>
                    ))}
                  </fieldset>
                ) : null;
              })}
              <div className="role-layer-columns">
                <span aria-hidden="true" />
                <span>{ui.systemDefaults}</span>
                <span>{ui.roleValue}</span>
              </div>
              {availableBooleanSettings(selected.defaults?.values).map(
                (key) => (
                  <div className="role-layer-row" key={key}>
                    <span>{ui.roleSettingScalar(key)}</span>
                    <Switch
                      label={`${ui.roleSettingScalar(key)} ${ui.systemDefaults}`}
                      checked={Boolean(selected.defaults?.values?.[key])}
                      disabled
                      hideLabel
                      className="layer-parent-switch"
                      onChange={() => {}}
                    />
                    <SettingSwitch
                      key={key}
                      label={`${ui.roleSettingScalar(key)} ${ui.roleValue}`}
                      value={
                        (draft[key] as boolean | undefined) ??
                        selected.defaults?.values?.[key] ??
                        false
                      }
                      overridden={Object.hasOwn(draft, key)}
                      disabled={selected.archived || busy}
                      onChange={(value) =>
                        setDraft((current) => ({ ...current, [key]: value }))
                      }
                      onReset={() =>
                        setDraft((current) => {
                          const next = { ...current };
                          delete next[key];
                          return next;
                        })
                      }
                    />
                  </div>
                ),
              )}
              {(["delegation_max_active", "delegation_max_depth"] as const).map(
                (key) => (
                  <div className="role-layer-row" key={key}>
                    <span>{ui.roleSettingNumber(key)}</span>
                    <span className="layer-value">
                      {selected.defaults?.values?.[key] ?? "—"}
                    </span>
                    <div
                      className={`layered-setting role-scalar-value${Object.hasOwn(draft, key) ? " is-overridden" : ""}`}
                    >
                      <input
                        aria-label={ui.roleSettingNumber(key)}
                        type="number"
                        min={1}
                        max={16}
                        value={
                          (draft[key] as number | undefined) ??
                          selected.defaults?.values?.[key] ??
                          (key === "delegation_max_active" ? 3 : 2)
                        }
                        disabled={selected.archived || busy}
                        onChange={(event) =>
                          setDraft((current) => ({
                            ...current,
                            [key]: Number(event.target.value),
                          }))
                        }
                      />
                      <button
                        title={`${ui.reset} ${ui.roleSettingNumber(key)}`}
                        type="button"
                        className="setting-reset"
                        aria-label={`${ui.reset} ${ui.roleSettingNumber(key)}`}
                        data-inherited={!Object.hasOwn(draft, key)}
                        disabled={
                          selected.archived ||
                          busy ||
                          !Object.hasOwn(draft, key)
                        }
                        onClick={() =>
                          setDraft((current) => {
                            const next = { ...current };
                            delete next[key];
                            return next;
                          })
                        }
                      >
                        {ui.reset}
                      </button>
                    </div>
                  </div>
                ),
              )}
              <div className="role-layer-row">
                <span>{ui.accessScope}</span>
                <span className="layer-value">
                  {selected.defaults?.values?.access_scope ?? "—"}
                </span>
                <div
                  className={`layered-setting role-scalar-value${Object.hasOwn(draft, "access_scope") ? " is-overridden" : ""}`}
                >
                  <select
                    aria-label={ui.accessScope}
                    value={
                      (draft.access_scope as string | undefined) ??
                      selected.defaults?.values?.access_scope ??
                      "workspace"
                    }
                    disabled={selected.archived || busy}
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        access_scope: event.target.value,
                      }))
                    }
                  >
                    <option value="everywhere">{ui.everywhereScope}</option>
                    <option value="workspace">{ui.workspaceScope}</option>
                    <option value="project">{ui.projectScope}</option>
                  </select>
                  <button
                    title={`${ui.reset} ${ui.accessScope}`}
                    type="button"
                    className="setting-reset"
                    aria-label={`${ui.reset} ${ui.accessScope}`}
                    data-inherited={!Object.hasOwn(draft, "access_scope")}
                    disabled={
                      selected.archived ||
                      busy ||
                      !Object.hasOwn(draft, "access_scope")
                    }
                    onClick={() =>
                      setDraft((current) => {
                        const next = { ...current };
                        delete next.access_scope;
                        return next;
                      })
                    }
                  >
                    {ui.reset}
                  </button>
                </div>
              </div>
              <FormActions>
                {!selected.archived && (
                  <>
                    <ActionButton
                      icon={<Save size={16} />}
                      variant="primary"
                      disabled={busy}
                      onClick={() => void saveSettings()}
                    >
                      {ui.saveRole}
                    </ActionButton>
                    <ActionButton
                      icon={<RotateCcw size={16} />}
                      className="action-overflow-item"
                      disabled={busy}
                      onClick={() => setDraft({})}
                    >
                      {ui.resetAllOverrides}
                    </ActionButton>
                  </>
                )}
                <ActionButton
                  icon={<Copy size={16} />}
                  className="action-overflow-item"
                  onClick={() => void duplicate(selected)}
                >
                  {ui.duplicate}
                </ActionButton>
                <Menu.Root>
                  <Menu.Trigger asChild>
                    <IconButton
                      label={ui.moreActions}
                      className="action-overflow"
                      variant="secondary"
                    >
                      <Ellipsis aria-hidden="true" />
                    </IconButton>
                  </Menu.Trigger>
                  <Menu.Content>
                    {!selected.archived && (
                      <Menu.Item disabled={busy} onSelect={() => setDraft({})}>
                        {ui.resetAllOverrides}
                      </Menu.Item>
                    )}
                    <Menu.Item onSelect={() => void duplicate(selected)}>
                      {ui.duplicate}
                    </Menu.Item>
                  </Menu.Content>
                </Menu.Root>
                {selected.archived ? (
                  <ActionButton
                    icon={<ArchiveRestore size={16} />}
                    onClick={() => void restore(selected)}
                  >
                    {ui.restoreRole}
                  </ActionButton>
                ) : (
                  <ActionButton
                    icon={<Archive size={16} />}
                    variant="danger"
                    onClick={() => void archive(selected)}
                  >
                    {ui.archiveRole}
                  </ActionButton>
                )}
              </FormActions>
            </>
          )}
        </section>
      </BackendsLayout>
    </Page>
  );
}
