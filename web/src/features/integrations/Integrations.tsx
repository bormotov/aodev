import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

type Integration = components["schemas"]["Integration"];

export function IntegrationsEditor({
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
  const integrations = useQuery({
    queryKey: ["integrations", connection.baseUrl],
    queryFn: async () => {
      const result = await api.GET("/integrations");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  return (
    <>
      {integrations.isPending && <p>{ui.loadingIntegrations}</p>}
      {integrations.isError && (
        <p role="alert">
          {ui.integrationsLoadError}{" "}
          <Button size="sm" onClick={() => void integrations.refetch()}>
            {ui.retry}
          </Button>
        </p>
      )}
      {integrations.data?.map((item) => (
        <IntegrationForm
          key={item.id}
          integration={item}
          api={api}
          onSaved={async () => {
            await cache.invalidateQueries({
              queryKey: ["integrations", connection.baseUrl],
            });
          }}
        />
      ))}
    </>
  );
}

export function Integrations({
  connection,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
}) {
  return (
    <Page title={ui.integrations}>
      <IntegrationsEditor
        connection={connection}
        onUnauthorized={onUnauthorized}
      />
    </Page>
  );
}

function IntegrationForm({
  integration,
  api,
  onSaved,
}: {
  integration: Integration;
  api: ReturnType<typeof createApi>;
  onSaved: () => void;
}) {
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
      ...(skillBody !== (integration.skill_body ?? "")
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
      setApiKey("");
      setSaved(true);
      onSaved();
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
      <p className="session-meta">
        {integration.status === "ready"
          ? ui.integrationReady
          : integration.status === "credential_unavailable"
            ? ui.integrationCredentialUnavailable
            : ui.integrationKeyMissing}
      </p>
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
