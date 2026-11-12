# Design

## Context

See `proposal.md` for motivation and `specs/` for the required behaviour.

Current state, confirmed by reading the code:

- `AgentLoop.run(agent, session_id, user_input: str)` creates the user message and turn id itself, appends the message, and yields events through a single-consumer async generator. Closing that generator cancels the backend and keeps only already-appended messages.
- `SessionStore` has `create`, `get`, `append`, `list`, `set_title`, `delete`, `resolve_id`, `aclose`. `get` returns the whole history; there is no message pagination and no turn store.
- `SqliteSessionStore` is schema version 1: `sessions` and `messages` tables only. Each operation opens its own `aiosqlite` connection. Message ids are not stored; reads synthesize `session_id-seq`. Timestamps are stored as `isoformat()` with `+00:00`.
- `aodev_server` is a Typer CLI (`run`, `chat`, `sessions`, `db`, `backends`, `hf`) plus backend configuration and a CLI-oriented `build_graph`. There is no HTTP layer.
- `aodev-tools` already owns API linting and is the natural home for DTO generation.
- The contract and conformance suite are in place. Both `httpx` and `pydantic` are already in the environment; `starlette` and `uvicorn` are not.

## Goals / Non-Goals

**Goals:**

- A single-process ASGI server that passes `api/conformance` when started in conformance mode.
- A turn runtime that owns turns independently of HTTP connections and supports replay, cancellation, retention and restart reconciliation.
- DTOs generated from the contract, with the domain kept free of pydantic and of HTTP concepts.
- Composition shared with the CLI so both commands see the same backends and database.
- A safe by default deployment: loopback bind, opt-in bearer auth, no cross-origin access unless configured.

**Non-Goals:**

- Multiple workers, shared turn state across processes, or any cluster placement.
- Persisting events, idempotency keys, rate limiting, metrics/tracing, TLS, hot reload.
- Serving the OpenAPI document or an explorer; the CLI becoming an API client; WebUI work.
- Changing the message model (that is `refine-message-model`) or pre-empting its typed content parts.

## Decisions

### Starlette on uvicorn, not FastAPI or Litestar

The contract is the source of truth. FastAPI generates its own OpenAPI document, which would immediately compete with `api/openapi.yaml`; keeping two schemas in sync is a permanent source of drift. Starlette exposes routing, middleware, lifespan and streaming with no schema of its own and is already the ASGI layer under the tools in the environment. Litestar has the same objection as FastAPI plus a smaller ecosystem here.

We therefore write routes by hand, generate DTOs from `api/schemas/`, and keep response construction explicit.

### Generated pydantic v2 DTOs, committed, with a staleness gate

`aodev-tools api gen-models` runs `datamodel-code-generator` over `api/schemas/*.json` into `py/packages/server/src/aodev_server/api/models/`, using deterministic flags (`--disable-timestamp`, pydantic v2 base model, standard collections, union operator). The directory is committed and marked generated.

Alternatives:

- Traditional request handling validated directly with `jsonschema`: one less dependency, but no typing, no ergonomic field access, and error paths become hand-written for every operation.
- Hand-written pydantic models: fastest to start and guaranteed stale.
- Generating from OpenAPI instead of the JSON Schemas: the operations contain inline schemas that would duplicate the standalone schema files; generating only from `api/schemas/` keeps one source per payload.

The generated models set `extra="forbid"`, which gives strict request bodies. Response models are serialized explicitly with the fields the contract requires, so optional-but-null fields are emitted deliberately rather than by `exclude_none` accidents. `api lint` regenerates to a temporary directory and fails on any byte difference.

### Domain-to-DTO mappers, never pydantic in the domain

Each resource has a pair of explicit functions (`turn_to_dto`, `message_to_dto`, `dto_to_agent_config`, ...). This keeps `aodev-core` free of pydantic and web concepts, and makes the few shape differences visible:

- API `Session` includes `created_at`, `updated_at`, `message_count` and `active_turn_id`; the domain `Session` does not. The HTTP layer combines the stored summary with the runner's active turn.
- API timestamps end in `Z`; stored values end in `+00:00`. One boundary formatter emits RFC 3339 with `Z` and sub-second precision.
- API cursors match `^[A-Za-z0-9_-]{1,128}$`; the store's session cursor contains `|`, `:` and `+`. The HTTP layer base64url-encodes the store cursor and decodes it on the way in.

### Detached runner: task + append-only event log, not queues

`TurnRunner` is the only owner of turn lifetime. `start()`:

1. Takes a per-process `asyncio.Lock` around the active-turn map.
2. Resolves the session (`session_not_found`) and the effective agent/backends (`backend_not_found`).
3. Rejects when the session already has an active turn (`session_busy`, carrying its id).
4. Generates the turn id and the user message id, and inserts the turn record as `running`.
5. Appends the user message with the session's expected count. A conflict marks the turn failed and maps to `409 session_conflict`.
6. Registers the turn and its event log, starts an `asyncio.Task` that consumes `AgentLoop.run`, and returns the turn.

The route then answers `202`. The database partial unique index on running turns is the backstop for a second process or a bug in the map.

Each turn owns a `TurnEventLog`: an append-only list of `(seq, api_event)` envelopes (seq 1, 2, 3, ...) plus an `asyncio.Condition`. `append` only appends and notifies. A subscriber remembers a position and, in its own loop, reads everything after it or waits for growth with a timeout for the heartbeat. A slow or stalled client therefore cannot block the turn and needs no queue. Retention is a timestamp on the log; a janitor task (and a synchronous `sweep()` used by tests with an injected clock) drops logs past `event_retention_seconds`, capped by `max_retained_turns` oldest-first.

Alternatives:

- Starlette `BackgroundTasks`: response-scoped and not addressable by turn id.
- One `asyncio.Queue` per subscriber: requires fan-out, backpressure decisions and a queue per client; the shared log is simpler and gives replay for free.
- Persisting events: explicitly out of contract scope; only the turn record is durable.

### Turn identity and input move into the caller

To answer `202` with both ids, the runner must own them before the loop runs. Two small core changes:

- `AgentLoop.run(agent, session_id, user_message: Message, *, already_persisted: bool, turn_id: str | None = None)`. The runner passes its generated turn id and the pre-persisted message with `already_persisted=True`. The CLI keeps passing a string path or the loop-created message.
- The loop constructs and persists the assistant message **before** emitting the response event, and that event carries the stored `Message` in addition to the completion. The observable event order is unchanged (`ModelRequested`, deltas, `ModelResponded`), but the HTTP mapper can now produce the contract's `message` field with the stored id. If the append fails, no response event is emitted and the turn fails.

The core still generates ids when not told otherwise, so the CLI is unaffected beyond the call site.

### Message ids and timestamps are persisted

`append` returns the stored messages (with ids), and `list_messages` returns messages with ids, roles, content, tool calls, tool call id and `created_at`. SQLite migration 2 adds a `messages.id` column, backfilled as `session_id || '-' || seq` for existing rows, and the in-memory store tracks timestamps. This is what makes `user_message_id` in `202` agree with `listMessages`, and it gives `created_at` for every listed message.

`list_messages(session_id, limit, cursor)` uses a keyset on `seq`; the cursor is the last returned sequence (digits already match the contract pattern).

### Turn persistence and the active-turn constraint

Migration 2 also creates `turns`:

- `id` primary key, `session_id`, `status`, `reason`, `error_kind`, `detail`, `backend_id`, `input_message_id`, `started_at`, `finished_at`.
- `CREATE UNIQUE INDEX turns_one_running ON turns(session_id) WHERE status = 'running'`.
- Foreign key to `sessions` with `ON DELETE CASCADE`; deleting a session removes its turns.

The `TurnStore` protocol stays opaque: `create`, `finish`, `get`, `active_for_session`, `mark_orphans`. `finish` is a single conditional update, so double-finishing is harmless. `mark_orphans` updates every `running` row to `failed` with the supplied reason and finish time.

### Cancellation, restart and shutdown

- `cancelTurn` cancels the task and waits up to `cancel_wait_seconds`. The loop propagates `CancelledError`; the runner then marks the turn `cancelled`, appends the terminal `turn.cancelled` event itself and closes the log. A terminal turn is returned unchanged.
- Startup calls `mark_orphans(now, "server_restarted")` before opening the listener.
- Shutdown sets an accepting flag, cancels active tasks, waits `shutdown_grace_seconds`, marks remaining turns failed with `server_shutdown`, stops the janitor and closes backends. If a backend ignores cancellation the process still exits after the grace period; the turn is recorded as failed.
- The contract's `turn.failed` is used for shutdown rather than `turn.cancelled` because the user did not request cancellation.

### Event translation and heartbeats

Core events map one-to-one onto contract types; the mapper injects the owning turn id (only `TurnStarted` carries one in core) and omits core-only payloads the contract forbids:

| Core | API |
|---|---|
| `TurnStarted` | `turn.started` |
| `MemoryRecalled` | `memory.recalled` (no record payload) |
| `ModelRequested` | `model.requested` with `step` |
| `ModelDelta` | `model.delta` with `step`, `part: "text"`, `text` |
| `ModelResponded` | `model.responded` with `step` and the stored `message` |
| `ToolCalled` | `tool.called` with `tool_call` |
| `ToolReturned` | `tool.returned` with `tool_call_id` and `tool_result` |
| `TurnFinished` | `turn.finished` with the updated `turn` |
| `TurnFailed` | `turn.failed` with the updated `turn` |

The SSE response is an async generator: wait for the next envelope with a timeout equal to the heartbeat interval; on timeout yield `: heartbeat`; when the terminal event has been sent, close. Headers are `Cache-Control: no-store` and `X-Accel-Buffering: no`. `Last-Event-ID` is parsed as an integer; a position that predates the retained log or is malformed returns `410 events_expired`. The interval is injectable so tests do not wait fifteen seconds.

### Error mapping and validation

Domain exceptions map to problem documents: `SessionNotFound` and `BackendNotFound` to their codes, `SessionConflict` to `409`, ambiguity to `404` with the not-found code (HTTP has no prefix concept), validation to `400` with an `errors` list, and anything unexpected to `500 internal_error` with the detail only in the log. Starlette's unmatched-route and method handlers are overridden to emit `not_found` and `method_not_allowed`.

Request bodies are validated against generated models. `createTurn` adds a model-level check for exactly one of `text`/`content`. `updateSession` accepts both `application/merge-patch+json` and `application/json` (the conformance client sends the latter) and treats `title: null` as clearing. `createSession` defaults `max_steps` to eight when omitted, matching the conformance suite and the CLI.

A small ASGI middleware enforces `max_request_bytes` from `Content-Length` and by counting streamed bytes, returning `413` before the body is buffered.

### Authentication, bind safety and CORS

Auth is middleware: public paths are `/v1/info` and `/v1/backends*`; every other `/v1` path requires `Authorization: Bearer <token>` when a token is configured. The comparison uses `hmac.compare_digest`. Missing or wrong gives `401` with `WWW-Authenticate: Bearer` and `code: unauthorized`.

`aodev serve` validates the bind address before calling `uvicorn.run`: loopback addresses (`127.0.0.1`, `::1`, `localhost`) are always allowed; anything else requires a token, otherwise exit 2. Conformance mode requires loopback regardless.

CORS middleware is added only when `cors_origins` is non-empty, with `allow_headers=["Authorization", "Content-Type", "Last-Event-ID"]` and `expose_headers=["Location", "X-Request-ID"]`.

### Shared composition and conformance mode

A new `aodev_server/composition.py` builds the services both entry points need: loaded backends, session store, memory, tools, clock/ids and turn store. `build_graph` remains a thin CLI adapter over it. The server builds one set of services at startup and shares it across requests; it does not re-instantiate backends per request.

Conformance mode:

- Uses a `TemporaryDirectory` holding the SQLite database, removed on shutdown.
- Adds a `ConformanceBackend` under id `conformance`: echoes the last user text in at least two deltas, turns `/tool <name> <rest>` into one `ToolCallChunk`, raises `BackendError` on `/fail`, and sleeps until cancelled on `/slow`.
- Uses a permissive tool registry that resolves any requested tool name to a stub, because the profile allows arbitrary names.
- Refuses a non-loopback bind.

### Logging

`aodev serve` calls `setup_logging` once. Uvicorn is started with `log_config=None` and `access_log=False`; an `InterceptHandler` on the root stdlib logger forwards records to loguru, so there are no duplicate handlers. Request logging is middleware around the router, using the matched route template (not the raw path), and never logs bodies, query strings or headers.

### Retry and readiness for the just recipe

`just conformance-py` delegates to `scripts/conformance_py.py`: pick a free loopback port, launch `aodev serve --conformance` with a temporary log file, poll `/v1/info` until ready or a timeout, run `uv run --package aodev-conformance pytest api/conformance` with `CONFORMANCE_BASE_URL=http://127.0.0.1:<port>/v1`, then terminate and report. `just conformance` keeps working against an already-running server; its comment and the base-URL convention are corrected to include `/v1`.

### Dependencies

`starlette`, `uvicorn` and `pydantic` v2 go into `aodev-server` (pydantic is currently only transitive). `datamodel-code-generator` goes into `aodev-tools`. `jsonschema` must be declared by `aodev-conformance` because the tests import it; today it works only through the shared environment.

## Risks / Trade-offs

- **Event memory** → all events of a running turn are kept. The per-turn cap fails the turn with `event_limit_exceeded`; the retained-log cap bounds terminal turns. A turn that outgrows the cap fails visibly instead of losing events.
- **Cancellation latency depends on the backend** → llama.cpp stops at the next token and cannot interrupt long prompt evaluation. `cancelTurn` returns after the bounded wait even if the turn is still running; the contract permits observing the final state.
- **CLI and server share one database** → a turn started by the CLI in another process is invisible to the runner's in-memory map. The loser of a race gets `session_conflict`; the unique index only guards turns created through the server. This is accepted optimistic concurrency.
- **Generated DTOs drift** → the byte-for-byte regeneration check in `api lint` is the gate; generation flags are pinned so output is deterministic.
- **Backend ids are unrestricted in `backend-config` but patterned in the HTTP contract** → the server validates configured ids at startup and refuses an out-of-pattern id with exit 2. This is stricter than `backend-config`; aligning the two specs is follow-up work, not silently changed here.
- **Native `EventSource` cannot send an `Authorization` header** → the WebUI will read the stream with `fetch`. A constraint for the WebUI change, not for this one.
- **Reverse proxy buffering** → the no-buffering headers help; proxy configuration is outside this repository.
- **`refine-message-model` is not applied** → the contract currently freezes `content` as a plain string. This change implements that shape; if the message model lands first, the mapper and DTO tasks must be re-read against the new shape rather than assumed.
- **`server_shutdown` and `server_restarted` extend the core reason vocabulary** → clients must tolerate unknown reasons; the API already requires that.

## Migration Plan

1. Land the additive contract amendments in `api/` and regenerate examples/validation before server code.
2. Add the `turns` DTO/schema support and generated models; `api lint` must pass.
3. Ship SQLite migration 2. It is additive: `messages.id` is backfilled and `turns` is created. Opening a newer database still fails with `StorageError`; downgrading requires restoring a backup, so release notes say to copy `data/aodev.db` before upgrading.
4. Add `[server]` defaults; existing `aodev.toml` files without the table keep working.
5. Implement the core/store changes, then the runner, then routes, then the CLI command.
6. Add `just serve` and `just conformance-py`; the completion gate is a passing conformance run.
7. Rollback: stop the server and restore the database backup; code rollback to the previous revision reads schema 2 only if the previous code is taught to tolerate it, so restoring the backup is the supported path.

## Open Questions

- Should `backend-config` be amended in a follow-up to require HTTP-safe backend identifiers, or should the contract widen its pattern? The server takes the strict path for now; the specs should eventually agree.
- Should the message model change alter how `created_at` is carried (on `Message` versus a store-specific record)? This design adds the timestamp at the store boundary; `refine-message-model` may supersede that choice.
