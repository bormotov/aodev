# Tasks

## 1. Contract amendments and tooling

- [x] 1.1 Add problem codes `not_found`, `method_not_allowed`, `payload_too_large` and `unsupported_media_type` to `api/schemas/problem.json` and the `Problem` schema in `api/openapi.yaml`; verify with `just api-lint`.
- [x] 1.2 Add an optional `errors` array to the `Problem` schema and update `api/examples/problem.example.json`; verify the example validates and `just api-lint` passes.
- [x] 1.3 Document `event_limit_exceeded` and `server_shutdown` as turn failure reasons in `api/openapi.yaml` and `api/CONVENTIONS.md`; verify `just api-lint`.
- [x] 1.4 Document in `api/openapi.yaml` that `title: null` clears a title and that `createSession` defaults `max_steps` to 8 when omitted; verify `just api-lint` and that the conformance requests still validate.
- [x] 1.5 Add `aodev-tools api gen-models` to `tools/`, invoking `datamodel-code-generator` over `api/schemas/` with deterministic flags into `py/packages/server/src/aodev_server/api/models/`; verify running it twice produces byte-identical output.
- [x] 1.6 Extend `aodev-tools api lint` to regenerate the DTOs to a temporary directory and fail on any difference from the committed models; verify by editing one schema, observing the failure, then restoring it.
- [x] 1.7 Declare `jsonschema` in `api/conformance/pyproject.toml`; verify `uv sync --package aodev-conformance --frozen` installs it and `pytest api/conformance --collect-only` succeeds.

## 2. Dependencies and package layout

- [x] 2.1 Add `starlette`, `uvicorn` and `pydantic` v2 to `aodev-server` with `uv add --package aodev-server`; verify `uv sync` succeeds and the packages import.
- [x] 2.2 Add `datamodel-code-generator` to `aodev-tools` with `uv add --package aodev-tools`; verify `uv run --package aodev-tools aodev-tools api --help` still works.
- [x] 2.3 Create `aodev_server/api/` and `aodev_server/runtime/` packages with `__init__.py` and a models subpackage placeholder; verify they import in a test.

## 3. Generated DTOs and mapping

- [x] 3.1 Generate and commit the DTO models for problem, backend, info, session, message, turn and event; verify the files exist and `just api-lint` reports no staleness.
- [x] 3.2 Implement explicit mappers from domain objects to DTOs and back for every resource; verify mapper unit tests cover each field, including omitted optional fields.
- [ ] 3.3 Add DTO round-trip tests that load every file in `api/examples/`, parse it into the model and dump it back; verify every example round-trips without changing its validated fields.
- [ ] 3.4 Implement boundary helpers for RFC 3339 `Z` timestamps, base64url cursor encoding/decoding and identifier validation; verify unit tests cover microseconds, offset conversion, cursor round-trip and invalid inputs.
- [ ] 3.5 Add a test that the response models forbid unknown fields and that request models reject an unknown field; verify the test fails if `extra` is relaxed.

## 4. Core loop and domain changes

- [x] 4.1 Extend `AgentLoop.run` to accept a caller-supplied user `Message`, an `already_persisted` flag and an optional `turn_id`, keeping the current behaviour when they are omitted; verify loop tests cover both paths and the CLI call site still passes.
- [x] 4.2 Persist the assistant message before emitting the aggregated response event and include that stored `Message` in the event; verify event-order tests still pass and the response event carries the stored id.
- [x] 4.3 Add the failure reasons `event_limit_exceeded`, `server_shutdown` and `server_restarted` to the turn failure vocabulary; verify enum and serialization tests.
- [x] 4.4 Add the `Turn` domain record and the `TurnStore` protocol (create, finish, get, active for session, mark orphans) in `aodev-core`; verify protocol conformance tests with a fake implementation.
- [x] 4.5 Extend the `SessionStore` protocol with `list_messages` and change `append` to return the stored messages with identifiers and timestamps; update core fakes and verify the core test suite.
- [x] 4.6 Add a `created_at` timestamp to the stored message representation without breaking existing loop history use; verify domain and loop tests.

## 5. Store implementation

- [x] 5.1 Add migration 2 that adds `messages.id` and backfills it as `session_id || '-' || seq`; verify a test upgrades a schema-1 database and keeps message order and content.
- [x] 5.2 Add the `turns` table, its foreign key and the partial unique index on running turns in the same migration; verify a test inserts two running turns for one session and sees the second rejected.
- [x] 5.3 Persist message ids and timestamps on append and return the stored messages; verify SQLite and in-memory contract tests assert identical ids before and after reopen.
- [x] 5.4 Implement `list_messages` with a sequence keyset cursor in the SQLite and in-memory stores; verify ascending pages, cursor resume, last-page null cursor and unknown-session error.
- [x] 5.5 Implement `TurnStore` for SQLite over the new table, including a conditional finish and active-turn lookup; verify turn creation, finishing, fetching and reopen.
- [x] 5.6 Implement the in-memory `TurnStore` counterpart with the same contract; verify the shared turn-store contract test passes for both implementations.
- [x] 5.7 Implement orphan markation for both stores; verify running turns become failed and terminal turns are untouched.
- [x] 5.8 Add a concurrency test that shares one store instance across many tasks; verify every completed append is stored once and conflicts surface as the documented error.
- [x] 5.9 Extend the store contract tests for `list_messages`, message-id durability, turn records and concurrent use; verify `uv run pytest py/packages/store`.
- [x] 5.10 Keep `aodev db info` accurate for schema version 2; verify its test reports the new version and existing counts.

## 6. Shared composition and conformance backend

- [x] 6.1 Extract a shared composition function that builds backends, store, memory, tools, clock/ids and turn store; refactor `build_graph` to use it; verify existing CLI and wiring tests.
- [x] 6.2 Implement the `conformance` inference backend (two-part echo, `/tool`, `/fail`, `/slow`); verify backend tests cover each profile branch and cancellation.
- [x] 6.3 Add a permissive tool registry for conformance mode that resolves any requested tool name; verify a `/tool anything value` turn produces a call, a result and a final reply.
- [x] 6.4 Implement conformance-mode service construction with a temporary database and cleanup; verify the directory is removed after shutdown.

## 7. Turn runner and event log

- [x] 7.1 Implement the append-only per-turn event log with increasing sequence ids, subscriber positions and condition-based waiting; verify tests for ordering, replay from a position and a slow subscriber not delaying the producer.
- [x] 7.2 Implement the core-event to API-event mapper with turn-id injection and the terminal `turn` resource; verify a test maps every core event type and rejects omitted required fields.
- [x] 7.3 Implement `TurnRunner.start` in the designed order with the active-turn map and the database backstop; verify tests for the 202 payload, busy session, unknown session, unknown backend, backend override and conflict.
- [x] 7.4 Start one task per turn that consumes the loop, updates the turn record and appends the terminal event; verify a finished turn, a failed turn and a backend failure end with exactly one terminal event.
- [x] 7.5 Implement cancellation with a bounded wait and an idempotent result; verify cancelling a running turn, cancelling during a backend stream and cancelling a finished turn, and that partial assistant text is not stored.
- [x] 7.6 Implement retention, eviction and the janitor with an injected clock; verify a terminal turn expires after the retention period, the retained-turn cap evicts oldest first and expired requests report `events_expired`.
- [x] 7.7 Enforce the per-turn event cap and fail the turn with `event_limit_exceeded`; verify a producer that exceeds the cap produces the failure and no silent loss.
- [x] 7.8 Implement startup orphan marking and graceful shutdown; verify a stored running turn becomes `server_restarted` and an in-flight turn becomes `server_shutdown` within the grace period.
- [x] 7.9 Verify the runner suite covers unknown backend, overrides, multiple subscribers and a stalled subscriber; run `uv run pytest py/packages/server/tests/test_runner.py`.

## 8. HTTP application and routes

- [x] 8.1 Build the ASGI application factory, lifespan startup/shutdown and `/v1` mount; verify an in-process `getInfo` request returns 200 with the contract fields.
- [x] 8.2 Implement problem responses and handlers for domain errors, validation, unmatched routes, wrong methods and unexpected failures; verify each path returns the mapped code and no internal detail.
- [x] 8.3 Add middleware for `X-Request-ID`, bearer authentication, request-size limits, content-type checks and CORS; verify tests for echo/generation, `401` with `WWW-Authenticate`, `413`, `415` and opt-in preflight.
- [x] 8.4 Implement `getInfo`, `listBackends`, `getBackend` and `checkBackend`; verify public access, `backend_not_found` and a readiness result.
- [x] 8.5 Implement `createSession`, `listSessions`, `getSession`, `updateSession` and `deleteSession`, including `active_turn_id`, `title: null`, the `Location` header and busy-delete `409`; verify in-process tests.
- [x] 8.6 Implement `listMessages` with ascending order, limit/cursor and `session_not_found`; verify every item validates against the message schema and carries `created_at`.
- [x] 8.7 Implement `createTurn`, `getTurn` and `cancelTurn`, including exactly-one-of `text`/`content`, overrides, `Location`, `turn_not_found` for unknown turns under an unknown session and idempotent cancel; verify in-process tests.
- [x] 8.8 Implement `streamTurnEvents` with SSE framing, heartbeat, `Last-Event-ID` replay, terminal close and the no-buffering headers; verify tests with a fast injected heartbeat and an expired position returning `410`.
- [x] 8.9 Implement request validation with generated DTOs and map offending fields into the problem `errors` member; verify unknown fields, bad limit, bad identifiers and malformed JSON all return `400 validation_error`.
- [x] 8.10 Verify the in-process API suite covers every operation and every problem code; run `uv run pytest py/packages/server/tests/test_api.py`.

## 9. Server configuration and safety

- [x] 9.1 Extend configuration parsing with the `[server]` table and the resolved settings object; verify option beats environment beats file beats default for each setting.
- [x] 9.2 Implement token loading from the configured environment variable and constant-time comparison; verify valid, missing and wrong tokens, and that `getInfo` stays public.
- [x] 9.3 Implement bind validation and refusal for non-loopback binds without a token, including conformance mode; verify the process exits 2 without binding.
- [x] 9.4 Implement opt-in CORS with the documented request and exposed headers; verify unconfigured origins are not allowed.
- [x] 9.5 Update `docs/aodev.example.toml` with a documented `[server]` section and verify every key in the example parses without changing current defaults.
- [x] 9.6 Verify configuration and safety tests with `uv run pytest py/packages/server/tests/test_server_config.py`.

## 10. CLI, logging and documentation

- [x] 10.1 Add `aodev serve` with `--host`, `--port`, `--config`, `--db`, `--log-file`, `--log-level`, `--verbose` and `--conformance`; verify CLI tests for option parsing, config errors exiting 2 and conformance mode selecting a temporary database.
- [x] 10.2 Start uvicorn programmatically with its own logging disabled and route stdlib records into loguru; verify a test asserts one file record per event and no duplicate handler output.
- [x] 10.3 Add the per-request log record with method, route template, status, duration and request id; verify no body, query string or token appears above `DEBUG`.
- [x] 10.4 Document the server in `AGENTS.md` (commands, single-process rule, contract-first requirement, `just api-lint` and `just conformance-py` for API changes); verify the documented commands match the recipes.

## 11. Integration and completion gate

- [x] 11.1 Add `just serve` and verify it starts the server with the project configuration and stops on interrupt.
- [x] 11.2 Add `scripts/conformance_py.py` that picks a free loopback port, starts `aodev serve --conformance`, waits for readiness and runs the conformance suite; verify the script exits non-zero when the suite fails.
- [x] 11.3 Add `just conformance-py` and correct the `just conformance` comment and base-URL convention to include `/v1`; verify the comment matches the tests.
- [x] 11.4 Run `just conformance-py` against a live server and verify every test in `api/conformance` passes.
- [x] 11.5 Run `just py-lint`, `just py-test` and `just api-lint`; verify all pass with no warnings introduced by this change.
- [x] 11.6 Update `AGENTS.md` and `docs/` wherever the server changes the layout, commands or rules; verify `AGENTS.md` names the new packages, dependency directions and the conformance gate.

## Workflow follow-up

- Confirm `refine-message-model` is applied, or that the frozen string `content` shape still matches the contract, before starting implementation.
- Archive the change after review and a passing conformance run.
- Verify the archived change and the synced main specs.
