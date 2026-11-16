import { useState } from "react";
import type { components } from "../../api/schema";
import { routeHref } from "../../app/routes";
import { Button, Card, type Status, StatusDot } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { type BackendCheckResult, checkBackend } from "./checkBackend";

type Backend = components["schemas"]["Backend"];

export function BackendCard({
  connection,
  backend,
  onNavigate,
}: {
  connection: ConnectionInfo;
  backend: Backend;
  onNavigate: (backendId: string) => void;
}) {
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<BackendCheckResult | null>(null);
  const [error, setError] = useState("");

  async function check() {
    setChecking(true);
    setResult(null);
    setError("");
    const { result, error } = await checkBackend(connection, backend);
    if (result) setResult(result);
    if (error) setError(error);
    setChecking(false);
  }

  const status: Status = result ? (result.ok ? "ok" : "error") : "unknown";

  return (
    <Card className="backend-card">
      <div className="backend-card-header">
        <div>
          <a
            href={routeHref({ name: "backend", backendId: backend.id })}
            onClick={(event) => {
              event.preventDefault();
              onNavigate(backend.id);
            }}
          >
            {backend.id}
          </a>
          <p className="backend-card-kind">
            {ui.backendKind}: {backend.kind}
          </p>
        </div>
        <Button type="button" onClick={check} disabled={checking}>
          {checking ? ui.checking : ui.check}
        </Button>
      </div>
      <dl className="backend-card-details">
        <dt>{ui.backendModel}</dt>
        <dd>{backend.model ?? ui.backendNodeAbsent}</dd>
        <dt>{ui.backendNode}</dt>
        <dd>{backend.node ?? ui.backendNodeAbsent}</dd>
      </dl>
      {checking || result || error ? (
        <div className="backend-card-status">
          <StatusDot
            status={checking ? "pending" : status}
            label={
              checking
                ? ui.connectionPending
                : result
                  ? result.ok
                    ? ui.checkOk
                    : ui.checkFailed
                  : ui.connectionUnknown
            }
          />
          {result ? (
            <span>{result.detail}</span>
          ) : error ? (
            <span className="text-danger">{error}</span>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
