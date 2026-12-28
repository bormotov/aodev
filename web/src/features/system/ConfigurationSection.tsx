import * as Dialog from "@radix-ui/react-dialog";
import { RotateCcw, Save, X } from "lucide-react";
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
import { ActionButton, FormActions } from "../../components/actions";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ConfirmDialog } from "../../components/overlays";
import {
  Badge,
  EmptyState,
  IconButton,
  KeyValueList,
  Switch,
} from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BackendAddDialog, type BackendAddResult } from "./BackendAddDialog";
import { BackendDetail } from "./BackendDetail";
import {
  BackendList,
  type BackendListEntry,
  buildBackendEntries,
} from "./BackendList";
import { BackendsLayout } from "./BackendsLayout";

type Api = ReturnType<typeof import("../../api/client").createApi>;
type Option = components["schemas"]["SystemConfigOption"];
type Snapshot = {
  data: components["schemas"]["SystemConfig"];
  etag: string | null;
};
type EditorKind = "text" | "number" | "boolean";
type BackendSection = "identity" | "connection" | "model" | "advanced";
type EditorSpec = {
  kind?: EditorKind;
  secret?: boolean;
  help?: string;
  integer?: boolean;
  section?: BackendSection;
  order?: number;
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
  "server.mcp_enabled": {
    kind: "boolean",
    help: "Enable operator-managed MCP connections; changes apply after restart.",
  },
  "workspace.root": { kind: "text" },
  "workspace.exec_enabled": { kind: "boolean" },
  "workspace.edit_enabled": { kind: "boolean" },
  "workspace.write_enabled": { kind: "boolean" },
  "backends.name": { kind: "text", section: "identity", order: 1 },
  "backends.enabled": { kind: "boolean", section: "identity", order: 2 },
  "backends.base_url": { kind: "text", section: "connection", order: 1 },
  "backends.api_key_env": { kind: "text", section: "connection", order: 2 },
  "backends.api_key": {
    kind: "text",
    secret: true,
    section: "connection",
    order: 3,
  },
  "backends.model": { kind: "text", section: "model", order: 1 },
  "backends.model_path": { kind: "text", section: "model", order: 2 },
  "backends.chat_format": { kind: "text", section: "model", order: 3 },
  "backends.n_ctx": {
    kind: "number",
    integer: true,
    section: "advanced",
    order: 1,
  },
  "backends.n_gpu_layers": {
    kind: "number",
    integer: true,
    section: "advanced",
    order: 2,
  },
  "backends.n_batch": {
    kind: "number",
    integer: true,
    section: "advanced",
    order: 3,
  },
  "backends.n_threads": {
    kind: "number",
    integer: true,
    section: "advanced",
    order: 4,
  },
  "backends.seed": {
    kind: "number",
    integer: true,
    section: "advanced",
    order: 5,
  },
  "backends.max_sessions": {
    kind: "number",
    integer: true,
    section: "advanced",
    order: 6,
  },
  "backends.connect_timeout": {
    kind: "number",
    section: "advanced",
    order: 7,
  },
  "backends.read_timeout": { kind: "number", section: "advanced", order: 8 },
  "backends.supports_tools": {
    kind: "boolean",
    section: "advanced",
    order: 9,
  },
  "backends.verbose": { kind: "boolean", section: "advanced", order: 10 },
  "backends.keep_alive": { kind: "text", section: "advanced", order: 11 },
  "backends.think": { kind: "text", section: "advanced", order: 12 },
};

/** Titled sections of the selected backend's settings, in display order. */
const BACKEND_SECTIONS: readonly { key: BackendSection; label: string }[] = [
  { key: "identity", label: ui.backendSectionIdentity },
  { key: "connection", label: ui.backendSectionConnection },
  { key: "model", label: ui.backendSectionModel },
  { key: "advanced", label: ui.backendSectionAdvanced },
];

function backendSpecFor(option: Option): EditorSpec | undefined {
  return EDITORS[`backends.${String(option.key.at(-1))}`];
}

function backendSectionOf(option: Option): BackendSection {
  return backendSpecFor(option)?.section ?? "advanced";
}

function backendSectionOrderOf(option: Option): number {
  return backendSpecFor(option)?.order ?? 999;
}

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

/** The form field a PATCH problem names, for `backends[...]` option paths. */
function backendFieldFromProblem(
  problem: Problem | undefined,
): string | undefined {
  for (const entry of problem?.errors ?? []) {
    const parts = entry.split(".");
    if (parts[0] === "backends" && parts.length >= 3) return parts[2];
  }
  return undefined;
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
  connection,
  refreshKey,
  sectionKey,
  backendId,
  runningBackendIds,
  components,
  onStateChange,
  onSelectBackend,
}: {
  api: Api;
  info: Info;
  connection: ConnectionInfo;
  refreshKey: number;
  sectionKey: string;
  backendId?: string;
  runningBackendIds?: readonly string[];
  components: components["schemas"]["ConfigComponentRuntime"][];
  onStateChange: (
    options: Option[],
    changes: components["schemas"]["SystemConfigChange"][],
    runtime: components["schemas"]["ConfigComponentRuntime"][],
    managedPath: string | null,
  ) => void;
  onSelectBackend: (backendId: string) => void;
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
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [mutationChanges, setMutationChanges] = useState<
    components["schemas"]["SystemConfigChange"][]
  >([]);
  const [addOpen, setAddOpen] = useState(false);
  const [removeTarget, setRemoveTarget] = useState<BackendListEntry | null>(
    null,
  );
  const [removeError, setRemoveError] = useState("");
  const writeCapability = info.capabilities?.includes(
    "system-configuration-write",
  );
  const canWrite =
    writeCapability && !!snapshot?.etag && !readOnly && !reconciling;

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

  // The Add dialog belongs to the Backends tab; close it when leaving.
  useEffect(() => {
    if (sectionKey !== "backends") {
      setAddOpen(false);
      setRemoveTarget(null);
      setRemoveError("");
    }
  }, [sectionKey]);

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

  async function createBackend(
    backend: Record<string, unknown>,
  ): Promise<BackendAddResult> {
    if (!snapshot?.etag) {
      return { ok: false, message: ui.configEditingUnavailable };
    }
    try {
      const result = await api.PATCH("/system/config", {
        params: { header: { "If-Match": snapshot.etag } },
        body: {
          backends: [backend],
        } as paths["/system/config"]["patch"]["requestBody"]["content"]["application/json"],
      });
      if (result.error)
        throw new ApiError(result.response.status, result.error as Problem);
      const revision = result.response.headers.get("ETag");
      setAddOpen(false);
      setReconciling(true);
      const loaded = await load({
        revision,
        changes: result.data?.changes ?? [],
      });
      if (!loaded) {
        setLoadError(ui.configSavedRefreshError);
        return { ok: true };
      }
      onSelectBackend(String(backend.id));
      return { ok: true };
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) {
        setReadOnly(true);
        setAddOpen(false);
        return { ok: false, message: ui.configReadOnly };
      }
      if (error instanceof ApiError && error.status === 412) {
        // Refresh the managed revision so the next attempt can succeed.
        void load();
        return { ok: false, message: ui.backendStaleRevision };
      }
      if (error instanceof ApiError && error.status === 400) {
        const field = backendFieldFromProblem(error.problem);
        if (field) {
          return {
            ok: false,
            field,
            message: error.problem?.detail ?? ui.configValidationError,
          };
        }
        return {
          ok: false,
          message:
            error.problem?.detail ??
            error.problem?.title ??
            ui.configValidationError,
        };
      }
      return { ok: false, message: ui.configSaveError };
    }
  }

  /**
   * Stage the removal of one backend entry in a single revision-checked
   * write: every option key of the entry is nulled, which drops the managed
   * contribution as a unit and leaves other sources untouched.
   */
  async function removeBackend(target: BackendListEntry): Promise<void> {
    if (!snapshot?.etag || writeBusy) return;
    const entry: Record<string, unknown> = { id: target.id, kind: null };
    for (const row of options.filter(
      (option) => option.backend_id === target.id,
    )) {
      const key = row.key.at(-1);
      if (key) entry[key] = null;
    }
    setWriteBusy(true);
    setRemoveError("");
    try {
      const result = await api.PATCH("/system/config", {
        params: { header: { "If-Match": snapshot.etag } },
        body: {
          backends: [entry],
        } as paths["/system/config"]["patch"]["requestBody"]["content"]["application/json"],
      });
      if (result.error)
        throw new ApiError(result.response.status, result.error as Problem);
      const revision = result.response.headers.get("ETag");
      setRemoveTarget(null);
      setReconciling(true);
      if (!(await load({ revision, changes: result.data?.changes ?? [] }))) {
        setLoadError(ui.configSavedRefreshError);
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) {
        setReadOnly(true);
        setRemoveTarget(null);
      } else if (error instanceof ApiError && error.status === 412) {
        // Refresh the managed revision so the next attempt can succeed.
        void load();
        setRemoveError(ui.backendStaleRevision);
      } else if (error instanceof ApiError && error.status === 400) {
        setRemoveError(
          error.problem?.detail ??
            error.problem?.title ??
            ui.configValidationError,
        );
      } else {
        setRemoveError(ui.configSaveError);
      }
    } finally {
      setWriteBusy(false);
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
  const extraBackendIds = [
    ...new Set([
      ...components.map((component) => component.backend_id),
      ...(runningBackendIds ?? []),
    ]),
  ];
  // Entries whose staged removal left no option rows behind stay visible in
  // the list until the staging projection is cleared.
  const removalIds = new Set(
    mutationChanges
      .filter((change) => change.stored_value === null && !!change.backend_id)
      .map((change) => String(change.backend_id)),
  );
  const backendIds = [
    ...new Set([
      ...options.flatMap((option) =>
        option.backend_id ? [option.backend_id] : [],
      ),
      ...extraBackendIds,
      ...removalIds,
    ]),
  ].sort();
  const openRouterSupported = info.capabilities?.includes("openrouter-backend");
  const openCodeSupported = info.capabilities?.includes("opencode-backend");
  const removeRows = removeTarget
    ? options.filter((option) => option.backend_id === removeTarget.id)
    : [];
  // Only the managed layer supplies the entry when every row is managed or
  // is a staged row with no startup value behind it.
  const removeManagedOnly =
    removeRows.length > 0 &&
    removeRows.every(
      (option) =>
        option.source === "managed" ||
        (option.value === null && Object.hasOwn(option, "pending_value")),
    );
  const addKinds = [
    "stub",
    "ollama",
    "llamacpp",
    "apple-fm",
    "reflection",
    ...(openRouterSupported ? ["openrouter"] : []),
    ...(openCodeSupported ? ["opencode"] : []),
  ];
  const selectedIsKnown =
    backendId !== undefined && backendIds.includes(backendId);
  const selectedOptions =
    backendId === undefined
      ? []
      : visibleOptions.filter((option) => option.backend_id === backendId);
  const selectedRemoval =
    backendId !== undefined &&
    mutationChanges.some(
      (change) =>
        change.stored_value === null && change.backend_id === backendId,
    );
  const selectedPendingRows = selectedOptions.some((option) =>
    Object.hasOwn(option, "pending_value"),
  );
  const selectedReason =
    backendId === undefined
      ? undefined
      : components.find(
          (component) =>
            component.backend_id === backendId &&
            component.state === "disabled",
        )?.reason;
  const groupedBackendOptions = new Map<BackendSection, Option[]>();
  for (const option of selectedOptions) {
    const key = backendSectionOf(option);
    const rows = groupedBackendOptions.get(key);
    if (rows) rows.push(option);
    else groupedBackendOptions.set(key, [option]);
  }
  for (const rows of groupedBackendOptions.values()) {
    rows.sort(
      (a, b) =>
        backendSectionOrderOf(a) - backendSectionOrderOf(b) ||
        optionPath(a).localeCompare(optionPath(b)),
    );
  }
  const configuredContent: ReactNode =
    sectionKey === "backends" ? (
      <BackendsLayout
        list={
          <BackendList
            entries={buildBackendEntries(options, extraBackendIds, removalIds)}
            selectedId={backendId}
            onSelect={onSelectBackend}
            onAdd={
              writeCapability && !readOnly ? () => setAddOpen(true) : undefined
            }
            addDisabled={!canWrite}
            onRemove={
              writeCapability && !readOnly
                ? (entry) => {
                    setRemoveError("");
                    setRemoveTarget(entry);
                  }
                : undefined
            }
            removeDisabled={!canWrite}
          />
        }
      >
        <div className="backend-detail-pane">
          {backendId === undefined ? (
            <EmptyState title={ui.backendsSelectPrompt} headingLevel={3} />
          ) : !snapshot ? null : !selectedIsKnown ? (
            <EmptyState
              title={ui.backendNotFound}
              description={ui.backendNotInList}
              headingLevel={3}
            />
          ) : (
            <>
              <h3>{ui.configBackend(backendId)}</h3>
              {selectedReason && <output>{selectedReason}</output>}
              {selectedRemoval && !selectedPendingRows && (
                <output className="config-removal">
                  {ui.backendRemovalStaged}
                </output>
              )}
              <BackendDetail connection={connection} backendId={backendId} />
              {selectedOptions.length ? (
                BACKEND_SECTIONS.map(({ key, label }) => {
                  const rows = groupedBackendOptions.get(key);
                  if (!rows?.length) return null;
                  if (key === "advanced") {
                    return (
                      <div className="config-advanced" key={key}>
                        <button
                          title={label}
                          type="button"
                          className="config-advanced-toggle"
                          aria-expanded={advancedOpen}
                          aria-controls="backend-advanced-fields"
                          onClick={() => setAdvancedOpen((open) => !open)}
                        >
                          <span aria-hidden="true">
                            {advancedOpen ? "▾" : "▸"}
                          </span>
                          {label}
                        </button>
                        <div
                          id="backend-advanced-fields"
                          hidden={!advancedOpen}
                        >
                          {rows.map(renderOption)}
                        </div>
                      </div>
                    );
                  }
                  return (
                    <section className="config-group" key={key}>
                      <h4>{label}</h4>
                      {rows.map(renderOption)}
                    </section>
                  );
                })
              ) : (
                <p>{ui.configSectionEmpty}</p>
              )}
            </>
          )}
        </div>
      </BackendsLayout>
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
      {!canWrite && !readOnly && writeCapability && (
        <p>{ui.configEditingUnavailable}</p>
      )}
      {snapshot?.data.managed_path && (
        <p className="config-managed-path">
          {ui.configManagedFile}: {snapshot.data.managed_path}
        </p>
      )}
      {configuredContent}
      {sectionKey === "backends" && (!writeCapability || readOnly) && (
        <section className="system-section">
          <h3>{ui.backendAddReadOnlyTitle}</h3>
          <p>{ui.backendAddReadOnly}</p>
          <pre>{ui.backendAddTomlExample}</pre>
        </section>
      )}
      {addOpen && sectionKey === "backends" && snapshot?.etag && (
        <BackendAddDialog
          kinds={addKinds}
          existingIds={backendIds}
          onCancel={() => setAddOpen(false)}
          onSubmit={createBackend}
        />
      )}
      {removeTarget && sectionKey === "backends" && snapshot?.etag && (
        <ConfirmDialog
          open
          onOpenChange={(open) => {
            if (open) return;
            setRemoveTarget(null);
            setRemoveError("");
          }}
          title={ui.backendRemoveTitle(removeTarget.name)}
          description={
            removeManagedOnly
              ? ui.backendRemoveDescription
              : ui.backendRemoveOtherSource
          }
          error={removeError || undefined}
          busy={writeBusy}
          closeOnConfirm={false}
          cancelLabel={ui.cancel}
          confirmLabel={ui.backendRemove}
          onConfirm={() => void removeBackend(removeTarget)}
        />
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
          <MaterialSymbol name="edit" size={16} />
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
              <Switch
                label={label}
                checked={draft === "true"}
                className="config-switch"
                inputProps={{
                  id: "config-edit-value",
                  "aria-invalid": fieldError ? true : undefined,
                  "aria-describedby": fieldError
                    ? "config-field-error"
                    : undefined,
                }}
                onChange={(checked) => {
                  setDraft(String(checked));
                  setError("");
                  onDraftChange();
                }}
              />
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
            <FormActions
              optOut={
                <ActionButton icon={<X size={16} />} onClick={onClose}>
                  {ui.cancel}
                </ActionButton>
              }
            >
              <ActionButton
                icon={<Save size={16} />}
                type="submit"
                variant="primary"
                disabled={busy || (conflict && !conflictReady)}
              >
                {busy ? ui.saving : ui.save}
              </ActionButton>
              <ActionButton
                icon={<RotateCcw size={16} />}
                onClick={() => onSave(null)}
                disabled={busy || (conflict && !conflictReady)}
              >
                {ui.resetToDefault}
              </ActionButton>
            </FormActions>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
