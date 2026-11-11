# Tasks

## 1. Core protocol, errors and loop (`aodev-core`)

- [x] 1.1 Rewrite `SessionStore` as `create(agent, title=None)`, `get`, `append(session_id, messages, expected_count=None)`, `list(limit, cursor=None, agent_id=None) -> Page[SessionSummary]`, `set_title`, `delete`, `resolve_id(prefix)`, `aclose`; add `SessionConflict`, `AmbiguousSessionId`, `StorageError` — verify the module imports and `SessionStore` is still a runtime-checkable protocol.
- [x] 1.2 Add unit tests for the new errors and the updated protocol shape — verify `uv run pytest py/packages/core/tests` passes.
- [x] 1.3 Update the loop to track the stored message count, pass it as `expected_count` on every append, and map `SessionConflict` → `TurnFailed(session_conflict)` and `StorageError` → `TurnFailed(storage_error)` — verify loop tests assert the two new failure reasons and that continuing a session puts earlier messages into the prompt.
- [x] 1.4 Add loop tests for `session_conflict` and `storage_error` turn endings — verify `uv run pytest py/packages/core/tests/test_loop.py` passes.

## 2. SQLite store (`aodev-store`)

- [x] 2.1 Add `aiosqlite` to `aodev-store` and run `uv sync` — verify `uv run python -c "import aiosqlite"` succeeds.
- [x] 2.2 Implement the `sessions` and `messages` schema, `PRAGMA user_version` migrations applied at open, WAL/foreign-keys/busy-timeout settings, and refusal of a newer schema with `StorageError` — verify a fresh database gets the current version and a newer version is refused.
- [x] 2.3 Implement `SqliteSessionStore` (create with agent snapshot, get, atomic append with expected_count, paginated list, set_title, delete, resolve_id, idempotent aclose) with file mode `0600` and directory `0700` — verify store tests pass for the SQLite implementation.
- [x] 2.4 Add SQLite-specific tests: data survives close and reopen, concurrent appends conflict instead of interleaving, file mode `0600` — verify `uv run pytest py/packages/store/tests` passes.

## 3. In-memory store update (`aodev-store`)

- [x] 3.1 Update `InMemorySessionStore` to the new `SessionStore` protocol (agent snapshot, expected_count, list, set_title, delete, resolve_id, aclose) — verify protocol contract tests pass for both the in-memory and SQLite implementations.
- [x] 3.2 Add protocol contract tests for `SessionStore` parametrised over both implementations covering create/get, ordered append, list pagination and filter, title, delete, prefix resolution (unique, ambiguous, unknown), expected_count conflict, atomic append, unknown-session errors — verify `uv run pytest py/packages/store/tests/test_store_contract.py` passes for both.

## 4. Server composition and configuration (`aodev-server`)

- [x] 4.1 Wire `aodev-server` to build the SQLite store by default and the in-memory store under `--ephemeral` — verify a run works offline against the stub backend with the default store.
- [x] 4.2 Add `[storage] path` to `aodev.toml` and database path precedence (`--db`, `AODEV_DB`, config, `data/aodev.db`) with parent-directory creation — verify a config test and `git check-ignore -v data/aodev.db`.
- [x] 4.3 Add `data/` to `.gitignore` — verify `git check-ignore -v data/aodev.db` reports the new rule.

## 5. CLI session management (`aodev-server`)

- [x] 5.1 Add `--session`, `--last`, `--title` to `run` and `--session`, `--last` to `chat`; reject `--system-prompt` with exit code 2 when continuing; print new session id to stderr — verify `CliRunner` tests: run, continue by full id, by prefix and with `--last`, `--system-prompt` rejected on continue.
- [x] 5.2 Add `aodev sessions list` (limit, agent, --json), `show` (--full, --json), `rename`, `delete` (--yes), `export` (json|markdown, -o) — verify `CliRunner` tests for each command, ambiguous prefix, ambiguous/unknown session exit code 2.
- [x] 5.3 Add `aodev db info` — verify `CliRunner` test for path, schema version, file size, session and message counts.
- [x] 5.4 Verify `--ephemeral` leaves no database file behind and exit codes 0/1/2 with data on stdout and diagnostics on stderr — verify `CliRunner` tests.

## 6. Integration verification

- [x] 6.1 Run `just py-lint` and `just py-test` — verify both pass.
- [x] 6.2 Update `AGENTS.md` with storage conventions and the session commands — verify the documented conventions match the implementation.
- [x] 6.3 Verify package layering (`aodev-core` imports no workspace package, web framework, DB driver or inference SDK) and that `git status` shows only the expected Python packages, `AGENTS.md`, `.gitignore` and this change directory — verify `git status` is clean of `api/`, `rs/`, `web/` changes.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived change status.
