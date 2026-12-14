import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { Button, Card, RelationshipList } from "../../components/ui";
import { text as ui } from "../../strings";
import { useBackendModelCatalog } from "../backends/useBackendModelCatalog";
import type { ConnectionInfo } from "../connection/Connection";
import { useRelationshipAgents } from "../settings/useRelationshipCollections";
import { checkBackend } from "./checkBackend";

type Backend = components["schemas"]["Backend"];

/**
 * The selected backend's runtime details inside the Backends tab detail
 * pane: the kind attribution, the readiness check and the refreshable
 * available-models catalog. The pane's heading carries the identifier, so
 * this renders no page chrome of its own.
 */
export function BackendDetail({
  connection,
  backendId,
}: {
  connection: ConnectionInfo;
  backendId: string;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, () => {}),
    [connection.baseUrl, connection.token],
  );
  const [backend, setBackend] = useState<Backend | null>(null);
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; detail: string } | null>(
    null,
  );
  const [error, setError] = useState("");
  // Known configuration that is not in the running registry yet: staged
  // backends await a restart and disabled backends await enablement.
  const [notRunning, setNotRunning] = useState(false);
  const { supported, catalog } = useBackendModelCatalog(
    api,
    connection,
    backend ?? undefined,
  );
  const selectingAgents = useRelationshipAgents(
    api,
    connection,
    "backend",
    backendId,
  );

  const load = useCallback(async () => {
    setBackend(null);
    setResult(null);
    setError("");
    setNotRunning(false);
    try {
      const r = await api.GET("/backends/{backend_id}", {
        params: { path: { backend_id: backendId } },
      });
      if (r.data) {
        setBackend(r.data);
      } else if (r.response?.status === 404) {
        setNotRunning(true);
      } else {
        setError(ui.backendLoadError);
      }
    } catch (e) {
      if (e instanceof ApiError && e.problem?.code === "backend_not_found") {
        setNotRunning(true);
      } else {
        setError(ui.backendLoadError);
      }
    }
  }, [api, backendId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function check(target: Backend) {
    setChecking(true);
    setResult(null);
    setError("");
    const { result, error } = await checkBackend(connection, target);
    if (result) setResult(result);
    if (error) setError(error);
    setChecking(false);
  }

  if (!backend && !error && !notRunning) {
    return <p className="muted">{ui.loadingMessages}</p>;
  }
  if (notRunning) {
    return <p className="muted">{ui.backendNotRunning}</p>;
  }
  if (!backend) {
    return <p role="alert">{error}</p>;
  }

  return (
    <>
      <Card className="backend-card">
        <p className="backend-card-kind">
          {ui.backendKind}: {backend.kind}
        </p>
        <dl className="backend-card-details">
          <dt>{ui.backendModel}</dt>
          <dd>{backend.model ?? ui.backendNodeAbsent}</dd>
          <dt>{ui.backendNode}</dt>
          <dd>{backend.node ?? ui.backendNodeAbsent}</dd>
        </dl>
        <div>
          <Button
            type="button"
            onClick={() => void check(backend)}
            disabled={checking}
          >
            {checking ? ui.checking : ui.check}
          </Button>
        </div>
      </Card>
      {result && (
        <div className="backend-card-status">
          <span>
            {result.ok ? ui.checkOk : ui.checkFailed}: {result.detail}
          </span>
        </div>
      )}
      {selectingAgents.isError ? (
        <p role="alert">{ui.relationshipLoadError(ui.backendAgents)}</p>
      ) : (
        <RelationshipList
          heading={ui.backendAgents}
          rows={(selectingAgents.data ?? [])
            .filter((agent) => agent.backend_id === backendId)
            .map((agent) => ({
              id: agent.id,
              label: agent.name,
              status: agent.archived ? ("archived" as const) : undefined,
            }))}
        />
      )}
      {error && <p role="alert">{error}</p>}
      {supported && (
        <Card className="backend-card">
          <div className="backend-card-header">
            <h3>{ui.backendModels}</h3>
            <Button
              type="button"
              onClick={() => void catalog.refetch()}
              disabled={catalog.isFetching}
            >
              {catalog.isFetching ? ui.refreshing : ui.refresh}
            </Button>
          </div>
          {catalog.isPending && <p>{ui.loadingMessages}</p>}
          {catalog.isError && (
            <p role="alert">
              {catalog.data
                ? ui.backendModelsOutOfDate
                : ui.backendModelsLoadError}
            </p>
          )}
          {catalog.data && catalog.data.length === 0 && (
            <p>{ui.backendModelsEmpty}</p>
          )}
          {catalog.data && catalog.data.length > 0 && (
            <ul aria-label={ui.backendModels}>
              {catalog.data.map((model) => (
                <li key={model}>{model}</li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </>
  );
}
