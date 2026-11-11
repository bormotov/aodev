# Tasks

## 1. Contract conventions and schemas (`api/`)

- [x] 1.1 Write `api/CONVENTIONS.md` documenting base path `/v1`, JSON-in-UTF-8 (except SSE), opaque identifier pattern `^[A-Za-z0-9_-]{1,128}$`, RFC 3339 UTC timestamps with `Z`, pagination (`limit` 1-200, default 50, opaque `cursor`, `{items, next_cursor}`), additive-only evolution in `v1`, strict request bodies (`additionalProperties: false`), RFC 9457 problem+json errors with `code`, and node-agnosticism — verify the document is complete and internally consistent.
- [x] 1.2 Write shared JSON Schemas (2020-12) under `api/schemas/` for messages, turns, sessions, backends, events and problem documents — verify each schema is valid JSON Schema 2020-12.
- [x] 1.3 Add one validated example per schema under `api/examples/` — verify each example validates against its schema.

## 2. OpenAPI contract (`api/openapi.yaml`)

- [x] 2.1 Write `api/openapi.yaml` (OpenAPI 3.1) replacing the stub, with operations `getInfo`, `listBackends`, `getBackend`, `checkBackend`, `createSession`, `listSessions`, `getSession`, `updateSession`, `deleteSession`, `listMessages`, `createTurn`, `getTurn`, `streamTurnEvents`, `cancelTurn`, each with an `operationId` — verify every `$ref` resolves and every operation has an `operationId`.
- [x] 2.2 Model the turn lifecycle in `openapi.yaml`: `createTurn` returns 202 with a `Turn` and `Location` header; `streamTurnEvents` uses `text/event-stream`; `cancelTurn` is idempotent; `createTurn` on a busy session returns 409 `session_busy`; a turn ends in exactly one terminal status — verify the schema expresses these statuses and codes.
- [x] 2.3 Model the event stream in `openapi.yaml`: SSE framing (`event:`, `id:`, `data:`), heartbeat, resumption via `Last-Event-ID`, `410 events_expired`, and event types (`turn.started`, `memory.recalled`, `model.requested`, `model.delta`, `model.responded`, `tool.called`, `tool.returned`, `turn.finished`, `turn.failed`, `turn.cancelled`) — verify the schema documents these event types.
- [x] 2.4 Model security: HTTP bearer scheme and `401` problem document; note token enforcement is deployment-specific — verify the security scheme is declared.

## 3. Conformance suite (`api/conformance/`)

- [x] 3.1 Write conformance tests for info and capabilities (`getInfo` reports version, implementation, capabilities; core capabilities are mandatory) — verify tests collect against `api/conformance/tests/conftest.py` base_url fixture.
- [x] 3.2 Write conformance tests for session CRUD with pagination (create 201, list newest-updated first with `limit`/`cursor`, get, patch title only, delete 204) — verify tests collect.
- [x] 3.3 Write conformance tests for messages listing (ascending, cursor-paginated) — verify tests collect.
- [x] 3.4 Write conformance tests for a full turn: event order (`turn.started` → ... → terminal), persisted messages readable via `listMessages` — verify tests collect.
- [x] 3.5 Write conformance tests for tool turn, failed turn, cancellation, busy session (`409 session_busy`) — verify tests collect.
- [x] 3.6 Write conformance tests for reconnection with `Last-Event-ID` and `events_expired` (`410`) — verify tests collect.
- [x] 3.7 Write conformance tests for problem documents for each error code, strict request validation (unknown field → 400), unknown ids (`404`), and bearer token handling when a token is configured — verify tests collect.
- [x] 3.8 Document the conformance backend profile in `api/` (deterministic `conformance` backend id: echoes last user message in at least two `model.delta` events; `/tool <name> <rest>`; `/fail`; `/slow`) — verify the document describes the profile completely.

## 4. Contract lint tooling (`aodev-tools`)

- [x] 4.1 Add dev dependencies to `tools/pyproject.toml`: `openapi-spec-validator`, `jsonschema`, `pyyaml` — verify `uv sync` installs them and `aodev-tools` imports.
- [x] 4.2 Implement `aodev-tools api lint` command: validates `openapi.yaml` is OpenAPI 3.1, every `$ref` resolves, every example validates against its schema, and every conformance `operationId` exists — verify `uv run aodev-tools api lint` passes against the contract.

## 5. justfile and AGENTS.md

- [x] 5.1 Add `api-lint` recipe to `justfile` (run `uv run --package aodev-tools aodev-tools api lint`) — verify `just api-lint` runs.
- [x] 5.2 Update `AGENTS.md` with contract-first rules: additive changes only within `v1`, a breaking change needs a new version, `just api-lint` must pass — verify the documented rules match the implementation.

## 6. Validation

- [x] 6.1 Run `just api-lint` and verify the contract passes — verify `just api-lint` exits 0.
- [x] 6.2 Run conformance test collection without a server and verify tests skip gracefully (no `CONFORMANCE_BASE_URL`) — verify `uv run --package aodev-conformance pytest api/conformance --collect-only` exits 0 with skips.

## Workflow follow-up

- Resolve the `refine-message-model` dependency before implementation: confirm whether to wait for it (refined message schemas) or freeze `content` as a plain string and refine later. This changes the contract's message shapes and must be decided before `add-http-api-server`.
- Archive the change after the project's review requirements are satisfied.
- Verify the archived result.
