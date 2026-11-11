# Proposal

## Why

Sessions live in process memory and vanish when the CLI exits, so a conversation cannot be continued,
inspected or reused. Durable sessions are also a prerequisite for the HTTP API: a `/sessions` resource
that loses everything on restart is not meaningful, and the `SessionStore` protocol should be
validated by a second, real implementation before the API contract builds on it.

A durable store needs tooling from day one: listing sessions, resuming one by id, looking inside it,
deleting and exporting it. Without these the database is a black box.

## What Changes

### Storage protocol (`aodev-core`), MODIFIED

- `SessionStore` becomes:
  - `create(agent, title=None) -> Session`: the `AgentConfig` used to create the session is stored
    with it as an immutable snapshot, so a session can be continued later without the original
    command-line flags.
  - `get(session_id) -> Session`.
  - `append(session_id, messages, expected_count=None) -> None`: atomic (all messages or none).
    When `expected_count` is given and differs from the number of stored messages, `SessionConflict`
    is raised. This is optimistic concurrency, so two writers cannot silently interleave messages in
    one conversation.
  - `list(limit, cursor=None, agent_id=None) -> Page[SessionSummary]`: newest-updated first, keyset
    pagination with an opaque cursor. `SessionSummary` has id, agent id, title, created and updated
    timestamps and message count.
  - `set_title(session_id, title)`, `delete(session_id)`, and `resolve_id(prefix) -> SessionId` (a
    unique id prefix to a full id; `SessionNotFound` or `AmbiguousSessionId` otherwise).
  - `aclose()` (async, idempotent).
- New errors: `SessionConflict`, `AmbiguousSessionId`, `StorageError` (database locked, corrupt, or a
  newer schema than the code understands).
- Ids and cursors stay opaque strings; nothing SQLite-specific may leak through the protocol, because
  a cluster will use a different store.

### Loop (`aodev-core`), MODIFIED

- The loop remembers how many messages the session holds and passes it as `expected_count` on every
  append. `SessionConflict` ends the turn with `TurnFailed(reason="session_conflict")`, and
  `StorageError` with `TurnFailed(reason="storage_error")`. Messages are still persisted as they
  happen, so a failed or cancelled turn keeps its partial history (as before).

### SQLite store (`aodev-store`), NEW

- `SqliteSessionStore` using `aiosqlite` (async API over the standard `sqlite3`).
- Schema: `sessions` (id, agent snapshot as JSON, title, created_at, updated_at) and `messages`
  (session id, sequence number, role, content, tool calls as JSON, tool call id, created_at), keyed
  by `(session_id, seq)`, with deletion cascading from sessions. Timestamps come from the injected
  `Clock` (ISO 8601, UTC). Message timestamps are stored now even though the domain `Message` does
  not expose them yet, because they cannot be backfilled later.
- The schema version is tracked in `PRAGMA user_version` with ordered migrations shipped in the
  package and applied at open. A database with a newer version than the code knows is refused with
  `StorageError`. The database schema is private to the Python implementation; it is not a
  compatibility contract with any other implementation.
- Settings applied at open: WAL journal mode, foreign keys on, a busy timeout. Each `append` is one
  transaction, with sequence numbers assigned inside it.
- The database file is created with permissions `0600` (its directory `0700`), because it holds
  conversations in plain text. The log policy is unchanged: message text is never logged above
  `DEBUG`; it is only printed by commands whose purpose is to show it. The file is not meant for
  network filesystems.
- The in-memory store is updated to the new protocol and stays available for tests and for
  `--ephemeral` runs.

### Configuration

- Database path precedence: `--db PATH`, then `AODEV_DB`, then `[storage] path` in `aodev.toml`, then
  the default `data/aodev.db` relative to the working directory. The parent directory is created.
- `.gitignore`: add `data/`.

### CLI (`aodev-server`), MODIFIED and NEW

Both `run` and `chat` now use the SQLite store by default; `--ephemeral` selects the in-memory store.

- `aodev run PROMPT [--session ID | --last] [--title TEXT]` and `aodev chat [--session ID | --last]`:
  without `--session` a new session is created and its id printed to stderr; with it, the turn
  continues that session using its stored agent snapshot. `--last` selects the most recently updated
  session. `ID` may be a unique prefix. On a continued session `--backend` and `--max-steps` apply to
  that run only, and `--system-prompt` is rejected (exit code 2), because changing the prompt of an
  existing conversation silently would make its history misleading.
- `aodev sessions list [--limit N] [--agent ID] [--json]`: table of id, title, agent, message count,
  last update.
- `aodev sessions show ID [--full] [--json]`: header and messages; long content is truncated unless
  `--full`; tool calls and tool results are summarised.
- `aodev sessions rename ID TITLE`.
- `aodev sessions delete ID [--yes]`: asks for confirmation unless `--yes`.
- `aodev sessions export ID [--format json|markdown] [-o FILE]`: writes to stdout by default.
- `aodev db info`: database path, schema version, file size, session and message counts.
- `--json` output mirrors the domain dataclass fields; it is a convenience for scripting and not an
  API contract. Exit codes: 0 success, 1 runtime failure, 2 usage error including an unknown or
  ambiguous session reference. Data goes to stdout, diagnostics and the new session id to stderr.

### Tests

- Protocol contract tests for `SessionStore`, parametrised over the in-memory and SQLite
  implementations: create, get, ordered append, list with pagination and filter, title, delete,
  prefix resolution (unique, ambiguous, unknown), `expected_count` conflict, atomic append,
  unknown-session errors.
- SQLite specifics: data survives close and reopen; fresh database gets the current version; a newer
  version is refused; two connections appending concurrently trigger a conflict instead of
  interleaving; file mode is `0600`.
- Loop: `session_conflict` and `storage_error` end the turn with the right reasons; continuing a
  session puts earlier messages into the prompt.
- CLI via `CliRunner` with a temporary database: run, list, continue by full id, by prefix and with
  `--last`, show, rename, export in both formats, delete with and without `--yes`, ambiguous prefix,
  `--system-prompt` rejected on continue, `--ephemeral` leaves no file behind, `db info`.

### Repo and docs

- `AGENTS.md`: storage conventions (the schema is private to the Python implementation, migrations are
  mandatory for any schema change, no SQLite-specific types in protocols) and the session commands.
- Dependency: `aiosqlite` for `aodev-store`.

## Non-Goals

Persisting the event stream of turns (replay, resumable streams) and turn records; this will be
decided together with the HTTP API contract. Importing sessions, multi-user ownership and access
control, search across sessions, automatic title generation, retention or auto-purge, encryption at
rest, storing agents as independent resources (a snapshot per session is enough for now), message
metadata such as which backend or model produced a reply and token usage, and any non-SQLite store.

## Capabilities

### New Capabilities

- `session-storage`: the `SessionStore` protocol contract (create with agent snapshot, append with
  optimistic concurrency, paginated list, title, delete, id prefix resolution, close) and its errors
  (`SessionConflict`, `AmbiguousSessionId`, `StorageError`), plus the SQLite implementation and its
  migration policy.

### Modified Capabilities

- `agent-loop`: the `SessionStore` protocol signature changes (`create` takes the agent configuration,
  `append` takes `expected_count`), new errors (`SessionConflict`, `AmbiguousSessionId`,
  `StorageError`), and the loop maps `SessionConflict` to `TurnFailed(reason="session_conflict")` and
  `StorageError` to `TurnFailed(reason="storage_error")`.
- `stub-components`: the in-memory session store is updated to the new `SessionStore` protocol and
  stays available for tests and `--ephemeral` runs.
- `cli`: `run` and `chat` use the SQLite store by default with `--ephemeral` opting in to the
  in-memory store; new `--session`, `--last`, `--title`, `--db` and `--ephemeral` options; new
  `sessions` (list, show, rename, delete, export) and `db info` commands.

## Impact

- Code: `py/packages/{core,store,server}`.
- Docs/config: `AGENTS.md` (storage conventions and session commands), `.gitignore` (`data/`).
- Dependencies: `aiosqlite` for `aodev-store` (async SQLite access over the standard library).
- Breaking, internal to Python only: the `SessionStore` signature changes. The API contract
  (`api/`) is not affected.
- Unaffected: `api/`, `api/conformance/`, `rs/`, `web/`, `tools/`. The change stays single-host;
  ids and cursors remain opaque so a cluster can adopt a different store later.
