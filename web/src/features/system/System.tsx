import { useCallback, useEffect, useMemo, useState } from "react";
import { createApi, type Info } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { Button, EmptyState, KeyValueList } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BackendCard } from "./BackendCard";

declare const __UI_VERSION__: string;
declare const __BUILD_TIME__: string | undefined;
declare const __COMMIT__: string | undefined;

export function System({ connection }: { connection: ConnectionInfo }) {
  // Memoize the client so `load` stays stable; otherwise the effect below
  // re-runs every render and the page never settles out of its refreshing state.
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, () => {}),
    [connection.baseUrl, connection.token],
  );
  const [info, setInfo] = useState<Info | null>(null);
  const [backends, setBackends] = useState<
    readonly components["schemas"]["Backend"][]
  >([]);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setRefreshing(true);
    setError("");
    try {
      const [infoResult, backendsResult] = await Promise.all([
        api.GET("/info"),
        api.GET("/backends"),
      ]);
      if (infoResult.data) setInfo(infoResult.data);
      if (backendsResult.data) setBackends(backendsResult.data.backends ?? []);
    } catch {
      setError(ui.infoLoadError);
    } finally {
      setRefreshing(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const tokenInUse = connection.token ? "yes" : "no";

  return (
    <Page
      title={ui.systemTitle}
      actions={
        <Button type="button" onClick={() => void load()} disabled={refreshing}>
          {refreshing ? ui.refreshing : ui.refresh}
        </Button>
      }
    >
      {error && <p role="alert">{error}</p>}
      <div className="system-page">
        <section className="system-section">
          <h2>{ui.systemSnapshot}</h2>
          <KeyValueList
            items={[
              {
                label: ui.implementation,
                value: info?.implementation ?? ui.notAvailable,
              },
              { label: ui.version, value: info?.version ?? ui.notAvailable },
              {
                label: ui.capabilities,
                value: info?.capabilities?.join(", ") ?? ui.notAvailable,
              },
              { label: ui.uiVersion, value: __UI_VERSION__ },
              { label: ui.buildTime, value: __BUILD_TIME__ ?? ui.notAvailable },
              { label: ui.commit, value: __COMMIT__ ?? ui.notAvailable },
            ]}
          />
        </section>
        <section className="system-section">
          <h2>{ui.backends}</h2>
          {backends.length === 0 && (
            <EmptyState title={ui.noSessions} headingLevel={3} />
          )}
          <div className="system-backends">
            {backends.map((backend) => (
              <BackendCard
                key={backend.id}
                connection={connection}
                backend={backend}
                onNavigate={(id) => {
                  window.location.hash = `#/system/backends/${encodeURIComponent(id)}`;
                }}
              />
            ))}
          </div>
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
      </div>
    </Page>
  );
}
