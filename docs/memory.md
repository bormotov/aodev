# Persistent memory

## Storage, digest and tools

- Memory uses an asynchronous add, get, search, update, delete and list interface in core. Regular
  CLI and server turns share SQLite FTS5 memory at the effective `[memory] path`, which defaults to
  `memory.db` in the platform user-data directory (or the selected `--data-dir`), independently of
  session database overrides. Set an absolute file path distinct from the session database or
  override it with `AODEV_MEMORY_PATH`. Managed changes apply at restart and leave the previous
  database file in place. Records carry scope, source agent and session IDs when known, and metadata.
  Internal session writes default to the stored project or to system scope for projectless sessions.
  The runtime defaults to a contextual memory digest for every session, including system entries,
  matching workspace and project entries, and independently matching agent or user entries. It
  includes whole escaped entries ordered by descending update time and ascending ID, within the
  configurable `memory.digest_budget_bytes` limit (default 2048 UTF-8 bytes, zero disables it);
  `AODEV_MEMORY_DIGEST_BUDGET_BYTES` overrides file settings. Explicit all-memory mode ranks the
  current project first, then matching workspace, agent and user entries. Deleted entries are hidden
  by default. Automatic digesting only reads memory. With durable memory and a tool-capable backend,
  a regular CLI or server turn can invoke the individually selected `memory_search`, `memory_read`,
  `memory_add`, `memory_update`, and `memory_delete` tools. Existing and new agents default to
  an empty selection. The tools use session-derived context. Search can widen to all memory for
  one call. Direct reads and mutations use relevant scope. Adding an entry can select a scope
  level whose binding is available in the session. The harness replaces recognized secrets in
  supplied entry text with typed placeholders using the bundled TOML rules. The store deduplicates
  exact active text after redaction in that scope. The harness write outcome reports the detected
  kinds for that attempt. Metadata-only updates retain existing text. Updates preserve scope
  and provenance, and deletion is soft. Returned entry data
  uses the same escaped memory block as the digest. Ephemeral CLI and conformance turns use
  deterministic stub memory and do not expose the memory tools.
  The optional `memory-scope-filter` capability adds exact stored scope binding filters to the
  authenticated Memory list and search operations, independently of contextual recall.

## Event-triggered saves

- Event-triggered memory saving: `[memory] save_on_events` defaults to false and
  `AODEV_MEMORY_SAVE_ON_EVENTS` overrides file values. Managed changes apply at restart.
  Supporting servers advertise `agent-memory-save-events` and expose the nullable
  Agent override `memory_save_on_events`. Null inherits the startup default. The regular server offers a pass after
  each successful turn; persistent `run` offers one at successful exit and
  `chat` offers one at EOF or a blank line after successful activity. A future
  harness-managed context reduction must call the same bounded pass before it
  removes eligible committed activity.

## HTTP operations

The `memory` capability provides authenticated entry lifecycle operations, contextual list and search
queries, and live SQLite entry statistics at `/v1/memory/stats`. Select context with optional
`workspace_id`, `project_id`, `agent_id` and `user_id` query parameters; `mode=relevant` is the
default, while `mode=all` widens results. Statistics include all retained entries, including soft
deletions, and report storage location and size when available. Run the [Memory profile](testing.md#conformance-profiles) to exercise
Memory conformance against an isolated authenticated Python API composition with a persistent
temporary SQLite Memory store; the deterministic `just conformance-py` profile continues to omit
the capability.

The `memory-write-v2` capability advertises harness-owned scope and provenance for
Memory creation and editing under `/v2`. At cutover the superseded v1 POST and PATCH
return `410 memory_write_version_retired`. V1 reads and soft deletion continue to
use the same store.

See [documentation memory](documentation-memory.md) for read-only sources and
[storage migrations](storage-migrations.md) for durable save coverage and recovery.
