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
  `AODEV_MEMORY_DIGEST_BUDGET_BYTES` overrides file settings. The digest measures the complete
  escaped UTF-8 block including framing and separators, walks ordered list pages, skips entries
  that do not fit so later smaller entries can still be recalled, and stops when the cursor ends
  or the remaining space cannot hold another entry; only included entries are reported in the
  recall event. Explicit all-memory mode ranks the
  current project first, then matching workspace, agent and user entries. Deleted entries are hidden
  by default. Automatic digesting only reads memory and is independent of memory tool
  permissions; the counts-only built-in documentation catalog also remains independent. With durable
  memory and a tool-capable backend, a regular CLI or server turn uses the agent's four memory
  permissions. The `memory_read` permission grants `memory_list`, `memory_search` and `memory_read`.
  Add, update and delete each have their own permission and control only that mutation. New Agent
  API creates inherit all four release defaults unless a role or an explicit selection supplies
  different values; roles and agents inherit or pin each permission independently. The tools use
  session-derived context. `memory_list` browses recent live stored entries in relevant mode by
  default (20 previews, limit 1-50) or widens with all mode, returns at most 160 code points per
  entry with a truncation flag, and provides an opaque continuation cursor. A widened all-mode
  preview can include entries outside direct-read eligibility. `memory_search` performs targeted
  keyword search with up to three results and can select built-in documentation audiences;
  `memory_read` reads one relevant stored or built-in ID in full. Direct reads and mutations use
  relevant scope. Adding an entry can select a scope level whose binding is available in the
  session. The harness replaces recognized secrets in supplied entry text with typed placeholders
  using the bundled TOML rules. The store deduplicates exact active text after redaction in that
  scope, and `memory_add` returns an existing active duplicate for reuse rather than rewriting it.
  The harness write outcome reports the detected kinds for that attempt. Metadata-only updates
  retain existing text. Updates preserve scope and provenance, and deletion is soft. Returned entry
  data and list previews use the same escaped untrusted memory block as the digest. Memory tool
  descriptions include durable-use guidance, read tools explain browsing, targeted search and
  direct reading, and the bundled using-memory Skill is offered on demand to regular turns with
  callable memory tools. Ephemeral CLI and conformance turns use deterministic stub memory and do
  not expose the memory tools.
  The optional `memory-scope-filter` capability adds exact stored scope binding filters to the
  authenticated Memory list and search operations, independently of contextual recall.

## Event-triggered saves

- Event-triggered memory saving: `[memory] save_on_events` defaults to true when unconfigured and
  `AODEV_MEMORY_SAVE_ON_EVENTS` overrides file values. Managed changes apply at restart.
  Supporting servers advertise `agent-memory-save-events` and expose the nullable
  Agent override `memory_save_on_events`; Role and Agent settings can opt out explicitly with
  false, while null inherits. A pass still requires a tool-capable backend, durable memory and
  selected `memory_add` or `memory_update`, so read-only Agents skip saves. The regular server
  offers a pass after each successful turn; persistent `run` offers one at successful exit and
  `chat` offers one at EOF or a blank line after successful activity. A future harness-managed
  context reduction must call the same bounded pass before it removes eligible committed
  activity. Save passes are bounded, detached from the ordinary transcript and isolated from
  turn failures or timeouts; repeated passes with no new activity do nothing.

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

Every Memory entry response includes `source` with all fields present and nullable:
`agent_id`, `session_id`, `workspace_id`, `project_id`, `user_id`, `turn_id`,
`backend_id`, `model` and `method`. Null means unavailable or unrecorded context:
upgraded database rows retain their earlier recorded values and expose null for newly
recorded fields, while read-only built-in documentation has every source field null.
New stored entries identify their creation method in `method`: `tool` for an ordinary
memory tool call, `automatic` for a lifecycle save pass, `compaction` for explicit
session compaction, and `api` for an HTTP create. Tool calls and save passes record
the originating turn, generating backend and model available at write time, using the
generation's reported model or the requested model when none is reported; fields that
do not apply or are unavailable remain null. Manual HTTP creates record `method: api`
with null `turn_id`, `backend_id` and `model`, deriving available workspace, project,
agent, user and session fields from the stored session and viewer without attributing
inference to the agent's configured model. Client metadata is stored separately and
cannot override scope, timestamps or source. Reusing a duplicate entry, updating it or
soft-deleting it preserves the first creation source.

See [documentation memory](documentation-memory.md) for read-only sources and
[storage migrations](storage-migrations.md) for durable save coverage, recovery and the
nullable creation-provenance upgrade.
