import { useState } from "react";
import type { components } from "../../api/schema";
import { routeHref } from "../../app/routes";
import { Button, type Status, StatusDot } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { type BackendCheckResult, checkBackend } from "./checkBackend";

type Backend = components["schemas"]["Backend"];

export function BackendRow({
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
    <li className="backend-row">
      <span className="backend-row-main">
        <a
          className="backend-row-id"
          href={routeHref({ name: "backend", backendId: backend.id })}
          onClick={(event) => {
            event.preventDefault();
            onNavigate(backend.id);
          }}
        >
          {backend.id}
        </a>
        <span className="backend-row-meta">
          <span>
            {ui.backendKind}: {backend.kind}
          </span>
          <span>
            {ui.backendModel}: {backend.model ?? ui.backendNodeAbsent}
          </span>
          <span>
            {ui.backendNode}: {backend.node ?? ui.backendNodeAbsent}
          </span>
        </span>
      </span>
      <span className="backend-row-actions">
        {(checking || result || error) && (
          <span className="backend-row-status">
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
          </span>
        )}
        <Button type="button" onClick={check} disabled={checking}>
          {checking ? ui.checking : ui.check}
        </Button>
      </span>
    </li>
  );
}
