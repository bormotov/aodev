import * as Dialog from "@radix-ui/react-dialog";
import type { ReactNode } from "react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { ApiError, type Info, type Problem } from "../../api/client";
import type { components, paths } from "../../api/schema";
import { Badge, Button, IconButton, KeyValueList } from "../../components/ui";
import { text as ui } from "../../strings";

type Api = ReturnType<typeof import("../../api/client").createApi>;
type Option = components["schemas"]["SystemConfigOption"];
type Snapshot = {
  data: components["schemas"]["SystemConfig"];
  etag: string | null;
};
type EditorKind = "text" | "number" | "boolean";
type EditorSpec = {
  kind?: EditorKind;
  secret?: boolean;
  help?: string;
  integer?: boolean;
};
type ResolvedEditorSpec = EditorSpec & { kind: EditorKind };
const EMPTY_OPTIONS: Option[] = [];
const EMPTY_COMPONENTS: components["schemas"]["ConfigComponentRuntime"][] = [];

const EDITORS: Record<string, EditorSpec> = {
  "memory.path": {
    kind: "text",
    help: "Absolute path to the running memory database; changes apply after restart.",
  },
  "storage.path": { kind: "text" },
  "logging.file": { kind: "text" },
  "logging.level": { kind: "text" },
  "server.host": { help: "The address the server binds to." },
  "server.port": { kind: "number", integer: true },
  "server.token_env": { kind: "text" },
  "server.web_dir": { kind: "text" },
  "server.event_retention_seconds": { kind: "number", integer: true },
  "server.max_retained_turns": { kind: "number", integer: true },
  "server.max_events_per_turn": { kind: "number", integer: true },
  "server.max_request_bytes": { kind: "number", integer: true },
  "server.cancel_wait_seconds": { kind: "number", integer: true },
  "server.shutdown_grace_seconds": { kind: "number", integer: true },
  "server.web_palette": { kind: "text" },
  "workspace.root": { kind: "text" },
  "workspace.exec_enabled": { kind: "boolean" },
  "workspace.edit_enabled": { kind: "boolean" },
  "workspace.write_enabled": { kind: "boolean" },
  "backends.name": { kind: "text" },
  "backends.enabled": { kind: "boolean" },
  "backends.base_url": { kind: "text" },
  "backends.model": { kind: "text" },
  "backends.model_path": { kind: "text" },
  "backends.api_key_env": { kind: "text" },
  "backends.api_key": { kind: "text", secret: true },
  "backends.chat_format": { kind: "text" },
  "backends.n_ctx": { kind: "number", integer: true },
  "backends.n_gpu_layers": { kind: "number", integer: true },
  "backends.n_batch": { kind: "number", integer: true },
  "backends.n_threads": { kind: "number", integer: true },
  "backends.seed": { kind: "number", integer: true },
  "backends.max_sessions": { kind: "number", integer: true },
  "backends.connect_timeout": { kind: "number" },
  "backends.read_timeout": { kind: "number" },
  "backends.supports_tools": { kind: "boolean" },
  "backends.verbose": { kind: "boolean" },
  "backends.keep_alive": { kind: "text" },
  "backends.think": { kind: "text" },
};

const OPTION_HELP: Record<string, string> = {
  "workspace.root": "An absolute directory available to workspace tools.",
  "server.web_palette": "The palette used by the bundled WebUI.",
};

function optionPath(option: Option) {
  return option.key.join(".");
}

function strongEtag(value: string | null): string | null {
  return value && /^"[\x21\x23-\x7e]*"$/.test(value) ? value : null;
}

function display(value: unknown): string {
  if (value === null || value === undefined) return ui.notAvailable;
  if (typeof value === "string") return value;
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function editorFor(option: Option): ResolvedEditorSpec | null {
  const path = optionPath(option);
  const isBackend = !!option.backend_id;
  const spec = isBackend
    ? EDITORS[`backends.${option.key.at(-1)}`]
    : EDITORS[path];
  if (
    !spec ||
    (isBackend &&
      option.key.length !== 1 &&
      !(option.key.length === 2 && option.key[0] === "backends"))
  )
    return null;
  const inferred =
    option.source === "default"
      ? typeof option.value === "string"
        ? "text"
        : typeof option.value === "number"
          ? "number"
          : typeof option.value === "boolean"
            ? "boolean"
            : undefined
      : undefined;
  const kind = spec.kind ?? inferred;
  if (!kind) return null;
  return { ...spec, kind, help: spec.help ?? OPTION_HELP[path] };
}

function isMasked(option: Option, value: unknown): boolean {
  const path = optionPath(option);
  if (/\.api_key$|\.token$|\.secret$/i.test(path)) return true;
  return typeof value === "string" && /\*{3,}|redacted|<masked>/i.test(value);
}

function sourceLabel(source: string): { label: string; detail?: string } {
  if (source.startsWith("config:"))
    return { label: ui.configSourceConfig, detail: source.slice(7) };
  return {
    label:
      (
        {
          default: ui.configSourceDefaults,
          managed: ui.configSourceManaged,
          env: ui.configSourceEnv,
          cli: ui.configSourceCli,
        } as Record<string, string>
      )[source] ?? source,
  };
}

export function ConfigurationSection({
  api,
  info,
  refreshKey,
  sectionKey,
  components,
  onStateChange,
}: {
  api: Api;
  info: Info;
  refreshKey: number;
  sectionKey: string;
  components: components["schemas"]["ConfigComponentRuntime"][];
  onStateChange: (
    options: Option[],
    changes: components["schemas"]["SystemConfigChange"][],
    runtime: components["schemas"]["ConfigComponentRuntime"][],
    managedPath: string | null,
  ) => void;
}) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [loadError, setLoadError] = useState("");
  const [selected, setSelected] = useState<Option | null>(null);
  const lastEditTrigger = useRef<HTMLButtonElement | null>(null);
  const [readOnly, setReadOnly] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [conflictReady, setConflictReady] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [writeBusy, setWriteBusy] = useState(false);
  const [mutationChanges, setMutationChanges] = useState<
    components["schemas"]["SystemConfigChange"][]
  >([]);
  const [settingUpOpenRouter, setSettingUpOpenRouter] = useState(false);
  const [openRouterDraft, setOpenRouterDraft] = useState<{
    id: string;
    credentialKind: "env" | "direct";
    apiKeyEnv: string;
    apiKey: string;
    model: string;
  }>({
    id: "openrouter",
    credentialKind: "env",
    apiKeyEnv: "OPENROUTER_API_KEY",
    apiKey: "",
    model: "",
  });
  const [openRouterError, setOpenRouterError] = useState("");
  const [openRouterBusy, setOpenRouterBusy] = useState(false);
  const canWrite =
    info.capabilities?.includes("system-configuration-write") &&
    !!snapshot?.etag &&
    !readOnly &&
    !reconciling;

  const load = useCallback(
    async (projection?: {
      revision: string | null;
      changes: components["schemas"]["SystemConfigChange"][];
    }) => {
      setLoadError("");
      try {
        const result = await api.GET("/system/config");
        if (!result.data) throw new Error(ui.configLoadError);
        const strong = strongEtag(result.response.headers.get("ETag"));
        setSnapshot({ data: result.data, etag: strong });
        setReconciling(false);
        setMutationChanges(
          projection && projection.revision === strong
            ? projection.changes
            : [],
        );
        return true;
      } catch {
        setLoadError(ui.configLoadError);
        return false;
      }
    },
    [api],
  );

  useEffect(() => {
    if (refreshKey >= 0) {
      void load();
    }
  }, [load, refreshKey]);

  const options = snapshot?.data.options ?? EMPTY_OPTIONS;
  useEffect(
    () =>
      onStateChange(
        options,
        mutationChanges,
        snapshot?.data.components ?? EMPTY_COMPONENTS,
        snapshot?.data.managed_path ?? null,
      ),
    [options, mutationChanges, onStateChange, snapshot],
  );
  const selectedSpec = selected ? editorFor(selected) : null;
  const closeEditor = () => {
    setSelected(null);
    setConflict(false);
    setConflictReady(false);
    window.setTimeout(() => {
      const trigger = lastEditTrigger.current;
      if (trigger?.isConnected && !trigger.closest("[hidden]")) trigger.focus();
      else document.getElementById(`system-tab-${sectionKey}`)?.focus();
    }, 0);
  };

  async function save(
    value: string | number | boolean | null,
    emptySecret = false,
  ) {
    if (
      !selected ||
      !snapshot?.etag ||
      writeBusy ||
      (conflict && !conflictReady)
    )
      return;
    if (
      (selectedSpec?.secret ||
        isMasked(selected, selected.value) ||
        isMasked(selected, selected.pending_value)) &&
      emptySecret &&
      value !== null
    ) {
      setSaveError("");
      closeEditor();
      return;
    }
    const path = selected.key;
    const payload: Record<string, unknown> = {};
    if (selected.backend_id) {
      const key = path.at(-1);
      if (!key) return;
      payload.backends = [{ id: selected.backend_id, [key]: value }];
    } else {
      let cursor = payload;
      for (const segment of path.slice(0, -1)) {
        if (!cursor[segment]) cursor[segment] = {};
        cursor = cursor[segment] as Record<string, unknown>;
      }
      const key = path.at(-1);
      if (!key) return;
      cursor[key] = value;
    }
    setWriteBusy(true);
    try {
      const result = await api.PATCH("/system/config", {
        params: { header: { "If-Match": snapshot.etag } },
        body: payload as paths["/system/config"]["patch"]["requestBody"]["content"]["application/json"],
      });
      if (result.error)
        throw new ApiError(result.response.status, result.error as Problem);
      const revision = result.response.headers.get("ETag");
      const changes = result.data?.changes ?? [];
      setReconciling(true);
      setSnapshot((current) =>
        current ? { ...current, etag: strongEtag(revision) } : current,
      );
      closeEditor();
      setSaveError("");
      if (!(await load({ revision, changes }))) {
        setLoadError(ui.configSavedRefreshError);
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) {
        setReadOnly(true);
        setSaveError(ui.configReadOnly);
      } else if (error instanceof ApiError && error.status === 400) {
        setSaveError(
          error.problem?.detail ??
            error.problem?.title ??
            ui.configValidationError,
        );
      } else if (!(error instanceof ApiError && error.status === 412)) {
        setSaveError(ui.configSaveError);
      }
      if (error instanceof ApiError && error.status === 412) {
        setConflict(true);
        setConflictReady(false);
        const latest = await api.GET("/system/config").catch(() => null);
        if (latest?.data) {
          const latestRevision = strongEtag(
            latest.response.headers.get("ETag"),
          );
          setSnapshot({
            data: latest.data,
            etag: latestRevision,
          });
          const current = latest.data.options.find(
            (option) =>
              optionPath(option) === optionPath(selected) &&
              option.backend_id === selected.backend_id,
          );
          if (current && latestRevision) {
            setSelected(current);
            setConflictReady(true);
          } else {
            setSaveError(
              current
                ? ui.configConflictReloadError
                : ui.configConflictTargetMissing,
            );
          }
        } else {
          setSaveError(ui.configConflictReloadError);
        }
      }
    } finally {
      setWriteBusy(false);
    }
  }

  async function createOpenRouterBackend() {
    if (!snapshot?.etag) return;
    setOpenRouterError("");
    setOpenRouterBusy(true);
    try {
      const backend: Record<string, unknown> = {
        id: openRouterDraft.id,
        kind: "openrouter",
      };
      if (openRouterDraft.credentialKind === "env") {
        backend.api_key_env = openRouterDraft.apiKeyEnv || undefined;
      } else if (openRouterDraft.apiKey) {
        backend.api_key = openRouterDraft.apiKey;
      }
      if (openRouterDraft.model) {
        backend.model = openRouterDraft.model;
      }
      const result = await api.PATCH("/system/config", {
        params: { header: { "If-Match": snapshot.etag } },
        body: {
          backends: [backend],
        } as paths["/system/config"]["patch"]["requestBody"]["content"]["application/json"],
      });
      if (result.error)
        throw new ApiError(result.response.status, result.error as Problem);
      const revision = result.response.headers.get("ETag");
      setOpenRouterBusy(false);
      setSettingUpOpenRouter(false);
      if (!(await load({ revision, changes: result.data?.changes ?? [] }))) {
        setLoadError(ui.configSavedRefreshError);
      }
    } catch (error) {
      setOpenRouterBusy(false);
      if (error instanceof ApiError && error.status === 409) {
        setOpenRouterError(ui.openrouterCollision);
      } else if (error instanceof ApiError && error.status === 412) {
        setOpenRouterError(ui.openrouterStaleRevision);
      } else if (error instanceof ApiError && error.status === 403) {
        setReadOnly(true);
        setOpenRouterError(ui.configReadOnly);
      } else {
        setOpenRouterError(ui.configSaveError);
      }
    }
  }

  if (sectionKey === "system") {
    const groups = new Map<string, Option[]>();
    for (const option of options) {
      const key = option.backend_id ? "backends" : (option.key[0] ?? "");
      const group = groups.get(key);
      if (group) group.push(option);
      else groups.set(key, [option]);
    }
    return (
      <section className="system-section" aria-labelledby="system-config-title">
        <h2 id="system-config-title">{ui.runningConfiguration}</h2>
        {loadError && <p role="alert">{loadError}</p>}
        {snapshot && options.length === 0 && <p>{ui.configSectionEmpty}</p>}
        {[...groups].map(([section, entries]) => (
          <div key={section}>
            <h3>{section}</h3>
            <KeyValueList
              items={entries.map((option) => ({
                label: option.backend_id
                  ? `${ui.configBackend(option.backend_id)} · ${optionPath(option)}`
                  : optionPath(option),
                value: <code>{display(option.value)}</code>,
              }))}
            />
          </div>
        ))}
      </section>
    );
  }

  const visibleOptions =
    sectionKey === "backends"
      ? options.filter((option) => option.backend_id)
      : options.filter(
          (option) => !option.backend_id && option.key[0] === sectionKey,
        );
  const backendIds = [
    ...new Set([
      ...options.flatMap((option) =>
        option.backend_id ? [option.backend_id] : [],
      ),
      ...components.map((component) => component.backend_id),
    ]),
  ].sort();
  const openRouterSupported = info.capabilities?.includes("openrouter-backend");
  const hasOpenRouter = options.some(
    (option) => option.backend_id === "openrouter",
  );
  const configuredContent: ReactNode =
    sectionKey === "backends" ? (
      backendIds.length ? (
        backendIds.map((id) => (
          <section className="system-section" key={id}>
            <h3>{ui.configBackend(id)}</h3>
            {components.find(
              (component) =>
                component.backend_id === id && component.state === "disabled",
            )?.reason && (
              <output>
                {
                  components.find(
                    (component) =>
                      component.backend_id === id &&
                      component.state === "disabled",
                  )?.reason
                }
              </output>
            )}
            {visibleOptions
              .filter((option) => option.backend_id === id)
              .map(renderOption)}
          </section>
        ))
      ) : (
        <p>{ui.configSectionEmpty}</p>
      )
    ) : visibleOptions.length ? (
      visibleOptions.map(renderOption)
    ) : (
      <p>{ui.configSectionEmpty}</p>
    );

  function renderOption(option: Option) {
    return (
      <ConfigOptionRow
        key={`${option.key.join("/")}:${option.backend_id ?? ""}`}
        option={option}
        changes={mutationChanges}
        editable={!!canWrite && !!editorFor(option)}
        onEdit={(target) => {
          lastEditTrigger.current = target;
          setConflict(false);
          setConflictReady(false);
          setSaveError("");
          setSelected(option);
        }}
      />
    );
  }

  return (
    <section className="system-section" aria-labelledby="system-config-title">
      <h2 id="system-config-title">{ui.effectiveConfiguration}</h2>
      {loadError && <p role="alert">{loadError}</p>}
      {readOnly && <output>{ui.configReadOnly}</output>}
      {!canWrite &&
        !readOnly &&
        info.capabilities?.includes("system-configuration-write") && (
          <p>{ui.configEditingUnavailable}</p>
        )}
      {snapshot?.data.managed_path && (
        <p className="config-managed-path">
          {ui.configManagedFile}: {snapshot.data.managed_path}
        </p>
      )}
      {configuredContent}
      {openRouterSupported && !hasOpenRouter && (
        <section className="system-section">
          <h3>{ui.openrouterSetup}</h3>
          <p>{ui.openrouterSetupDescription}</p>
          {canWrite ? (
            <Button onClick={() => setSettingUpOpenRouter(true)}>
              {ui.setUpOpenRouter}
            </Button>
          ) : (
            <>
              <p>{ui.openrouterReadOnlyInstructions}</p>
              <pre>{ui.openrouterTomlExample}</pre>
            </>
          )}
          {settingUpOpenRouter && (
            <OpenRouterSetupDialog
              draft={openRouterDraft}
              onDraftChange={setOpenRouterDraft}
              error={openRouterError}
              busy={openRouterBusy}
              onCancel={() => {
                setSettingUpOpenRouter(false);
                setOpenRouterError("");
              }}
              onSave={createOpenRouterBackend}
            />
          )}
        </section>
      )}
      {selected && selectedSpec && (
        <ConfigEditor
          option={selected}
          spec={selectedSpec}
          busy={writeBusy}
          conflict={conflict}
          conflictReady={conflictReady}
          serverError={saveError}
          onDraftChange={() => setSaveError("")}
          onClose={closeEditor}
          onSave={save}
        />
      )}
    </section>
  );
}

function ConfigOptionRow({
  option,
  changes,
  editable,
  onEdit,
}: {
  option: Option;
  changes: components["schemas"]["SystemConfigChange"][];
  editable: boolean;
  onEdit: (target: HTMLButtonElement) => void;
}) {
  const src = sourceLabel(option.source);
  const change = changes.find(
    (item) =>
      item.key.join(".") === optionPath(option) &&
      item.backend_id === (option.backend_id ?? undefined),
  );
  const pending = Object.hasOwn(option, "pending_value");
  const pendingValue = option.pending_value;
  const overridden =
    change?.overridden_by ??
    (pending &&
    (option.source.startsWith("config:") ||
      ["env", "cli"].some(
        (prefix) =>
          option.source === prefix || option.source.startsWith(`${prefix}:`),
      ))
      ? option.source
      : undefined);
  const masked =
    isMasked(option, option.value) || isMasked(option, pendingValue);
  const overrideSource = overridden ? sourceLabel(overridden) : null;
  return (
    <article className="config-option">
      <div className="config-option-main">
        <strong>{option.key.join(" › ")}</strong>
        {option.backend_id && (
          <Badge>{ui.configBackend(option.backend_id)}</Badge>
        )}
        <Badge tone="info">{src.label}</Badge>
        {src.detail && <span className="muted">{src.detail}</span>}
      </div>
      <div className="config-values">
        <span>
          {ui.runningValue}: <code>{display(option.value)}</code>
        </span>
        {pending && (
          <span>
            {ui.pendingValue}:{" "}
            <code>
              {pendingValue === null
                ? ui.pendingRemoval
                : masked
                  ? ui.maskedPendingChange
                  : display(pendingValue)}
            </code>
          </span>
        )}
      </div>
      {overrideSource && (
        <p className="config-override">
          {ui.configOverride(
            overrideSource.detail
              ? `${overrideSource.label} (${overrideSource.detail})`
              : overrideSource.label,
          )}
        </p>
      )}
      {pending && overridden && (
        <p className="config-override">{ui.configPrecedence}</p>
      )}
      {editable && (
        <IconButton
          label={ui.editOption(option.key.join("."))}
          onClick={(event) => onEdit(event.currentTarget)}
        >
          ✎
        </IconButton>
      )}
    </article>
  );
}

function ConfigEditor({
  option,
  spec,
  busy,
  conflict,
  conflictReady,
  serverError,
  onDraftChange,
  onClose,
  onSave,
}: {
  option: Option;
  spec: ResolvedEditorSpec;
  busy: boolean;
  conflict: boolean;
  conflictReady: boolean;
  serverError: string;
  onDraftChange: () => void;
  onClose: () => void;
  onSave: (
    value: string | number | boolean | null,
    emptySecret?: boolean,
  ) => void;
}) {
  const path = optionPath(option);
  const staged = Object.hasOwn(option, "pending_value")
    ? option.pending_value
    : option.value;
  const secret =
    spec.secret || isMasked(option, option.value) || isMasked(option, staged);
  const [draft, setDraft] = useState(() =>
    secret || staged == null ? "" : String(staged),
  );
  useLayoutEffect(() => {
    if (secret && conflict) setDraft("");
  }, [secret, conflict]);
  const [error, setError] = useState("");
  const fieldError = error || serverError;
  const label = path.split(".").at(-1) ?? path;
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setError("");
    if (secret && !draft) {
      onSave("", true);
      return;
    }
    if (spec.kind === "number") {
      const number = Number(draft);
      if (!draft.trim() || !Number.isFinite(number)) {
        setError(ui.configInvalidNumber);
        return;
      }
      if (spec.integer && !Number.isInteger(number)) {
        setError(ui.configIntegerRequired);
        return;
      }
      onSave(number);
      return;
    }
    if (spec.kind === "boolean") {
      onSave(draft === "true");
      return;
    }
    onSave(draft);
  };
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="ui-dialog-overlay" />
        <Dialog.Content
          className="ui-dialog"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("config-edit-value")?.focus();
          }}
        >
          <Dialog.Title className="ui-dialog-title">
            {ui.editConfigTitle(label)}
          </Dialog.Title>
          <Dialog.Description className="ui-dialog-description">
            {option.backend_id
              ? ui.configBackend(option.backend_id)
              : ui.configEditDescription}
          </Dialog.Description>
          {spec.help && <p>{spec.help}</p>}
          {conflict && <p role="alert">{ui.configConflict}</p>}
          {conflict && (
            <p>
              {ui.configLatestValues(
                display(option.value),
                Object.hasOwn(option, "pending_value")
                  ? display(option.pending_value)
                  : ui.notAvailable,
              )}
            </p>
          )}
          <p className="muted">{ui.configResetHelp}</p>
          <form onSubmit={submit}>
            {spec.kind === "boolean" ? (
              <label className="config-switch">
                <input
                  id="config-edit-value"
                  type="checkbox"
                  checked={draft === "true"}
                  aria-invalid={fieldError ? true : undefined}
                  aria-describedby={
                    fieldError ? "config-field-error" : undefined
                  }
                  onChange={(event) => {
                    setDraft(String(event.currentTarget.checked));
                    setError("");
                    onDraftChange();
                  }}
                />
                {label}
              </label>
            ) : (
              <label>
                {label}
                <input
                  id="config-edit-value"
                  step={spec.kind === "number" ? "any" : undefined}
                  type={
                    secret
                      ? "password"
                      : spec.kind === "number"
                        ? "number"
                        : "text"
                  }
                  aria-invalid={fieldError ? true : undefined}
                  aria-describedby={
                    fieldError ? "config-field-error" : undefined
                  }
                  value={draft}
                  onChange={(event) => {
                    setDraft(event.currentTarget.value);
                    setError("");
                    onDraftChange();
                  }}
                  autoComplete="new-password"
                />
              </label>
            )}
            {fieldError && (
              <p id="config-field-error" role="alert">
                {fieldError}
              </p>
            )}
            <div className="ui-dialog-actions">
              <Button
                type="button"
                onClick={() => onSave(null)}
                disabled={busy || (conflict && !conflictReady)}
              >
                {ui.resetToDefault}
              </Button>
              <Button type="button" onClick={onClose}>
                {ui.cancel}
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={busy || (conflict && !conflictReady)}
              >
                {busy ? ui.saving : ui.save}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

type OpenRouterSetupDialogProps = {
  draft: {
    id: string;
    credentialKind: "env" | "direct";
    apiKeyEnv: string;
    apiKey: string;
    model: string;
  };
  onDraftChange: (draft: {
    id: string;
    credentialKind: "env" | "direct";
    apiKeyEnv: string;
    apiKey: string;
    model: string;
  }) => void;
  error: string;
  busy: boolean;
  onCancel: () => void;
  onSave: () => void;
};

function OpenRouterSetupDialog({
  draft,
  onDraftChange,
  error,
  busy,
  onCancel,
  onSave,
}: OpenRouterSetupDialogProps) {
  const isEnv = draft.credentialKind === "env";
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) onCancel();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="ui-dialog-overlay" />
        <Dialog.Content
          className="ui-dialog"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("openrouter-backend-id")?.focus();
          }}
        >
          <Dialog.Title className="ui-dialog-title">
            {ui.setUpOpenRouter}
          </Dialog.Title>
          <Dialog.Description className="ui-dialog-description">
            {ui.openrouterSetupDescription}
          </Dialog.Description>
          {error && <p role="alert">{error}</p>}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              onSave();
            }}
          >
            <label>
              {ui.openrouterBackendId}
              <input
                id="openrouter-backend-id"
                value={draft.id}
                onChange={(event) => {
                  onDraftChange({ ...draft, id: event.currentTarget.value });
                }}
              />
              <p className="muted">{ui.openrouterBackendIdHelp}</p>
            </label>
            <label>
              {ui.openrouterCredentialSource}
              <div>
                <label>
                  <input
                    type="radio"
                    name="openrouter-credential-kind"
                    checked={isEnv}
                    onChange={() => {
                      onDraftChange({ ...draft, credentialKind: "env" });
                    }}
                  />
                  {ui.openrouterEnvReference}
                </label>
                <label>
                  <input
                    type="radio"
                    name="openrouter-credential-kind"
                    checked={!isEnv}
                    onChange={() => {
                      onDraftChange({ ...draft, credentialKind: "direct" });
                    }}
                  />
                  {ui.openrouterDirectKey}
                </label>
              </div>
            </label>
            {isEnv ? (
              <label>
                {ui.openrouterEnvVar}
                <input
                  id="openrouter-env-var"
                  value={draft.apiKeyEnv}
                  onChange={(event) => {
                    onDraftChange({
                      ...draft,
                      apiKeyEnv: event.currentTarget.value,
                    });
                  }}
                />
                <p className="muted">{ui.openrouterEnvVarHelp}</p>
              </label>
            ) : (
              <label>
                {ui.openrouterDirectKey}
                <input
                  id="openrouter-api-key"
                  type="password"
                  value={draft.apiKey}
                  onChange={(event) => {
                    onDraftChange({
                      ...draft,
                      apiKey: event.currentTarget.value,
                    });
                  }}
                  autoComplete="new-password"
                />
              </label>
            )}
            <label>
              {ui.openrouterModel}
              <input
                id="openrouter-model"
                value={draft.model}
                onChange={(event) => {
                  onDraftChange({ ...draft, model: event.currentTarget.value });
                }}
              />
              <p className="muted">{ui.openrouterModelHelp}</p>
            </label>
            <div className="ui-dialog-actions">
              <Button type="button" onClick={onCancel} disabled={busy}>
                {ui.cancel}
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={busy || !draft.id.trim()}
              >
                {busy ? ui.openrouterCreating : ui.openrouterCreate}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
