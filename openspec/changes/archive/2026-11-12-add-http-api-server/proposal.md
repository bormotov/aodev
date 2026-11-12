# Proposal

## Why

The HTTP contract and its conformance suite exist only on paper until an implementation passes them. This change delivers the Python single-host implementation of `api/openapi.yaml`: the first real consumer of the contract, the reference the WebUI is built against, and the baseline the Rust cluster is later compared with.

The central problem is the turn model the contract chose. A turn runs detached from any HTTP connection, its events can be re-read and resumed, and it can be cancelled explicitly. The current agent loop and CLI run a turn inside the caller's own coroutine; a runtime that owns turns, buffers their events and survives client disconnects does not exist yet and is the bulk of this change.

Done means `just conformance-py` — a live server started in conformance mode plus the suite from `api/conformance` — passes.

**Depends on:** `define-http-api-contract-v1` (contract and suite, applied) and `refine-message-model` (message shapes used by the contract). Until the latter is applied the contract freezes `content` as a plain string; this change implements against that shape and must not pre-empt the message-model change.

## What Changes

- **New HTTP server (`aodev-server`)**: Starlette on uvicorn, one process. Routes only; `api/openapi.yaml` stays the source of truth. New `aodev_server/api/` (app factory, routes, DTOs, mappers, problem responses), `aodev_server/runtime/` (turn runner, event buffer, composition) and `aodev_server/config.py` additions.
- **Generated request/response DTOs**: pydantic v2 models generated from `api/schemas/` and committed; domain dataclasses are mapped explicitly and never depend on pydantic. `aodev-tools api gen-models` generates; `api lint` fails when the committed models are stale.
- **Detached turn runner**: `start()` validates, rejects a busy session, resolves the backend, appends the user message, creates the turn record, starts a task and returns the `Turn` before the route answers `202`. A per-turn ordered event log with sequence ids lets any number of subscribers read and resume without blocking the turn.
- **Turn lifecycle**: terminal statuses `finished`/`failed`/`cancelled`; explicit cancellation that waits briefly and emits `turn.cancelled` itself; retention, eviction and `410 events_expired`; startup orphan marking (`server_restarted`) and shutdown (`server_shutdown`); one active turn per session enforced in memory and by a database partial unique index.
- **Core and store changes**: `AgentLoop.run` accepts the user `Message` plus an "already persisted" flag; new `Turn` domain record and `TurnStore` protocol; `SessionStore.list_messages` with an opaque cursor; SQLite `turns` table and `list_messages` via a schema migration; concurrency-safe store contract.
- **HTTP behaviour**: all contract operations; problem documents per error code; strict validation with offending fields; request size limit; `getSession` computes `active_turn_id`; `deleteSession` rejects a busy session; SSE with heartbeat, `Last-Event-ID` replay and `X-Request-ID`.
- **Auth and cross-origin**: constant-time bearer comparison; default loopback bind; refusal to bind a non-loopback address without a token; configurable CORS. TLS is out of scope.
- **Logging**: `aodev serve` configures the shared logger once, routes uvicorn's stdlib records into loguru and logs one line per request without bodies or query strings.
- **Configuration and CLI**: `[server]` table in `aodev.toml`; `aodev serve [--host] [--port] [--config] [--db] [--log-file] [--log-level] [--verbose] [--conformance]`; `just serve` and `just conformance-py`.
- **Contract amendments (additive, in `api/` first)**: failure reasons `event_limit_exceeded` and `server_shutdown`; problem codes `not_found`, `method_not_allowed`, `payload_too_large` and `unsupported_media_type`; the rule that `title: null` clears a title.

## Capabilities

### New Capabilities

- `http-api-server`: the single-host ASGI implementation of the contract — request handling, DTO mapping, problem responses, the detached turn runner and event stream, authentication, server configuration and process lifecycle.

### Modified Capabilities

- `agent-loop`: the loop accepts a caller-supplied user `Message` and knows whether it is already persisted; the domain gains the `Turn` record and the `TurnStore` interface.
- `session-storage`: message listing with an opaque cursor, durable turn records, a schema migration, the one-active-turn constraint and concurrency-safe use by many tasks.
- `cli`: a new `serve` command with its options and conformance mode.
- `logging`: server startup and per-request records, and routing uvicorn's standard-library logs through the shared logger.
- `http-api-contract`: additive failure reasons, problem codes and the `title: null` merge-patch rule.

## Impact

- New code: `py/packages/server/src/aodev_server/{api,runtime}/`, `py/packages/server/src/aodev_server/config.py` additions, generated DTOs, server tests.
- Modified code: `py/packages/core` (`loop.py`, `domain.py`, `protocols.py`, `events.py`), `py/packages/store` (SQLite migration, `list_messages`, `TurnStore`, in-memory counterparts), `py/packages/server/cli.py` and wiring, `tools/`, `api/`, `docs/aodev.example.toml`, `AGENTS.md`, `justfile`.
- Dependencies: `starlette`, `uvicorn`, `pydantic` (v2) for `aodev-server`; `datamodel-code-generator` for the dev tooling package.
- **BREAKING (Python-internal only):** the signature of `AgentLoop.run` changes. The HTTP surface stays additive-only within `v1`.
- `uv.lock` and the workspace environment change.
