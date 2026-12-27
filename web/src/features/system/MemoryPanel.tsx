import { Search, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Info } from "../../api/client";
import type { components } from "../../api/schema";
import { ActionButton, FormActions } from "../../components/actions";
import { ConfirmDialog } from "../../components/overlays";
import { Button, Switch } from "../../components/ui";
import { text as ui } from "../../strings";

type Api = ReturnType<typeof import("../../api/client").createApi>;
type Entry = components["schemas"]["MemoryEntry"];
type Stats = components["schemas"]["MemoryStats"];
type ScopeKind = "workspace" | "project" | "agent" | "user";
type Source = "stored" | "documentation";
type Audience = "user" | "developer" | "all";

const KINDS: ScopeKind[] = ["workspace", "project", "agent", "user"];
const AUDIENCES: Audience[] = ["user", "developer", "all"];
const SEARCH_LIMIT = 50;

export function MemoryPanel({
  api,
  info,
  refreshKey,
}: {
  api: Api;
  info: Info;
  refreshKey: number;
}) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [statsError, setStatsError] = useState("");
  const [items, setItems] = useState<Entry[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [source, setSource] = useState<Source>("stored");
  const [audience, setAudience] = useState<Audience>("all");
  const [scopeKind, setScopeKind] = useState<ScopeKind>("workspace");
  const [scopeId, setScopeId] = useState("");
  const [includeDeleted, setIncludeDeleted] = useState(false);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [listError, setListError] = useState("");
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<Entry | null>(null);
  const [detailError, setDetailError] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const closeDetail = useRef<HTMLButtonElement>(null);
  const requestId = useRef(0);
  const detailRequestId = useRef(0);
  const canFilter = info.capabilities?.includes("memory-scope-filter") ?? false;
  const canDocumentation =
    info.capabilities?.includes("built-in-documentation") ?? false;
  const isDocumentation = canDocumentation && source === "documentation";
  const filtered = !isDocumentation && canFilter && scopeId.trim().length > 0;

  const loadStats = useCallback(async () => {
    setStatsError("");
    try {
      const result = await api.GET("/memory/stats");
      if (!result.data) throw new Error("No statistics returned");
      setStats(result.data);
    } catch {
      setStatsError("Could not load memory statistics.");
    }
  }, [api]);

  const loadEntries = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true);
    setListError("");
    const storedFilter: {
      scope_kind?: components["parameters"]["memoryScopeKind"];
      scope_id?: components["parameters"]["memoryScopeId"];
    } =
      filtered && scopeId.trim()
        ? { scope_kind: scopeKind, scope_id: scopeId.trim() }
        : {};
    const storedQuery = {
      mode: "all" as const,
      include_deleted: includeDeleted,
      ...storedFilter,
    };
    try {
      if (submittedQuery.trim()) {
        const result = await api.GET("/memory/search", {
          params: {
            query: {
              q: submittedQuery.trim(),
              limit: SEARCH_LIMIT,
              ...(isDocumentation
                ? { origin: "built-in", audience }
                : storedQuery),
            },
          },
        });
        if (id === requestId.current) {
          if (!result.data) throw new Error("No search results returned");
          setItems(result.data.items);
          setNextCursor(null);
        }
      } else {
        const result = await api.GET("/memory/entries", {
          params: {
            query: {
              limit: 50,
              cursor: cursor ?? undefined,
              ...(isDocumentation
                ? { origin: "built-in", audience }
                : storedQuery),
            },
          },
        });
        if (id === requestId.current) {
          if (!result.data) throw new Error("No memory entries returned");
          setItems(result.data.items);
          setNextCursor(result.data.cursor ?? null);
        }
      }
    } catch {
      if (id === requestId.current)
        setListError("Could not load memory entries.");
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [
    api,
    audience,
    cursor,
    filtered,
    includeDeleted,
    isDocumentation,
    scopeId,
    scopeKind,
    submittedQuery,
  ]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: System Refresh is an explicit reload trigger.
  useEffect(() => {
    void loadStats();
  }, [loadStats, refreshKey]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: System Refresh is an explicit reload trigger.
  useEffect(() => {
    void loadEntries();
  }, [loadEntries, refreshKey]);

  async function openEntry(entry: Entry) {
    const id = ++detailRequestId.current;
    setSelected(entry);
    setDetailError("");
    try {
      const result = isDocumentation
        ? await api.GET("/memory/entries/{entry_id}", {
            params: { path: { entry_id: entry.id } },
          })
        : await api.GET("/memory/entries/{entry_id}", {
            params: {
              path: { entry_id: entry.id },
              query: { mode: "all", include_deleted: true },
            },
          });
      if (result.data && id === detailRequestId.current)
        setSelected(result.data);
    } catch {
      if (id === detailRequestId.current)
        setDetailError("Could not load this memory entry.");
    }
  }

  async function deleteEntry() {
    if (!selected || selected.deleted_at || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      const result = await api.DELETE("/memory/entries/{entry_id}", {
        params: { path: { entry_id: selected.id } },
      });
      if (result.response.status >= 300) throw new Error("Delete failed");
      detailRequestId.current += 1;
      setSelected({ ...selected, deleted_at: new Date().toISOString() });
      setDeleteOpen(false);
      await Promise.all([loadStats(), loadEntries()]);
    } catch {
      setDeleteError(ui.memoryDeleteError);
    } finally {
      setDeleting(false);
    }
  }

  const time = (value: string | null | undefined) =>
    value ? new Date(value).toLocaleString() : "Never";
  const documentationStats = stats?.documentation;
  return (
    <section className="system-section" aria-label="Memory">
      <h2>Running memory store</h2>
      {statsError ? (
        <p role="alert">
          {statsError} <Button onClick={() => void loadStats()}>Retry</Button>
        </p>
      ) : stats ? (
        <dl className="key-value-list">
          <dt>Location</dt>
          <dd>{stats.storage_location ?? ui.notAvailable}</dd>
          <dt>Size</dt>
          <dd>
            {stats.storage_size_bytes == null
              ? ui.notAvailable
              : `${stats.storage_size_bytes.toLocaleString()} bytes`}
          </dd>
          <dt>Total entries</dt>
          <dd>{stats.total_entries}</dd>
          <dt>Deleted entries</dt>
          <dd>{stats.deleted_entries}</dd>
          <dt>Entries by scope</dt>
          <dd>
            {Object.entries(stats.by_scope)
              .map(([k, v]) => `${k}: ${v}`)
              .join(", ")}
          </dd>
          <dt>Entries by project</dt>
          <dd>
            {Object.keys(stats.by_project).length
              ? Object.entries(stats.by_project)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(", ")
              : "None"}
          </dd>
          <dt>Last write</dt>
          <dd>{time(stats.last_write_at)}</dd>
        </dl>
      ) : (
        <p aria-live="polite">Loading memory statistics…</p>
      )}

      {documentationStats?.available && (
        <>
          <h2>Built-in documentation</h2>
          <dl className="key-value-list">
            <dt>Total chunks</dt>
            <dd>{documentationStats.total_chunks}</dd>
            <dt>Chunks by audience</dt>
            <dd>
              {Object.entries(documentationStats.by_audience)
                .map(([k, v]) => `${k}: ${v}`)
                .join(", ")}
            </dd>
          </dl>
        </>
      )}

      <h2>Browse entries</h2>
      {canDocumentation && (
        <div>
          <label>
            Memory source{" "}
            <select
              value={source}
              onChange={(e) => {
                setSource(e.target.value as Source);
                setCursor(null);
                setSelected(null);
              }}
            >
              <option value="stored">Stored memory</option>
              <option value="documentation">Documentation</option>
            </select>
          </label>
          {isDocumentation && (
            <>
              {" "}
              <label>
                Documentation audience{" "}
                <select
                  value={audience}
                  onChange={(e) => {
                    setAudience(e.target.value as Audience);
                    setCursor(null);
                    setSelected(null);
                  }}
                >
                  {AUDIENCES.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>
      )}
      {isDocumentation ? (
        <p>Stored-memory filters do not apply to documentation.</p>
      ) : (
        <>
          {!canFilter && (
            <p>Exact scope filters are unavailable on this server.</p>
          )}
          {canFilter && (
            <div>
              <label>
                Scope kind{" "}
                <select
                  value={scopeKind}
                  onChange={(e) => {
                    setScopeKind(e.target.value as ScopeKind);
                    setCursor(null);
                  }}
                >
                  {KINDS.map((kind) => (
                    <option key={kind}>{kind}</option>
                  ))}
                </select>
              </label>{" "}
              <label>
                Binding ID{" "}
                <input
                  value={scopeId}
                  onChange={(e) => {
                    setScopeId(e.target.value);
                    setCursor(null);
                  }}
                />
              </label>
              {filtered && (
                <Button
                  onClick={() => {
                    setScopeId("");
                    setCursor(null);
                  }}
                >
                  Clear scope filter
                </Button>
              )}
            </div>
          )}
        </>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setCursor(null);
          setSubmittedQuery(query.trim());
        }}
      >
        <label>
          {isDocumentation ? "Search documentation" : "Search memory"}{" "}
          <input value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <FormActions>
          <ActionButton
            icon={<Search size={16} />}
            type="submit"
            variant="primary"
          >
            {ui.memorySearch}
          </ActionButton>
          {submittedQuery && (
            <ActionButton
              icon={<X size={16} />}
              onClick={() => {
                setQuery("");
                setSubmittedQuery("");
                setCursor(null);
              }}
            >
              {ui.memoryClearSearch}
            </ActionButton>
          )}
        </FormActions>
      </form>
      {!isDocumentation && (
        <Switch
          label="Include deleted"
          checked={includeDeleted}
          onChange={(checked) => {
            setCursor(null);
            setIncludeDeleted(checked);
          }}
        />
      )}
      {listError && (
        <p role="alert">
          {listError} <Button onClick={() => void loadEntries()}>Retry</Button>
        </p>
      )}
      {loading ? (
        <p aria-live="polite">Loading entries…</p>
      ) : items.length === 0 ? (
        <p>No memory entries found.</p>
      ) : (
        <ul>
          {items.map((entry) => (
            <li key={entry.id}>
              <Button onClick={() => void openEntry(entry)}>
                {entry.text.slice(0, 120) || "(empty entry)"}
              </Button>
              {" — "}
              {entry.origin === "built-in" ? (
                <>
                  documentation
                  {entry.document ? `: ${entry.document}` : ""}
                  {entry.heading ? ` — ${entry.heading}` : ""}
                  {entry.audiences?.length
                    ? ` — ${entry.audiences.join(", ")}`
                    : ""}
                </>
              ) : (
                <>
                  {entry.scope.kind}
                  {entry.scope.binding_id ? `: ${entry.scope.binding_id}` : ""}
                </>
              )}
              {entry.deleted_at ? " — deleted" : ""}
              {" — "}
              {time(entry.created_at)} / {time(entry.updated_at)}
              {entry.deleted_at ? ` / ${time(entry.deleted_at)}` : ""}
            </li>
          ))}
        </ul>
      )}
      {!submittedQuery && nextCursor && (
        <Button onClick={() => setCursor(nextCursor)} disabled={loading}>
          Load more
        </Button>
      )}

      {selected && (
        <section className="system-section" aria-label="Memory entry details">
          <h2>Entry details</h2>
          {detailError && (
            <p role="alert">
              {detailError}{" "}
              <Button onClick={() => void openEntry(selected)}>Retry</Button>
            </p>
          )}
          {selected.origin === "built-in" ? (
            <>
              <p>
                <strong>Origin:</strong> {selected.origin}
              </p>
              <p>
                <strong>Audiences:</strong>{" "}
                {selected.audiences?.length
                  ? selected.audiences.join(", ")
                  : ui.notAvailable}
              </p>
              <p>
                <strong>Document:</strong>{" "}
                {selected.document ?? ui.notAvailable}
              </p>
              <p>
                <strong>Heading:</strong> {selected.heading ?? ui.notAvailable}
              </p>
            </>
          ) : (
            <>
              <p>
                <strong>Scope:</strong> {selected.scope.kind}
                {selected.scope.binding_id
                  ? ` (${selected.scope.binding_id})`
                  : ""}
              </p>
              <p>
                <strong>Source agent:</strong>{" "}
                {selected.source.agent_id ?? ui.notAvailable};{" "}
                <strong>session:</strong>{" "}
                {selected.source.session_id ?? ui.notAvailable}
              </p>
            </>
          )}
          <p>
            <strong>Created:</strong> {time(selected.created_at)};{" "}
            <strong>Updated:</strong> {time(selected.updated_at)};{" "}
            <strong>Deleted:</strong> {time(selected.deleted_at)}
          </p>
          <h3>Text</h3>
          <pre>{selected.text}</pre>
          <h3>Metadata</h3>
          <pre>{JSON.stringify(selected.metadata, null, 2)}</pre>
          <FormActions
            optOut={
              <Button
                ref={closeDetail}
                onClick={() => {
                  detailRequestId.current += 1;
                  setSelected(null);
                }}
              >
                {ui.close}
              </Button>
            }
          >
            <ConfirmDialog
              trigger={
                selected.origin !== "built-in" && !selected.deleted_at ? (
                  <Button variant="danger">{ui.memoryDelete}</Button>
                ) : undefined
              }
              open={deleteOpen}
              onOpenChange={(open) => {
                setDeleteOpen(open);
                if (open) setDeleteError("");
              }}
              onCloseAutoFocus={(event) => {
                if (selected.deleted_at) {
                  event.preventDefault();
                  closeDetail.current?.focus();
                }
              }}
              title={ui.memoryDeleteTitle}
              description={ui.memoryDeleteDescription(
                selected.text.trim().slice(0, 120) || selected.id,
              )}
              error={deleteError}
              busy={deleting}
              closeOnConfirm={false}
              cancelLabel={ui.cancel}
              confirmLabel={ui.memoryDelete}
              onConfirm={() => void deleteEntry()}
            />
          </FormActions>
        </section>
      )}
    </section>
  );
}
