import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createApi, type Info } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { pushRoute, resolveRoute, routeHref } from "../../app/routes";
import { Tooltip, TooltipProvider } from "../../components/overlays";
import { EmptyState, IconButton, KeyValueList } from "../../components/ui";
import { orderCatalog } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { IntegrationsEditor } from "../integrations/Integrations";
import { BackendRow } from "./BackendRow";
import { ConfigurationSection } from "./ConfigurationSection";
import { MemoryPanel } from "./MemoryPanel";

declare const __UI_VERSION__: string;
declare const __BUILD_TIME__: string | undefined;
declare const __COMMIT__: string | undefined;

type Option = components["schemas"]["SystemConfigOption"];
type Change = components["schemas"]["SystemConfigChange"];
type ConfigSource = components["schemas"]["ConfigSource"];
type Tab = { key: string; label: string; description: string };

export function System({
  connection,
  section,
  backendId,
  integrationId,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  section?: string;
  backendId?: string;
  integrationId?: string;
  onUnauthorized?: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, () => {}),
    [connection.baseUrl, connection.token],
  );
  const [info, setInfo] = useState<Info | null>(null);
  const [backends, setBackends] = useState<
    readonly components["schemas"]["Backend"][]
  >([]);
  const [inventory, setInventory] = useState<
    components["schemas"]["Inventory"] | null
  >(null);
  const [sources, setSources] = useState<ConfigSource[] | null>(null);
  const [sourceError, setSourceError] = useState(false);
  const [configOptions, setConfigOptions] = useState<Option[]>([]);
  const [changes, setChanges] = useState<Change[]>([]);
  const [runtimeComponents, setRuntimeComponents] = useState<
    components["schemas"]["ConfigComponentRuntime"][]
  >([]);
  const [managedPath, setManagedPath] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [error, setError] = useState("");
  const [requestedSection, setRequestedSection] = useState(section);
  const [selectedBackend, setSelectedBackend] = useState(backendId);
  const [selectedIntegration, setSelectedIntegration] = useState(integrationId);
  const lastHash = useRef(window.location.hash);
  useEffect(() => setRequestedSection(section), [section]);
  useEffect(() => setSelectedBackend(backendId), [backendId]);
  useEffect(() => setSelectedIntegration(integrationId), [integrationId]);
  useEffect(() => {
    const onHashChange = () => {
      if (window.location.hash === lastHash.current) return;
      lastHash.current = window.location.hash;
      const route = resolveRoute(window.location.hash);
      if (route.name === "system") {
        setRequestedSection(route.section);
        setSelectedBackend(undefined);
        setSelectedIntegration(undefined);
      } else if (route.name === "backend") {
        setRequestedSection("backends");
        setSelectedBackend(route.backendId);
        setSelectedIntegration(undefined);
      } else if (route.name === "integration") {
        setRequestedSection("integrations");
        setSelectedBackend(undefined);
        setSelectedIntegration(route.integrationId);
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);
  const selectBackend = useCallback((id: string) => {
    setSelectedBackend(id);
    lastHash.current = routeHref({ name: "backend", backendId: id });
    pushRoute({ name: "backend", backendId: id });
  }, []);
  const selectIntegration = useCallback((id: string) => {
    setSelectedIntegration(id);
    lastHash.current = routeHref({ name: "integration", integrationId: id });
    pushRoute({ name: "integration", integrationId: id });
  }, []);
  const clearIntegrationSelection = useCallback(() => {
    setSelectedIntegration(undefined);
    lastHash.current = routeHref({ name: "system", section: "integrations" });
    pushRoute({ name: "system", section: "integrations" });
  }, []);

  const load = useCallback(async () => {
    setRefreshKey((key) => key + 1);
    setRefreshing(true);
    setError("");
    try {
      const [infoResult, backendsResult] = await Promise.all([
        api.GET("/info"),
        api.GET("/backends"),
      ]);
      if (infoResult.data) {
        setInfo(infoResult.data);
        if (backendsResult.data)
          setBackends(backendsResult.data.backends ?? []);
        if (infoResult.data.capabilities?.includes("system-inventory")) {
          try {
            const result = await api.GET("/inventory");
            if (result.data) setInventory(result.data);
          } catch {
            setInventory(null);
          }
        }
        if (infoResult.data.capabilities?.includes("system-configuration")) {
          try {
            const result = await api.GET("/system/config/sources");
            if (result.data) {
              setSources(result.data.sources);
              setSourceError(false);
            } else {
              setSourceError(true);
            }
          } catch {
            setSourceError(true);
          }
        } else {
          setSources(null);
          setSourceError(false);
        }
      } else if (backendsResult.data)
        setBackends(backendsResult.data.backends ?? []);
    } catch {
      setError(ui.infoLoadError);
    } finally {
      setRefreshing(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const onConfigState = useCallback(
    (
      options: Option[],
      pendingChanges: Change[],
      runtime: components["schemas"]["ConfigComponentRuntime"][],
      path: string | null,
    ) => {
      setConfigOptions(options);
      setChanges(pendingChanges);
      setRuntimeComponents(runtime);
      setManagedPath(path);
    },
    [],
  );
  const knownTabs: Tab[] = [
    { key: "system", label: ui.systemTab, description: ui.systemDescription },
    { key: "server", label: ui.serverTab, description: ui.serverDescription },
    {
      key: "workspace",
      label: ui.workspaceTab,
      description: ui.workspaceDescription,
    },
    {
      key: "backends",
      label: ui.backendsTab,
      description: ui.backendsDescription,
    },
  ];
  if (info?.capabilities?.includes("integrations")) {
    knownTabs.push({
      key: "integrations",
      label: ui.integrations,
      description: ui.integrationsDescription,
    });
  }
  const hasMemoryConfig = configOptions.some(
    (o) => !o.backend_id && o.key[0] === "memory",
  );
  if (info?.capabilities?.includes("memory") || hasMemoryConfig) {
    knownTabs.push({
      key: "memory",
      label: ui.memory,
      description: "Inspect the running memory store and its entries.",
    });
  }
  const additional = [
    ...new Set(
      configOptions
        .filter((o) => !o.backend_id)
        .map((o) => o.key[0])
        .filter(
          (k): k is string => !!k && !knownTabs.some((tab) => tab.key === k),
        ),
    ),
  ].sort();
  const tabs = [
    ...knownTabs,
    ...additional.map((key) => ({
      key,
      label: key[0].toUpperCase() + key.slice(1),
      description: ui.genericConfigDescription(key),
    })),
  ];
  const selectedKey =
    requestedSection && tabs.some((tab) => tab.key === requestedSection)
      ? requestedSection
      : "system";
  const pendingCount = configOptions.filter((o) =>
    Object.hasOwn(o, "pending_value"),
  ).length;
  // Staged removals whose option rows are gone from the snapshot: they only
  // surface through the projection of the write that staged them.
  const removalChanges = changes.filter(
    (change) =>
      change.stored_value === null &&
      !configOptions.some(
        (option) =>
          (option.backend_id ?? null) === (change.backend_id ?? null) &&
          option.key.join(".") === change.key.join(".") &&
          Object.hasOwn(option, "pending_value"),
      ),
  );
  const stagedCount = pendingCount + removalChanges.length;
  const overrides = new Set(
    changes
      .filter((change) => change.overridden_by)
      .map((change) => `${change.backend_id ?? ""}:${change.key.join(".")}`),
  );
  const tabHasChanges = (key: string) =>
    configOptions.some((option) => {
      const belongs =
        key === "backends"
          ? !!option.backend_id
          : !option.backend_id && option.key[0] === key;
      return (
        belongs &&
        (Object.hasOwn(option, "pending_value") ||
          overrides.has(`${option.backend_id ?? ""}:${option.key.join(".")}`) ||
          (Object.hasOwn(option, "pending_value") &&
            (option.source.startsWith("config:") ||
              ["env", "cli"].some(
                (p) => option.source === p || option.source.startsWith(`${p}:`),
              ))))
      );
    }) ||
    removalChanges.some((change) =>
      key === "backends"
        ? !!change.backend_id
        : !change.backend_id && (change.key[0] ?? "") === key,
    );
  const tokenInUse = connection.token ? "yes" : "no";

  return (
    <Page
      title={ui.systemTitle}
      actions={
        <TooltipProvider>
          <Tooltip text={ui.refresh}>
            <IconButton
              label={ui.refresh}
              onClick={() => void load()}
              disabled={refreshing}
            >
              ↻
            </IconButton>
          </Tooltip>
        </TooltipProvider>
      }
    >
      {error && <p role="alert">{error}</p>}
      <div className="system-page">
        {stagedCount > 0 && (
          <output className="config-restart">
            {ui.restartNotice(stagedCount)}
          </output>
        )}
        <div
          className="system-tabs"
          role="tablist"
          aria-label={ui.systemTitle}
          onKeyDown={(event) => {
            const current = tabs.findIndex((tab) => tab.key === selectedKey);
            let next = current;
            if (event.key === "ArrowRight") next = (current + 1) % tabs.length;
            else if (event.key === "ArrowLeft")
              next = (current - 1 + tabs.length) % tabs.length;
            else if (event.key === "Home") next = 0;
            else if (event.key === "End") next = tabs.length - 1;
            else return;
            event.preventDefault();
            document.getElementById(`system-tab-${tabs[next].key}`)?.focus();
          }}
        >
          {tabs.map((tab) => (
            <button
              title={tab.label}
              key={tab.key}
              id={`system-tab-${tab.key}`}
              type="button"
              role="tab"
              aria-selected={tab.key === selectedKey}
              aria-controls={`system-panel-${tab.key}`}
              tabIndex={tab.key === selectedKey ? 0 : -1}
              onClick={() => {
                const next = tab.key === "system" ? undefined : tab.key;
                setRequestedSection(next);
                setSelectedBackend(undefined);
                setSelectedIntegration(undefined);
                lastHash.current = routeHref({ name: "system", section: next });
                pushRoute({ name: "system", section: next });
              }}
            >
              {tabHasChanges(tab.key) && (
                <>
                  <span aria-hidden="true" className="system-tab-indicator">
                    •
                  </span>
                  <span className="sr-only">{ui.tabHasChanges}</span>
                </>
              )}
              {tab.label}
            </button>
          ))}
        </div>
        <section
          id={`system-panel-${selectedKey}`}
          role="tabpanel"
          aria-labelledby={`system-tab-${selectedKey}`}
          className="system-tab-panel"
        >
          <p>{tabs.find((tab) => tab.key === selectedKey)?.description}</p>
          {selectedKey === "system" && (
            <>
              <section className="system-section">
                <h2>{ui.systemSnapshot}</h2>
                <KeyValueList
                  items={[
                    {
                      label: ui.implementation,
                      value: info?.implementation ?? ui.notAvailable,
                    },
                    {
                      label: ui.apiVersion,
                      value: info?.version ?? ui.notAvailable,
                    },
                    {
                      label: ui.serverVersion,
                      value: info?.server_version ?? ui.notAvailable,
                    },
                    {
                      label: ui.capabilities,
                      value: info?.capabilities?.join(", ") ?? ui.notAvailable,
                    },
                    { label: ui.uiVersion, value: __UI_VERSION__ },
                    {
                      label: ui.buildTime,
                      value: __BUILD_TIME__ ?? ui.notAvailable,
                    },
                    { label: ui.commit, value: __COMMIT__ ?? ui.notAvailable },
                  ]}
                />
              </section>
              {info?.capabilities?.includes("system-configuration") && (
                <section className="system-section">
                  <h2>{ui.configSources}</h2>
                  {sourceError ? (
                    <output>{ui.configSourcesUnavailable}</output>
                  ) : (
                    <ol>
                      {(sources ?? []).map((source) => (
                        <li
                          key={`${source.kind}:${source.location ?? ""}:${source.used}`}
                        >
                          {source.kind === "config"
                            ? ui.configSourceConfig
                            : {
                                defaults: ui.configSourceDefaults,
                                managed: ui.configSourceManaged,
                                env: ui.configSourceEnv,
                                cli: ui.configSourceCli,
                              }[source.kind]}
                          {source.location && (
                            <>
                              {" "}
                              — <code>{source.location}</code>
                            </>
                          )}{" "}
                          —{" "}
                          {source.kind === "managed" || source.kind === "config"
                            ? source.used
                              ? ui.configSourceRead
                              : ui.configSourceUnread
                            : source.used
                              ? ui.configSourceUsed
                              : ui.configSourceUnused}
                        </li>
                      ))}
                    </ol>
                  )}
                  <p>{ui.configSourcePrecedence}</p>
                  {managedPath && (
                    <p>
                      {ui.configManagedFile}: <code>{managedPath}</code>
                    </p>
                  )}
                </section>
              )}
              <section className="system-section">
                <h2>{ui.backends}</h2>
                {backends.length === 0 && (
                  <EmptyState title={ui.noSessions} headingLevel={3} />
                )}
                <ul className="system-backends">
                  {orderCatalog(backends).map((backend) => (
                    <BackendRow
                      key={backend.id}
                      connection={connection}
                      backend={backend}
                      onNavigate={selectBackend}
                    />
                  ))}
                </ul>
              </section>
              <section className="system-section">
                <h2>{ui.connectionInfo}</h2>
                <KeyValueList
                  items={[
                    { label: ui.baseUrl, value: connection.baseUrl },
                    { label: ui.tokenInUse, value: tokenInUse },
                  ]}
                />
              </section>
              {info?.capabilities?.includes("system-inventory") ? (
                <section className="system-section">
                  <h2>{ui.inventory}</h2>
                  <KeyValueList
                    items={[
                      {
                        label: ui.storage,
                        value: inventory?.storage.type ?? ui.notAvailable,
                      },
                      {
                        label: ui.storagePath,
                        value: inventory?.storage.path ?? ui.notAvailable,
                      },
                      {
                        label: ui.memory,
                        value:
                          inventory?.memory.implementation ?? ui.notAvailable,
                      },
                    ]}
                  />
                  <h3>{ui.tools}</h3>
                  {inventory?.tools.map((tool) => (
                    <p key={tool.name}>
                      {tool.name} —{" "}
                      {{
                        available: ui.toolAvailable,
                        unavailable: ui.toolUnavailable,
                        unknown: ui.toolUnknown,
                      }[tool.availability] ?? ui.toolUnknown}
                    </p>
                  ))}
                </section>
              ) : info ? (
                <p>{ui.inventoryUnsupported}</p>
              ) : null}
            </>
          )}
          {selectedKey === "integrations" && (
            <IntegrationsEditor
              connection={connection}
              onUnauthorized={onUnauthorized ?? (() => {})}
              selectedId={selectedIntegration}
              onSelect={selectIntegration}
              onClearSelection={clearIntegrationSelection}
            />
          )}
          {selectedKey === "memory" &&
            info?.capabilities?.includes("memory") && (
              <MemoryPanel api={api} info={info} refreshKey={refreshKey} />
            )}
          {info?.capabilities?.includes("system-configuration") &&
          selectedKey !== "integrations" ? (
            <ConfigurationSection
              api={api}
              info={info}
              connection={connection}
              refreshKey={refreshKey}
              sectionKey={selectedKey}
              backendId={selectedBackend}
              runningBackendIds={backends.map((backend) => backend.id)}
              components={runtimeComponents}
              onStateChange={onConfigState}
              onSelectBackend={selectBackend}
            />
          ) : (
            selectedKey !== "system" &&
            selectedKey !== "memory" &&
            selectedKey !== "integrations" && <p>{ui.configUnavailable}</p>
          )}
        </section>
      </div>
    </Page>
  );
}
