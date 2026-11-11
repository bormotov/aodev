# Design

## Context

See `proposal.md` for motivation. The starting state: `SessionStore` in `aodev-core` offers
`create(session_id)`, `get(session_id)` and `append(session_id, messages)` returning `Session`;
`aodev-store` ships an in-memory `InMemorySessionStore`; `aodev-server` wires every run with that
in-memory store and `aodev run`/`aodev chat` always create a fresh session (`run-session` /
`chat-session`). Sessions vanish when the process exits. The loop reads `SessionNotFound` from the
store and maps it to `TurnFailed(session_not_found)`; messages are appended as they happen so a
failed turn keeps partial history.

Constraints that shape this design:

- `aodev-core` stays free of web frameworks, DB drivers and inference SDKs (AGENTS.md §5); nothing
  SQLite-specific leaks through the `SessionStore` protocol, ids and cursors remain opaque strings.
- The `SessionStore` signature change is breaking but internal to Python only; the API contract
  (`api/`) is untouched.
- A cluster will use a different store, so this design is single-host only and makes no scheduling
  or placement assumptions.
- Message timestamps cannot be backfilled later, so they are stored now even though domain `Message`
  does not yet expose them.

## Goals / Non-Goals

**Goals:**

- A durable `SqliteSessionStore` implementing the new `SessionStore` protocol, with migrations, so
  sessions outlive the process.
- The loop passes the stored message count as `expected_count` on every append and maps
  `SessionConflict` → `TurnFailed(session_conflict)` and `StorageError` → `TurnFailed(storage_error)`.
- The in-memory store is updated to the new protocol and remains the default for `--ephemeral` and
  tests.
- CLI session management (`sessions list/show/rename/delete/export`, `db info`) and the
  `--session`/`--last`/`--title`/`--db`/`--ephemeral` options on `run` and `chat`.
- Tests: protocol contract tests parametrised over in-memory and SQLite, SQLite-specific tests,
  loop failure-reason tests, CLI tests via `CliRunner` with a temporary database.

**Non-Goals:**

- Persisting the turn event stream or turn records (decided with the HTTP API contract).
- Importing sessions, multi-user ownership/access control, search, automatic title generation,
  retention, encryption at rest, agents as independent resources, backend/model metadata on messages.
- Any non-SQLite store; the cluster store is a separate change.

## Decisions

### SQLite via `aiosqlite`

Use `aiosqlite` (async API over the standard `sqlite3`) for `SqliteSessionStore`, added as a
dependency of `aodev-store` and imported when the store is constructed.

Alternative considered: the standard library `sqlite3` behind a dedicated worker thread. Rejected
because `aiosqlite` gives the async store interface the loop already expects with less custom
concurrency code, and the loop is async by default.

### Schema and migrations

Two tables: `sessions` (id, agent snapshot JSON, title, created_at, updated_at) and
`messages` (session_id, seq, role, content, tool_calls JSON, tool_call_id, created_at), keyed by
`(session_id, seq)`, with ON DELETE CASCADE from sessions. `PRAGMA user_version` tracks the schema
version; ordered migrations live in the package and run at open. A database newer than the code
knows is refused with `StorageError`. Timestamps come from the injected `Clock` (ISO 8601, UTC);
message timestamps are stored now for future use. The schema is private to the Python implementation
and not a cross-implementation contract.

Alternative considered: storing the agent as a reference rather than a snapshot. Rejected because a
snapshot keeps sessions self-contained and unaffected by later agent edits, matching the MVP need to
continue a session without the original command-line flags.

### Settings and transactions

At open: WAL journal mode, foreign keys on, busy timeout. Each `append` is one transaction with
sequence numbers assigned inside it. `create` also stores the agent snapshot in the same transaction
as the session row.

Alternative considered: autocommit per statement. Rejected because append atomicity (all messages or
none) and `expected_count` checking require a single transaction.

### File permissions

The database file is created mode `0600` and its parent directory `0700`, since it holds
conversations in plain text. The directory is created if missing. The file is not intended for
network filesystems.

### Loop changes

The loop tracks the message count of the loaded session and passes it as `expected_count` on every
`append`. `SessionConflict` yields `TurnFailed(reason="session_conflict")`; `StorageError` yields
`TurnFailed(reason="storage_error")`. Messages already appended are retained on a failed turn, as
before.

### CLI changes

`run` and `chat` use the SQLite store by default; `--ephemeral` selects the in-memory store. Database
path precedence: `--db`, `AODEV_DB`, `[storage] path` in `aodev.toml`, then `data/aodev.db` relative
to the working directory (parent created). New options `--session`, `--last`, `--title` on `run` and
`--session`, `--last` on `chat`; `--system-prompt` rejected (exit 2) when continuing. New
`sessions` group (`list`, `show`, `rename`, `delete`, `export`) and `db info`. `--json` mirrors
domain dataclass fields for scripting only. Data to stdout; diagnostics and new session id to
stderr.

### Configuration

Add a `[storage]` table to `aodev.toml` with a `path` key, parsed alongside the existing
`[[backends]]` table. Add `data/` to `.gitignore`.

## Risks / Trade-offs

[Schema evolution] Every schema change needs a migration and a test; migrations exist from version 1
so later changes never require deleting the database. Mitigation: ordered migrations applied at open,
newer schema refused with `StorageError`.

[Concurrent writers] SQLite serialises writes and `expected_count` prevents interleaving, but two
terminals continuing one session see `session_conflict` for the loser. This is intended behaviour,
documented in the spec.

[Agent snapshot vs reference] Sessions are self-contained, but agents edited later do not affect old
sessions. Revisit when agents become API resources.

[Single host only] SQLite fits the MVP; the cluster needs another store. Opaque ids/cursors and the
protocol boundary limit the migration cost.

## Migration Plan

1. Add `aiosqlite` to `aodev-store` and sync.
2. Update `SessionStore` protocol and errors in `aodev-core`.
3. Implement `SqliteSessionStore` with migrations, then update `InMemorySessionStore` to the new
   protocol.
4. Update the loop to pass `expected_count` and map the new failure reasons.
5. Wire the SQLite store into `aodev-server` (default) with `--ephemeral` opting in to in-memory.
6. Add the `sessions` and `db info` CLI commands and new options.
7. Add tests (protocol contract parametrised over both stores, SQLite specifics, loop, CLI), update
   `AGENTS.md` and `.gitignore`.
8. Run `just py-lint`, `just py-test`; verify layering and `git status`.

Rollback: because the database schema is private to this implementation, reverting the code and
deleting `data/aodev.db` returns to in-memory sessions. There is no cross-implementation data to
migrate.

## Open Questions

None deferred: all open questions from the proposal are resolved here as decisions (`aiosqlite`,
no system-prompt override flag, message metadata deferred to a separate change). If any of these
decisions changes the specs or task breakdown, revisit with the user before implementation.
