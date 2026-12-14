import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { routeHref } from "../../app/routes";
import { ProblemNotice } from "../../components/ProblemNotice";
import {
  Button,
  EmptyState,
  RelationshipList,
  type Status,
  StatusDot,
} from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useRelationshipAgents } from "../settings/useRelationshipCollections";
import { BackendsLayout } from "../system/BackendsLayout";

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
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  selectedId?: string;
  onSelect: (integrationId: string) => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const integrations = useQuery({
    queryKey: ["integrations", connection.baseUrl],
    queryFn: async () => {
      const result = await api.GET("/integrations");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const catalog = integrations.data ?? [];
  const selected = selectedId
    ? catalog.find((item) => item.id === selectedId)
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

  const detail = (() => {
    if (integrations.isPending) return <p>{ui.loadingIntegrations}</p>;
    if (integrations.isError) return null;
    if (catalog.length === 0)
      return <EmptyState title={ui.noIntegrations} headingLevel={3} />;
    if (selectedId === undefined)
      return (
        <EmptyState title={ui.integrationsSelectPrompt} headingLevel={3} />
      );
    if (!selected)
      return (
        <EmptyState
          title={ui.integrationNotFound}
          description={ui.integrationNotInList}
          headingLevel={3}
        />
      );
    return (
      <IntegrationForm
        key={selected.id}
        integration={selected}
        api={api}
        onSaved={reconcile}
        connection={connection}
      />
    );
  })();

  return (
    <BackendsLayout
      storageKey={INTEGRATION_LIST_WIDTH_KEY}
      resizeLabel={ui.resizeIntegrationList}
      list={
        <IntegrationList
          entries={catalog}
          selectedId={selectedId}
          onSelect={onSelect}
          loading={integrations.isPending}
          failed={integrations.isError}
          onRetry={() => void integrations.refetch()}
        />
      }
    >
      <div className="backend-detail-pane">{detail}</div>
    </BackendsLayout>
  );
}

function IntegrationList({
  entries,
  selectedId,
  onSelect,
  loading,
  failed,
  onRetry,
}: {
  entries: readonly Integration[];
  selectedId: string | undefined;
  onSelect: (integrationId: string) => void;
  loading: boolean;
  failed: boolean;
  onRetry: () => void;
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
      <label className="backend-list-filter">
        <span>{ui.filterIntegrations}</span>
        <input
          type="search"
          size={1}
          value={filter}
          onChange={(event) => setFilter(event.currentTarget.value)}
        />
      </label>
      {loading ? (
        <p className="muted">{ui.loadingIntegrations}</p>
      ) : failed ? (
        <p role="alert">
          {ui.integrationsLoadError}{" "}
          <Button size="sm" onClick={onRetry}>
            {ui.retry}
          </Button>
        </p>
      ) : entries.length === 0 ? (
        <p className="muted">{ui.noIntegrations}</p>
      ) : visible.length === 0 ? (
        <p className="muted">{ui.integrationsFilterEmpty}</p>
      ) : (
        <ul className="backend-list" aria-label={ui.integrationsListHeading}>
          {visible.map((entry) => (
            <li key={entry.id} className="backend-list-item">
              <a
                className="backend-list-link"
                href={routeHref({
                  name: "integration",
                  integrationId: entry.id,
                })}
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
                  <StatusDot
                    status={statusTone(entry.status)}
                    label={statusText(entry.status)}
                  />
                  <span className="backend-list-name">{entry.name}</span>
                  <span className="backend-list-id muted">{entry.id}</span>
                </span>
                <span className="integration-list-status">
                  {statusText(entry.status)}
                </span>
              </a>
            </li>
          ))}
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
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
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
      <div className="page-actions">
        <Button variant="primary" disabled={saving} onClick={() => void save()}>
          {apiKey ? ui.integrationSaveKey : ui.integrationSave}
        </Button>
        {integration.has_api_key && (
          <Button disabled={saving} onClick={() => void save(true)}>
            {ui.integrationClearKey}
          </Button>
        )}
      </div>
    </section>
  );
}
