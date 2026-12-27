import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, Trash2, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { ApiError, type createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import {
  ActionButton,
  FormActions,
  InlineActions,
} from "../../components/actions";
import { ConfirmDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, RelationshipList, type Status } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useRelationshipAgents } from "../settings/useRelationshipCollections";

export type McpIntegration = components["schemas"]["McpIntegration"];
export type McpTool = components["schemas"]["McpTool"];
type McpToolCatalog = components["schemas"]["McpToolCatalog"];
type McpIntegrationCreate = components["schemas"]["McpIntegrationCreate"];
type McpIntegrationPatch = components["schemas"]["McpIntegrationPatch"];
type McpStdioWrite = components["schemas"]["McpStdioWrite"];
type McpHttpWrite = components["schemas"]["McpHttpWrite"];
type AuthMode = McpHttpWrite["auth_mode"];
type TransportType = McpIntegration["transport"]["type"];

export function mcpStatusText(status: McpIntegration["status"]): string {
  if (status === "ready") return ui.integrationReady;
  if (status === "authorization_required") return ui.mcpAuthorizationRequired;
  if (status === "unavailable") return ui.integrationUnavailable;
  return ui.mcpUntested;
}

export function mcpStatusTone(status: McpIntegration["status"]): Status {
  if (status === "ready") return "ok";
  if (status === "unavailable") return "error";
  return "pending";
}

function mcpAuthorizationText(status: string): string {
  if (status === "authorized") return ui.mcpAuthorized;
  if (status === "expired") return ui.mcpAuthorizationExpired;
  if (status === "unauthorized") return ui.mcpUnauthorized;
  return ui.mcpNotRequired;
}

function parseProblem(
  cause: unknown,
  fallback: string,
): {
  problem?: Problem;
  error: string;
} {
  if (cause instanceof ApiError && cause.problem)
    return { problem: cause.problem, error: "" };
  return {
    error: cause instanceof Error ? cause.message : fallback,
  };
}

function initialTransportState(integration: McpIntegration | null) {
  const transport = integration?.transport;
  if (transport?.type === "stdio") {
    return {
      transportType: "stdio" as TransportType,
      command: transport.command,
      argsText: transport.args.join("\n"),
      environmentNames: transport.environment_names,
      url: "",
      authMode: "anonymous" as AuthMode,
      headerName: "",
    };
  }
  if (transport?.type === "streamable_http") {
    return {
      transportType: "streamable_http" as TransportType,
      command: "",
      argsText: "",
      environmentNames: [] as string[],
      url: transport.url,
      authMode: transport.auth_mode,
      headerName: transport.header_name ?? "",
    };
  }
  return {
    transportType: "stdio" as TransportType,
    command: "",
    argsText: "",
    environmentNames: [] as string[],
    url: "",
    authMode: "anonymous" as AuthMode,
    headerName: "",
  };
}

export function McpIntegrationForm({
  integration,
  api,
  connection,
  onSaved,
  onDeleted,
  onCancelCreate,
}: {
  integration: McpIntegration | null;
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  onSaved: (updated: McpIntegration, created?: boolean) => void;
  onDeleted: (id: string) => void;
  onCancelCreate?: () => void;
}) {
  const cache = useQueryClient();
  const initial = initialTransportState(integration);
  const selectingAgents = useRelationshipAgents(
    api,
    connection,
    "integration",
    integration?.id,
  );
  const [current, setCurrent] = useState(integration);
  const [name, setName] = useState(integration?.name ?? "");
  const [idleTimeout, setIdleTimeout] = useState(
    String(integration?.idle_timeout_seconds ?? 900),
  );
  const [callTimeout, setCallTimeout] = useState(
    String(integration?.call_timeout_seconds ?? 330),
  );
  const callTimeoutHintId = useId();
  const [transportType, setTransportType] = useState<TransportType>(
    initial.transportType,
  );
  const [command, setCommand] = useState(initial.command);
  const [argsText, setArgsText] = useState(initial.argsText);
  const [envNames, setEnvNames] = useState(initial.environmentNames);
  const [envValues, setEnvValues] = useState<Record<string, string>>({});
  const [removedEnv, setRemovedEnv] = useState<Set<string>>(new Set());
  const [newEnv, setNewEnv] = useState<
    { id: number; key: string; value: string }[]
  >([]);
  const nextEnvId = useRef(0);
  const [url, setUrl] = useState(initial.url);
  const [authMode, setAuthMode] = useState<AuthMode>(initial.authMode);
  const [headerName, setHeaderName] = useState(initial.headerName);
  const [secret, setSecret] = useState("");
  const [clearSecret, setClearSecret] = useState(false);
  const [skillBody, setSkillBody] = useState(integration?.skill_body ?? "");
  const [skillBaseline, setSkillBaseline] = useState(
    integration?.skill_body ?? "",
  );
  const [problem, setProblem] = useState<Problem>();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [saving, setSaving] = useState(false);
  const [actionBusy, setActionBusy] = useState<"test" | "refresh">();
  const [authorizationPending, setAuthorizationPending] = useState(false);
  const [authorizationUrl, setAuthorizationUrl] = useState<string>();
  const [authorizationExpiresAt, setAuthorizationExpiresAt] =
    useState<string>();
  const [authorizationBusy, setAuthorizationBusy] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  useEffect(() => {
    setCurrent(integration);
  }, [integration]);

  const isEditing = integration !== null;
  const currentTransport = current?.transport;
  const hasStoredSecret =
    currentTransport?.type === "streamable_http" && currentTransport.has_secret;
  const storedEnvironmentNames =
    currentTransport?.type === "stdio"
      ? currentTransport.environment_names
      : [];
  const currentAuthorizationStatus =
    currentTransport?.type === "streamable_http"
      ? currentTransport.authorization_status
      : "not_required";
  const oauthSaved =
    isEditing &&
    currentTransport?.type === "streamable_http" &&
    currentTransport.auth_mode === "oauth";

  const tools = useQuery({
    queryKey: ["mcp-tools", connection.baseUrl, integration?.id],
    enabled: isEditing && !!integration,
    queryFn: async (): Promise<McpToolCatalog> => {
      const result = await api.GET("/mcp-integrations/{integration_id}/tools", {
        params: { path: { integration_id: integration?.id ?? "" } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const [toolFilter, setToolFilter] = useState("");
  const toolQuery = toolFilter.trim().toLocaleLowerCase();
  const visibleTools = (tools.data?.items ?? []).filter((tool) => {
    if (!toolQuery) return true;
    return (
      tool.name.toLocaleLowerCase().includes(toolQuery) ||
      (tool.description ?? "").toLocaleLowerCase().includes(toolQuery) ||
      JSON.stringify(tool.input_schema).toLocaleLowerCase().includes(toolQuery)
    );
  });

  function clearFeedback() {
    setProblem(undefined);
    setError("");
    setSaved("");
  }

  function applySaved(updated: McpIntegration, created = false) {
    setCurrent(updated);
    setName(updated.name);
    setIdleTimeout(String(updated.idle_timeout_seconds));
    setCallTimeout(String(updated.call_timeout_seconds ?? 330));
    setSkillBody(updated.skill_body ?? "");
    setSkillBaseline(updated.skill_body ?? "");
    setSecret("");
    setClearSecret(false);
    if (updated.transport.type === "stdio") {
      setTransportType("stdio");
      setCommand(updated.transport.command);
      setArgsText(updated.transport.args.join("\n"));
      setEnvNames(updated.transport.environment_names);
      setEnvValues({});
      setRemovedEnv(new Set());
      setNewEnv([]);
    } else {
      setTransportType("streamable_http");
      setUrl(updated.transport.url);
      setAuthMode(updated.transport.auth_mode);
      setHeaderName(updated.transport.header_name ?? "");
      setAuthorizationPending(false);
      setAuthorizationUrl(undefined);
      setAuthorizationExpiresAt(undefined);
    }
    onSaved(updated, created);
  }

  function syncSavedView(updated: McpIntegration) {
    setCurrent(updated);
    onSaved(updated);
  }

  function addEnvironmentRow() {
    nextEnvId.current += 1;
    setNewEnv((current) => [
      ...current,
      { id: nextEnvId.current, key: "", value: "" },
    ]);
  }

  function buildTransport(): McpStdioWrite | McpHttpWrite | null {
    if (transportType === "stdio") {
      const trimmedCommand = command.trim();
      if (!trimmedCommand) {
        setError(ui.mcpCommandRequired);
        return null;
      }
      const args = argsText
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      const environment: Record<string, string | null> = {};
      for (const key of envNames) {
        if (removedEnv.has(key)) environment[key] = null;
        else if (envValues[key]) environment[key] = envValues[key];
      }
      for (const row of newEnv) {
        const key = row.key.trim();
        if (key) environment[key] = row.value;
      }
      return {
        type: "stdio",
        command: trimmedCommand,
        args,
        ...(Object.keys(environment).length ? { environment } : {}),
      };
    }
    const trimmedUrl = url.trim();
    if (!trimmedUrl) {
      setError(ui.mcpUrlRequired);
      return null;
    }
    if (authMode === "api_key" && !headerName.trim()) {
      setError(ui.mcpHeaderRequired);
      return null;
    }
    const secretChange =
      secret !== "" ? secret : clearSecret ? null : undefined;
    return {
      type: "streamable_http",
      url: trimmedUrl,
      auth_mode: authMode,
      ...(authMode === "api_key" ? { header_name: headerName.trim() } : {}),
      ...(secretChange !== undefined ? { secret: secretChange } : {}),
    };
  }

  async function save() {
    if (saving) return;
    clearFeedback();
    if (!name.trim()) {
      setError(ui.mcpNameRequired);
      return;
    }
    const idle = Number(idleTimeout);
    if (!Number.isInteger(idle) || idle < 1 || idle > 86400) {
      setError(ui.mcpInvalidIdle);
      return;
    }
    const call = Number(callTimeout);
    if (!Number.isInteger(call) || call < 1 || call > 86400) {
      setError(ui.mcpInvalidCallTimeout);
      return;
    }
    const transport = buildTransport();
    if (!transport) return;
    setSaving(true);
    try {
      if (!integration) {
        const body: McpIntegrationCreate = {
          name: name.trim(),
          idle_timeout_seconds: idle,
          call_timeout_seconds: call,
          transport,
          ...(skillBody ? { skill_body: skillBody } : {}),
        };
        const result = await api.POST("/mcp-integrations", { body });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        applySaved(result.data, true);
      } else {
        const body: McpIntegrationPatch = {
          name: name.trim(),
          idle_timeout_seconds: idle,
          call_timeout_seconds: call,
          transport,
          ...(skillBody !== skillBaseline
            ? { skill_body: skillBody || null }
            : {}),
        };
        const result = await api.PATCH("/mcp-integrations/{integration_id}", {
          params: { path: { integration_id: integration.id } },
          headers: { "Content-Type": "application/merge-patch+json" },
          body,
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        applySaved(result.data);
      }
      setSaved(ui.mcpSaved);
    } catch (cause) {
      const parsed = parseProblem(cause, ui.mcpSaveError);
      setProblem(parsed.problem);
      setError(parsed.error);
    } finally {
      setSaving(false);
    }
  }

  async function runAction(kind: "test" | "refresh") {
    if (!integration || actionBusy) return;
    clearFeedback();
    setActionBusy(kind);
    try {
      const result =
        kind === "test"
          ? await api.POST("/mcp-integrations/{integration_id}/test", {
              params: { path: { integration_id: integration.id } },
            })
          : await api.POST("/mcp-integrations/{integration_id}/refresh", {
              params: { path: { integration_id: integration.id } },
            });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      syncSavedView(result.data);
      setSaved(kind === "test" ? ui.mcpTestSucceeded : ui.mcpRefreshSucceeded);
      await cache.invalidateQueries({
        queryKey: ["mcp-tools", connection.baseUrl, integration.id],
      });
    } catch (cause) {
      const parsed = parseProblem(cause, ui.mcpActionError);
      setProblem(parsed.problem);
      setError(parsed.error);
    } finally {
      setActionBusy(undefined);
    }
  }

  async function startAuthorization() {
    if (!integration || authorizationBusy) return;
    clearFeedback();
    setAuthorizationBusy(true);
    try {
      const result = await api.POST(
        "/mcp-integrations/{integration_id}/authorization",
        { params: { path: { integration_id: integration.id } } },
      );
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setAuthorizationUrl(result.data.authorization_url);
      setAuthorizationExpiresAt(result.data.expires_at);
      setAuthorizationPending(true);
      try {
        window.open(result.data.authorization_url, "_blank", "noopener");
      } catch {
        // The visible link remains available if a popup is unavailable.
      }
    } catch (cause) {
      const parsed = parseProblem(cause, ui.mcpAuthStartError);
      setProblem(parsed.problem);
      setError(parsed.error);
    } finally {
      setAuthorizationBusy(false);
    }
  }

  async function checkAuthorization(reportIncomplete = true) {
    if (!integration || authorizationBusy) return;
    setAuthorizationBusy(true);
    try {
      const result = await api.GET("/mcp-integrations/{integration_id}", {
        params: { path: { integration_id: integration.id } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      syncSavedView(result.data);
      const transport = result.data.transport;
      if (
        transport.type === "streamable_http" &&
        transport.authorization_status === "authorized"
      ) {
        setAuthorizationPending(false);
        setAuthorizationUrl(undefined);
        setAuthorizationExpiresAt(undefined);
        setProblem(undefined);
        setError("");
        setSaved(ui.mcpAuthorizationSucceeded);
      } else if (authorizationPending) {
        setAuthorizationPending(false);
        if (
          authorizationExpiresAt &&
          Date.parse(authorizationExpiresAt) <= Date.now()
        )
          setError(ui.mcpAuthorizationExpiredNotice);
        else if (reportIncomplete) setError(ui.mcpAuthorizationIncomplete);
      }
    } catch (cause) {
      const parsed = parseProblem(cause, ui.mcpStatusCheckError);
      setProblem(parsed.problem);
      setError(parsed.error);
    } finally {
      setAuthorizationBusy(false);
    }
  }

  const checkAuthorizationRef = useRef(checkAuthorization);
  checkAuthorizationRef.current = checkAuthorization;
  useEffect(() => {
    if (!authorizationPending) return;
    const onFocus = () => void checkAuthorizationRef.current(true);
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [authorizationPending]);

  async function disconnect() {
    if (!integration || authorizationBusy) return;
    clearFeedback();
    setAuthorizationBusy(true);
    try {
      const result = await api.DELETE(
        "/mcp-integrations/{integration_id}/authorization",
        { params: { path: { integration_id: integration.id } } },
      );
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setAuthorizationPending(false);
      setAuthorizationUrl(undefined);
      setAuthorizationExpiresAt(undefined);
      syncSavedView(result.data);
      setSaved(ui.mcpDisconnected);
    } catch (cause) {
      const parsed = parseProblem(cause, ui.mcpDisconnectError);
      setProblem(parsed.problem);
      setError(parsed.error);
    } finally {
      setAuthorizationBusy(false);
    }
  }

  async function remove() {
    if (!integration || deleteBusy) return;
    setDeleteBusy(true);
    setDeleteError("");
    try {
      const result = await api.DELETE("/mcp-integrations/{integration_id}", {
        params: { path: { integration_id: integration.id } },
      });
      if (result.error || result.response?.status >= 400)
        throw new ApiError(result.response?.status ?? 500, result.error);
      setDeleteOpen(false);
      onDeleted(integration.id);
    } catch (cause) {
      const parsed = parseProblem(cause, ui.mcpDeleteError);
      setDeleteError(parsed.problem?.detail || parsed.error);
    } finally {
      setDeleteBusy(false);
    }
  }

  const status = current?.status;
  const diagnostic = current?.diagnostic;
  const discoveredAt = current?.discovered_at;

  return (
    <section className="integration-settings mcp-integration-settings">
      <h2>{integration ? integration.name : ui.createMcpIntegration}</h2>
      {isEditing &&
        (selectingAgents.isError ? (
          <p role="alert">{ui.relationshipLoadError(ui.integrationAgents)}</p>
        ) : (
          <RelationshipList
            heading={ui.integrationAgents}
            rows={(selectingAgents.data ?? [])
              .filter((agent) =>
                agent.integration_ids?.includes(integration?.id ?? ""),
              )
              .map((agent) => ({
                id: agent.id,
                label: agent.name,
                status: agent.archived ? ("archived" as const) : undefined,
              }))}
          />
        ))}
      {isEditing && status && (
        <p className="session-meta">{mcpStatusText(status)}</p>
      )}
      {isEditing && (
        <InlineActions>
          <Button
            size="sm"
            disabled={!!actionBusy || saving}
            onClick={() => void runAction("test")}
          >
            {actionBusy === "test" ? ui.mcpTesting : ui.mcpTestConnection}
          </Button>
          <Button
            size="sm"
            disabled={!!actionBusy || saving}
            onClick={() => void runAction("refresh")}
          >
            {actionBusy === "refresh" ? ui.mcpRefreshing : ui.mcpRefreshCatalog}
          </Button>
        </InlineActions>
      )}
      {isEditing && (
        <dl className="mcp-status-details">
          <div className="mcp-status-row">
            <dt>{ui.mcpDiagnostic}</dt>
            <dd>{diagnostic ?? ui.dash}</dd>
          </div>
          <div className="mcp-status-row">
            <dt>{ui.mcpLastDiscovered}</dt>
            <dd>{discoveredAt ?? ui.mcpNeverDiscovered}</dd>
          </div>
          <div className="mcp-status-row">
            <dt>{ui.mcpTools}</dt>
            <dd>{tools.data?.items.length ?? 0}</dd>
          </div>
        </dl>
      )}
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {saved && <output>{saved}</output>}
      <form
        className="mcp-form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <fieldset className="mcp-fieldset">
          <legend>{ui.mcpConnection}</legend>
          <label>
            {ui.mcpName}
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
            />
          </label>
          <label>
            {ui.mcpTransportType}
            <select
              value={transportType}
              onChange={(event) => {
                const next = event.target.value as TransportType;
                setTransportType(next);
                if (next === "stdio") {
                  setEnvNames(storedEnvironmentNames);
                }
              }}
            >
              <option value="stdio">{ui.mcpStdio}</option>
              <option value="streamable_http">{ui.mcpStreamableHttp}</option>
            </select>
          </label>
          {transportType === "stdio" ? (
            <>
              <label>
                {ui.mcpCommand}
                <input
                  value={command}
                  onChange={(event) => setCommand(event.target.value)}
                  required
                />
              </label>
              <label>
                {ui.mcpArgs}
                <textarea
                  rows={3}
                  value={argsText}
                  onChange={(event) => setArgsText(event.target.value)}
                />
              </label>
              <fieldset className="mcp-fieldset mcp-environment">
                <legend>{ui.mcpEnvironment}</legend>
                {envNames.length === 0 && newEnv.length === 0 && (
                  <p className="muted">{ui.mcpNoEnvironmentNames}</p>
                )}
                {envNames.map((key) => (
                  <div className="mcp-env-row" key={key}>
                    <code>{key}</code>
                    <input
                      type="password"
                      autoComplete="new-password"
                      aria-label={`${key} ${ui.mcpEnvValue}`}
                      placeholder={
                        removedEnv.has(key) ? ui.mcpEnvRemoved : ui.mcpEnvStored
                      }
                      value={envValues[key] ?? ""}
                      disabled={removedEnv.has(key)}
                      onChange={(event) =>
                        setEnvValues((values) => ({
                          ...values,
                          [key]: event.target.value,
                        }))
                      }
                    />
                    <Button
                      size="sm"
                      onClick={() =>
                        setRemovedEnv((removed) => {
                          const next = new Set(removed);
                          if (next.has(key)) next.delete(key);
                          else next.add(key);
                          return next;
                        })
                      }
                    >
                      {removedEnv.has(key)
                        ? ui.mcpRestoreEnvironment(key)
                        : ui.mcpRemoveEnv(key)}
                    </Button>
                  </div>
                ))}
                {newEnv.map((row) => (
                  <div className="mcp-env-row" key={row.id}>
                    <input
                      aria-label={ui.mcpEnvName}
                      placeholder={ui.mcpEnvName}
                      value={row.key}
                      onChange={(event) =>
                        setNewEnv((rows) =>
                          rows.map((item) =>
                            item.id === row.id
                              ? { ...item, key: event.target.value }
                              : item,
                          ),
                        )
                      }
                    />
                    <input
                      aria-label={ui.mcpEnvValue}
                      placeholder={ui.mcpEnvValue}
                      value={row.value}
                      onChange={(event) =>
                        setNewEnv((rows) =>
                          rows.map((item) =>
                            item.id === row.id
                              ? { ...item, value: event.target.value }
                              : item,
                          ),
                        )
                      }
                    />
                    <Button
                      size="sm"
                      onClick={() =>
                        setNewEnv((rows) =>
                          rows.filter((item) => item.id !== row.id),
                        )
                      }
                    >
                      {ui.mcpRemoveRow}
                    </Button>
                  </div>
                ))}
                <InlineActions>
                  <Button size="sm" onClick={addEnvironmentRow}>
                    {ui.mcpAddEnvironment}
                  </Button>
                </InlineActions>
              </fieldset>
            </>
          ) : (
            <>
              <label>
                {ui.mcpUrl}
                <input
                  type="url"
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  required
                />
              </label>
              <label>
                {ui.mcpAuthMode}
                <select
                  value={authMode}
                  onChange={(event) => {
                    const next = event.target.value as AuthMode;
                    setAuthMode(next);
                    if (next === "api_key" && !headerName.trim())
                      setHeaderName("X-API-Key");
                  }}
                >
                  <option value="anonymous">{ui.mcpAuthAnonymous}</option>
                  <option value="bearer">{ui.mcpAuthBearer}</option>
                  <option value="api_key">{ui.mcpAuthApiKey}</option>
                  <option value="oauth">{ui.mcpAuthOAuth}</option>
                </select>
              </label>
              {authMode === "api_key" && (
                <label>
                  {ui.mcpHeaderName}
                  <input
                    value={headerName}
                    onChange={(event) => setHeaderName(event.target.value)}
                    required
                  />
                </label>
              )}
              {(authMode === "bearer" || authMode === "api_key") && (
                <label>
                  {ui.mcpSecret}
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={secret}
                    onChange={(event) => setSecret(event.target.value)}
                    placeholder={
                      hasStoredSecret ? ui.mcpSecretStored : ui.mcpSecretMissing
                    }
                  />
                </label>
              )}
              {authMode !== "oauth" && hasStoredSecret && (
                <div className="mcp-secret-actions">
                  {clearSecret ? (
                    <>
                      <p>{ui.mcpSecretWillClear}</p>
                      <Button size="sm" onClick={() => setClearSecret(false)}>
                        {ui.mcpKeepSecret}
                      </Button>
                    </>
                  ) : (
                    <Button size="sm" onClick={() => setClearSecret(true)}>
                      {ui.mcpClearSecret}
                    </Button>
                  )}
                </div>
              )}
              {oauthSaved && (
                <section className="mcp-authorization">
                  <h3>{ui.mcpAuthorization}</h3>
                  <p>{mcpAuthorizationText(currentAuthorizationStatus)}</p>
                  {authorizationPending && (
                    <>
                      <p aria-live="polite">{ui.mcpAuthorizationPending}</p>
                      {authorizationUrl && (
                        <p>
                          <a
                            href={authorizationUrl}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {ui.mcpOpenAuthorizationPage}
                          </a>
                        </p>
                      )}
                      <Button
                        disabled={authorizationBusy}
                        onClick={() => void checkAuthorization(true)}
                      >
                        {ui.mcpCheckAuthorization}
                      </Button>
                    </>
                  )}
                  <InlineActions>
                    {currentAuthorizationStatus === "authorized" ? (
                      <Button
                        variant="danger"
                        disabled={authorizationBusy}
                        onClick={() => void disconnect()}
                      >
                        {authorizationBusy
                          ? ui.mcpDisconnecting
                          : ui.mcpDisconnect}
                      </Button>
                    ) : (
                      <Button
                        disabled={authorizationBusy}
                        onClick={() => void startAuthorization()}
                      >
                        {authorizationBusy
                          ? ui.mcpAuthorizing
                          : authorizationPending ||
                              currentAuthorizationStatus === "expired"
                            ? ui.mcpReauthorize
                            : ui.mcpAuthorize}
                      </Button>
                    )}
                  </InlineActions>
                </section>
              )}
            </>
          )}
          <label>
            {ui.mcpIdleTimeout}
            <input
              type="number"
              min={1}
              max={86400}
              value={idleTimeout}
              onChange={(event) => setIdleTimeout(event.target.value)}
              required
            />
          </label>
          <label>
            {ui.mcpCallTimeout}
            <input
              type="number"
              min={1}
              max={86400}
              step={1}
              value={callTimeout}
              aria-describedby={callTimeoutHintId}
              onChange={(event) => setCallTimeout(event.target.value)}
              required
            />
          </label>
          <p className="muted" id={callTimeoutHintId}>
            {ui.mcpCallTimeoutHint}
          </p>
        </fieldset>
        <label>
          {ui.integrationSkill}
          <textarea
            rows={12}
            value={skillBody}
            onChange={(event) => setSkillBody(event.target.value)}
          />
        </label>
        <FormActions
          optOut={
            !integration &&
            onCancelCreate && (
              <ActionButton icon={<X size={16} />} onClick={onCancelCreate}>
                {ui.cancel}
              </ActionButton>
            )
          }
        >
          <ActionButton
            icon={<Save size={16} />}
            type="submit"
            variant="primary"
            disabled={saving}
          >
            {saving
              ? ui.saving
              : integration
                ? ui.integrationSave
                : ui.createMcpIntegration}
          </ActionButton>
          {isEditing && (
            <ActionButton
              icon={<Trash2 size={16} />}
              variant="danger"
              disabled={deleteBusy}
              onClick={() => {
                setDeleteError("");
                setDeleteOpen(true);
              }}
            >
              {ui.mcpDeleteConnection}
            </ActionButton>
          )}
        </FormActions>
      </form>
      {isEditing && (
        <section className="mcp-tools">
          <h3>{ui.mcpTools}</h3>
          <label className="backend-list-filter">
            <span>{ui.mcpFilterTools}</span>
            <input
              type="search"
              value={toolFilter}
              onChange={(event) => setToolFilter(event.currentTarget.value)}
            />
          </label>
          {tools.isPending ? (
            <p className="muted">{ui.mcpLoadingTools}</p>
          ) : tools.isError ? (
            <p role="alert">
              {ui.mcpToolsLoadError}{" "}
              <Button size="sm" onClick={() => void tools.refetch()}>
                {ui.retry}
              </Button>
            </p>
          ) : tools.data?.items.length === 0 ? (
            <p className="muted">{ui.mcpNoTools}</p>
          ) : visibleTools.length === 0 ? (
            <p className="muted">{ui.mcpToolsFilterEmpty}</p>
          ) : (
            <ul className="mcp-tool-list" aria-label={ui.mcpTools}>
              {visibleTools.map((tool) => (
                <li key={tool.name} className="mcp-tool-item">
                  <strong>{tool.name}</strong>
                  <p className="muted">
                    {tool.description || ui.mcpNoDescription}
                  </p>
                  <pre className="mcp-tool-schema">
                    {JSON.stringify(tool.input_schema, null, 2)}
                  </pre>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={ui.mcpDeleteConnection}
        description={ui.mcpDeleteDescription(integration?.name ?? "")}
        error={deleteError}
        busy={deleteBusy}
        closeOnConfirm={false}
        cancelLabel={ui.cancel}
        confirmLabel={ui.mcpDeleteConnection}
        onConfirm={() => void remove()}
      />
    </section>
  );
}
