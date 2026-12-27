import { useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Save } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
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
  RelationshipList,
  type Status,
  StatusDot,
} from "../../components/ui";
import { orderCatalog } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useRelationshipAgents } from "../settings/useRelationshipCollections";
import { BackendsLayout } from "../system/BackendsLayout";
import {
  type McpIntegration,
  McpIntegrationForm,
  mcpStatusText,
  mcpStatusTone,
} from "./McpIntegration";

type Integration = components["schemas"]["Integration"];

const INTEGRATION_LIST_WIDTH_KEY = "aodev.integrationListWidth";

function statusText(status: Integration["status"]): string {
  if (status === "ready") return ui.integrationReady;
  if (status === "credential_unavailable")
    return ui.integrationCredentialUnavailable;
  return ui.integrationKeyMissing;
}

function statusTone(status: Integration["status"]): Status {
  if (status === "ready") return "ok";
  if (status === "credential_unavailable") return "error";
  return "pending";
}

export function IntegrationsEditor({
  connection,
  onUnauthorized,
  selectedId,
  onSelect,
  onClearSelection,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  selectedId?: string;
  onSelect: (integrationId: string) => void;
  onClearSelection?: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const mcpSupported = connection.capabilities.includes("mcp-integrations");
  const integrations = useQuery({
    queryKey: ["integrations", connection.baseUrl],
    queryFn: async () => {
      const result = await api.GET("/integrations");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const mcpIntegrations = useQuery({
    queryKey: ["mcp-integrations", connection.baseUrl],
    enabled: mcpSupported,
    queryFn: async () => {
      const result = await api.GET("/mcp-integrations");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const [creating, setCreating] = useState(false);
  const [deletedSelection, setDeletedSelection] = useState<string>();
  useEffect(() => {
    if (selectedId !== undefined) setCreating(false);
  }, [selectedId]);
  const effectiveSelectedId =
    selectedId === deletedSelection ? undefined : selectedId;
  const nativeCatalog = integrations.data ?? [];
  const mcpCatalog = mcpSupported ? (mcpIntegrations.data ?? []) : [];
  const selectedNative = effectiveSelectedId
    ? nativeCatalog.find((item) => item.id === effectiveSelectedId)
    : undefined;
  const selectedMcp = effectiveSelectedId
    ? mcpCatalog.find((item) => item.id === effectiveSelectedId)
    : undefined;

  const reconcile = (updated: Integration) => {
    cache.setQueryData<Integration[]>(
      ["integrations", connection.baseUrl],
      (current) =>
        current
          ? current.map((item) => (item.id === updated.id ? updated : item))
          : current,
    );
    void cache.invalidateQueries({
      queryKey: ["integrations", connection.baseUrl],
    });
  };

  const reconcileMcp = (updated: McpIntegration, created = false) => {
    cache.setQueryData<McpIntegration[]>(
      ["mcp-integrations", connection.baseUrl],
      (current) => {
        if (!current) return created ? [updated] : current;
        return created
          ? [...current.filter((item) => item.id !== updated.id), updated]
          : current.map((item) => (item.id === updated.id ? updated : item));
      },
    );
    void cache.invalidateQueries({
      queryKey: ["mcp-integrations", connection.baseUrl],
    });
  };

  const deletedMcp = (integrationId: string) => {
    cache.setQueryData<McpIntegration[]>(
      ["mcp-integrations", connection.baseUrl],
      (current) =>
        current ? current.filter((item) => item.id !== integrationId) : current,
    );
    void cache.invalidateQueries({
      queryKey: ["mcp-integrations", connection.baseUrl],
    });
    setCreating(false);
    setDeletedSelection(integrationId);
    onClearSelection?.();
  };

  const detail = (() => {
    if (creating && mcpSupported) {
      return (
        <McpIntegrationForm
          key="new-mcp-connection"
          integration={null}
          api={api}
          connection={connection}
          onSaved={(updated, created) => {
            reconcileMcp(updated, created);
            setCreating(false);
            onSelect(updated.id);
          }}
          onDeleted={deletedMcp}
          onCancelCreate={() => setCreating(false)}
        />
      );
    }
    if (selectedNative) {
      return (
        <IntegrationForm
          key={selectedNative.id}
          integration={selectedNative}
          api={api}
          onSaved={reconcile}
          connection={connection}
        />
      );
    }
    if (selectedMcp) {
      return (
        <McpIntegrationForm
          key={selectedMcp.id}
          integration={selectedMcp}
          api={api}
          connection={connection}
          onSaved={(updated) => reconcileMcp(updated)}
          onDeleted={deletedMcp}
        />
      );
    }
    if (effectiveSelectedId !== undefined) {
      if (integrations.isPending || (mcpSupported && mcpIntegrations.isPending))
        return <p>{ui.loadingIntegrations}</p>;
      if (integrations.isError)
        return (
          <p role="alert">
            {ui.integrationsLoadError}{" "}
            <Button size="sm" onClick={() => void integrations.refetch()}>
              {ui.retry}
            </Button>
          </p>
        );
      if (mcpSupported && mcpIntegrations.isError)
        return (
          <p role="alert">
            {ui.mcpIntegrationsLoadError}{" "}
            <Button size="sm" onClick={() => void mcpIntegrations.refetch()}>
              {ui.retry}
            </Button>
          </p>
        );
      return (
        <EmptyState
          title={ui.integrationNotFound}
          description={ui.integrationNotInList}
          headingLevel={3}
        />
      );
    }
    if (integrations.isPending) return <p>{ui.loadingIntegrations}</p>;
    if (mcpSupported && mcpIntegrations.isPending)
      return <p>{ui.loadingMcpIntegrations}</p>;
    if (!mcpSupported) {
      if (integrations.isError) return null;
      if (nativeCatalog.length === 0)
        return <EmptyState title={ui.noIntegrations} headingLevel={3} />;
      return (
        <EmptyState title={ui.integrationsSelectPrompt} headingLevel={3} />
      );
    }
    if (nativeCatalog.length === 0 && mcpCatalog.length === 0) {
      if (integrations.isError || mcpIntegrations.isError) return null;
      return <EmptyState title={ui.noIntegrations} headingLevel={3} />;
    }
    return <EmptyState title={ui.integrationsSelectPrompt} headingLevel={3} />;
  })();

  return (
    <BackendsLayout
      storageKey={INTEGRATION_LIST_WIDTH_KEY}
      resizeLabel={ui.resizeIntegrationList}
      list={
        <IntegrationList
          nativeEntries={nativeCatalog}
          mcpEntries={mcpCatalog}
          mcpSupported={mcpSupported}
          selectedId={creating ? undefined : effectiveSelectedId}
          onSelect={(integrationId) => {
            setCreating(false);
            setDeletedSelection(undefined);
            onSelect(integrationId);
          }}
          onCreate={() => {
            setCreating(true);
          }}
          nativeLoading={integrations.isPending}
          nativeFailed={integrations.isError}
          onRetryNative={() => void integrations.refetch()}
          mcpLoading={mcpSupported && mcpIntegrations.isPending}
          mcpFailed={mcpSupported && mcpIntegrations.isError}
          onRetryMcp={() => void mcpIntegrations.refetch()}
        />
      }
    >
      <div className="backend-detail-pane">{detail}</div>
    </BackendsLayout>
  );
}

function IntegrationList({
  nativeEntries,
  mcpEntries,
  mcpSupported,
  selectedId,
  onSelect,
  onCreate,
  nativeLoading,
  nativeFailed,
  onRetryNative,
  mcpLoading,
  mcpFailed,
  onRetryMcp,
}: {
  nativeEntries: readonly Integration[];
  mcpEntries: readonly McpIntegration[];
  mcpSupported: boolean;
  selectedId: string | undefined;
  onSelect: (integrationId: string) => void;
  onCreate: () => void;
  nativeLoading: boolean;
  nativeFailed: boolean;
  onRetryNative: () => void;
  mcpLoading: boolean;
  mcpFailed: boolean;
  onRetryMcp: () => void;
}) {
  const [filter, setFilter] = useState("");
  const query = filter.trim().toLowerCase();
  const nativeVisible = query
    ? nativeEntries.filter(
        (entry) =>
          entry.id.toLowerCase().includes(query) ||
          entry.name.toLowerCase().includes(query),
      )
    : nativeEntries;
  const mcpVisible = query
    ? mcpEntries.filter(
        (entry) =>
          entry.id.toLowerCase().includes(query) ||
          entry.name.toLowerCase().includes(query),
      )
    : mcpEntries;

  function row(entry: Integration | McpIntegration, mcp: boolean) {
    const status = mcp
      ? mcpStatusText((entry as McpIntegration).status)
      : statusText((entry as Integration).status);
    const tone = mcp
      ? mcpStatusTone((entry as McpIntegration).status)
      : statusTone((entry as Integration).status);
    return (
      <li key={entry.id} className="backend-list-item">
        <a
          className="backend-list-link"
          href={routeHref({ name: "integration", integrationId: entry.id })}
          aria-current={entry.id === selectedId ? "true" : undefined}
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
            <StatusDot status={tone} label={status} />
            <span className="backend-list-name">{entry.name}</span>
          </span>
          <span className="integration-list-status">{status}</span>
        </a>
      </li>
    );
  }

  function group({
    key,
    heading,
    entries,
    visible,
    mcp,
    loading,
    failed,
    onRetry,
    emptyText,
    loadingText,
    errorText,
  }: {
    key: string;
    heading: string;
    entries: readonly Integration[] | readonly McpIntegration[];
    visible: readonly Integration[] | readonly McpIntegration[];
    mcp: boolean;
    loading: boolean;
    failed: boolean;
    onRetry: () => void;
    emptyText: string;
    loadingText: string;
    errorText: string;
  }) {
    const headingId = `${key}-integrations-heading`;
    return (
      <section
        className="skill-nav-group"
        key={key}
        aria-labelledby={headingId}
      >
        <h2 id={headingId}>{heading}</h2>
        {loading ? (
          <p className="muted">{loadingText}</p>
        ) : failed ? (
          <p role="alert">
            {errorText}{" "}
            <Button size="sm" onClick={onRetry}>
              {ui.retry}
            </Button>
          </p>
        ) : entries.length === 0 ? (
          <p className="muted">{emptyText}</p>
        ) : visible.length === 0 ? (
          <p className="muted">{ui.integrationsFilterEmpty}</p>
        ) : (
          <ul className="backend-list" aria-label={heading}>
            {orderCatalog<Integration | McpIntegration>(visible).map((entry) =>
              row(entry, mcp),
            )}
          </ul>
        )}
      </section>
    );
  }

  return (
    <div className="backend-list-pane">
      {mcpSupported && (
        <div className="backend-list-add">
          <Button variant="primary" onClick={onCreate}>
            {ui.addMcpIntegration}
          </Button>
        </div>
      )}
      <label className="backend-list-filter">
        <span>{ui.filterIntegrations}</span>
        <input
          type="search"
          size={1}
          value={filter}
          onChange={(event) => setFilter(event.currentTarget.value)}
        />
      </label>
      {mcpSupported ? (
        <>
          {group({
            key: "native",
            heading: ui.nativeIntegrations,
            entries: nativeEntries,
            visible: nativeVisible,
            mcp: false,
            loading: nativeLoading,
            failed: nativeFailed,
            onRetry: onRetryNative,
            emptyText: ui.noIntegrations,
            loadingText: ui.loadingIntegrations,
            errorText: ui.integrationsLoadError,
          })}
          {group({
            key: "mcp",
            heading: ui.mcpIntegrations,
            entries: mcpEntries,
            visible: mcpVisible,
            mcp: true,
            loading: mcpLoading,
            failed: mcpFailed,
            onRetry: onRetryMcp,
            emptyText: ui.noMcpIntegrations,
            loadingText: ui.loadingMcpIntegrations,
            errorText: ui.mcpIntegrationsLoadError,
          })}
        </>
      ) : nativeLoading ? (
        <p className="muted">{ui.loadingIntegrations}</p>
      ) : nativeFailed ? (
        <p role="alert">
          {ui.integrationsLoadError}{" "}
          <Button size="sm" onClick={onRetryNative}>
            {ui.retry}
          </Button>
        </p>
      ) : nativeEntries.length === 0 ? (
        <p className="muted">{ui.noIntegrations}</p>
      ) : nativeVisible.length === 0 ? (
        <p className="muted">{ui.integrationsFilterEmpty}</p>
      ) : (
        <ul className="backend-list" aria-label={ui.integrationsListHeading}>
          {orderCatalog(nativeVisible).map((entry) => row(entry, false))}
        </ul>
      )}
    </div>
  );
}

export function Integrations({
  connection,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
}) {
  const [selectedId, setSelectedId] = useState<string>();
  return (
    <Page title={ui.integrations}>
      <IntegrationsEditor
        connection={connection}
        onUnauthorized={onUnauthorized}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onClearSelection={() => setSelectedId(undefined)}
      />
    </Page>
  );
}

function IntegrationForm({
  integration,
  api,
  onSaved,
  connection,
}: {
  integration: Integration;
  api: ReturnType<typeof createApi>;
  onSaved: (updated: Integration) => void;
  connection: ConnectionInfo;
}) {
  const selectingAgents = useRelationshipAgents(
    api,
    connection,
    "integration",
    integration.id,
  );
  const [baseline, setBaseline] = useState({
    endpoint: integration.endpoint,
    skillBody: integration.skill_body ?? "",
  });
  const [endpoint, setEndpoint] = useState(integration.endpoint);
  const [skillBody, setSkillBody] = useState(integration.skill_body ?? "");
  const [apiKey, setApiKey] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [clearKeyOpen, setClearKeyOpen] = useState(false);
  const saveButton = useRef<HTMLButtonElement>(null);

  async function save(clearKey = false) {
    if (saving) return;
    setSaving(true);
    setProblem(undefined);
    setError("");
    setSaved(false);
    const body: components["schemas"]["IntegrationPatch"] = {
      endpoint: endpoint.trim(),
      ...(skillBody !== baseline.skillBody
        ? { skill_body: skillBody || null }
        : {}),
      ...(apiKey ? { api_key: apiKey } : {}),
      ...(clearKey ? { api_key: null } : {}),
    };
    try {
      const result = await api.PATCH("/integrations/{integration_id}", {
        params: { path: { integration_id: integration.id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      const updated = result.data;
      const nextSkillBody = updated.skill_body ?? "";
      setApiKey("");
      setEndpoint(updated.endpoint);
      setSkillBody(nextSkillBody);
      setBaseline({ endpoint: updated.endpoint, skillBody: nextSkillBody });
      setSaved(true);
      if (clearKey) setClearKeyOpen(false);
      onSaved(updated);
    } catch (cause) {
      if (cause instanceof ApiError && cause.problem) setProblem(cause.problem);
      else
        setError(
          cause instanceof Error ? cause.message : ui.integrationSaveError,
        );
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="settings-section integration-settings">
      <h2>{integration.name}</h2>
      {selectingAgents.isError ? (
        <p role="alert">{ui.relationshipLoadError(ui.integrationAgents)}</p>
      ) : (
        <RelationshipList
          heading={ui.integrationAgents}
          rows={(selectingAgents.data ?? [])
            .filter((agent) => agent.integration_ids?.includes(integration.id))
            .map((agent) => ({
              id: agent.id,
              label: agent.name,
              status: agent.archived ? ("archived" as const) : undefined,
            }))}
        />
      )}
      <p className="session-meta">{statusText(integration.status)}</p>
      {!clearKeyOpen && error && <p role="alert">{error}</p>}
      {!clearKeyOpen && problem && <ProblemNotice problem={problem} />}
      {saved && <output>{ui.integrationSaved}</output>}
      <label>
        {ui.integrationEndpoint}
        <input
          value={endpoint}
          onChange={(event) => setEndpoint(event.target.value)}
          type="url"
          required
        />
      </label>
      <label>
        {ui.integrationSkill}
        <textarea
          rows={12}
          value={skillBody}
          onChange={(event) => setSkillBody(event.target.value)}
        />
      </label>
      <label>
        {ui.integrationApiKey}
        <input
          type="password"
          autoComplete="new-password"
          value={apiKey}
          onChange={(event) => setApiKey(event.target.value)}
          placeholder={
            integration.has_api_key
              ? ui.integrationKeyStored
              : ui.integrationKeyMissing
          }
        />
      </label>
      <FormActions>
        <ActionButton
          ref={saveButton}
          icon={<Save size={16} />}
          variant="primary"
          disabled={saving}
          onClick={() => void save()}
        >
          {apiKey ? ui.integrationSaveKey : ui.integrationSave}
        </ActionButton>
        <ConfirmDialog
          trigger={
            integration.has_api_key ? (
              <ActionButton
                icon={<KeyRound size={16} />}
                variant="danger"
                disabled={saving}
              >
                {ui.integrationClearKey}
              </ActionButton>
            ) : undefined
          }
          open={clearKeyOpen}
          onOpenChange={(open) => {
            setClearKeyOpen(open);
            if (open) {
              setError("");
              setProblem(undefined);
            }
          }}
          onCloseAutoFocus={(event) => {
            if (!integration.has_api_key) {
              event.preventDefault();
              saveButton.current?.focus();
            }
          }}
          title={ui.integrationClearKey}
          description={ui.integrationClearKeyDescription(integration.name)}
          error={problem ? problem.detail || problem.title : error}
          busy={saving}
          closeOnConfirm={false}
          cancelLabel={ui.cancel}
          confirmLabel={ui.integrationClearKey}
          onConfirm={() => void save(true)}
        />
      </FormActions>
    </section>
  );
}
