import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { routeHref } from "../../app/routes";
import { Button, Card } from "../../components/ui";
import { text as ui } from "../../strings";
import { useBackendModelCatalog } from "../backends/useBackendModelCatalog";
import type { ConnectionInfo } from "../connection/Connection";
import { checkBackend } from "./checkBackend";

type Backend = components["schemas"]["Backend"];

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
  const { supported, catalog } = useBackendModelCatalog(
    api,
    connection,
    backend ?? undefined,
  );

  const load = useCallback(async () => {
    setError("");
    try {
      const r = await api.GET("/backends/{backend_id}", {
        params: { path: { backend_id: backendId } },
      });
      if (r.data) setBackend(r.data);
      else setError(ui.backendNotFound);
    } catch (e) {
      if (e instanceof ApiError && e.problem?.code === "backend_not_found") {
        setError(ui.backendNotFound);
      } else {
        setError(ui.backendLoadError);
      }
    }
  }, [api, backendId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function check(backend: Backend) {
    setChecking(true);
    setResult(null);
    setError("");
    const { result, error } = await checkBackend(connection, backend);
    if (result) setResult(result);
    if (error) setError(error);
    setChecking(false);
  }

  if (!backend && !error) {
    return (
      <Page title={ui.backendDetail}>
        <p>{ui.loadingMessages}</p>
      </Page>
    );
  }
  if (error || !backend) {
    return (
      <Page title={ui.backendNotFound}>
        <p role="alert">{error || ui.backendNotFound}</p>
        <p>
          <a href={routeHref({ name: "system" })}>{ui.backToSessions}</a>
        </p>
      </Page>
    );
  }

  return (
    <Page
      title={backend.id}
      focusKey={backendId}
      breadcrumbs={[
        { label: ui.system, href: routeHref({ name: "system" }) },
        { label: backend.id },
      ]}
      actions={
        <Button
          type="button"
          onClick={() => void check(backend)}
          disabled={checking}
        >
          {checking ? ui.checking : ui.check}
        </Button>
      }
    >
      {result && (
        <div className="backend-card-status">
          <span>
            {result.ok ? ui.checkOk : ui.checkFailed}: {result.detail}
          </span>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <Card className="backend-card">
        <h3>{backend.id}</h3>
        <p className="backend-card-kind">
          {ui.backendKind}: {backend.kind}
        </p>
        <dl className="backend-card-details">
          <dt>{ui.backendModel}</dt>
          <dd>{backend.model ?? ui.backendNodeAbsent}</dd>
          <dt>{ui.backendNode}</dt>
          <dd>{backend.node ?? ui.backendNodeAbsent}</dd>
        </dl>
      </Card>
      {supported && (
        <Card className="backend-card">
          <div className="backend-card-heading">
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
    </Page>
  );
}
