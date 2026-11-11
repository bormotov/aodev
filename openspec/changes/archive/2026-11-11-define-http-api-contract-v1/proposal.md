# Proposal

## Why

The HTTP API is the core of the product: the WebUI, future native apps, the Python MVP and the planned Rust cluster all meet at it. It is specified first, in language-neutral files under `api/`, and implemented second. The shapes it must carry (messages, events, streaming, errors, sessions, backends) have now been exercised by three inference backends and a durable session store, so they can be frozen with confidence.

Several decisions are expensive to change once clients exist: the lifecycle of a turn, the event stream and its resumption, the error format, identifiers, pagination, authentication. This change exists so that they are reviewed deliberately, before any server code is written.

## What Changes

### Contract files (`api/`)

- `openapi.yaml` (OpenAPI 3.1) replaces the stub. Shared payloads are JSON Schemas (2020-12) in `api/schemas/`; one validated example per schema in `api/examples/`; conventions in `api/CONVENTIONS.md`. Every operation has an `operationId`.
- Conventions: base path `/v1`; JSON in UTF-8 except the event stream (`text/event-stream`); identifiers are opaque strings matching `^[A-Za-z0-9_-]{1,128}$`; timestamps are RFC 3339 UTC with `Z`; pagination uses `limit` (1-200, default 50) and opaque `cursor` with `{items, next_cursor}` responses; evolution inside `v1` is additive only; errors use `application/problem+json` (RFC 9457) with a machine-readable `code`.
- Resources and operations: `getInfo`, `listBackends`, `getBackend`, `checkBackend`, `createSession`, `listSessions`, `getSession`, `updateSession`, `deleteSession`, `listMessages`, `createTurn`, `getTurn`, `streamTurnEvents`, `cancelTurn`.
- Turn lifecycle: `createTurn` returns `202` immediately with a `Turn` resource; progress is observed via `streamTurnEvents` (SSE) which survives disconnect/reconnect; cancellation is explicit via `cancelTurn`; at most one active turn per session; a turn ends in exactly one terminal status (`finished`, `failed`, `cancelled`).
- Event stream: standard SSE framing with `event:`, `id:`, `data:`; heartbeat comment every 15s; resumption via `Last-Event-ID`; server retains running-turn events and SHOULD retain them for at least 5 minutes after end; `410 events_expired` for events no longer retained.
- Security: HTTP bearer scheme declared; `401` problem document; whether a deployment requires a token is a deployment matter.

### Conformance suite (`api/conformance`)

- Black-box tests over HTTP, configured by `CONFORMANCE_BASE_URL` and optional `CONFORMANCE_TOKEN`.
- Validates every response body against contract schemas, reads SSE events, gates tests on capabilities reported by `getInfo`; core capabilities are mandatory.
- Conformance backend profile: a deterministic `conformance` backend id for testing turns without a model (echo reply, `/tool`, `/fail`, `/slow`).
- Covered behaviour: info/capabilities; session CRUD with pagination; messages listing and order; full turn with event order and persisted messages; tool turn; failed turn; cancellation; busy session; reconnect with `Last-Event-ID` and `events_expired`; problem documents for each error code; strict request validation; unknown ids; bearer token handling.

### Tooling and docs

- `aodev-tools api lint` command (run by `just api-lint`) checks `openapi.yaml` is valid OpenAPI 3.1, `$ref`s resolve, examples validate against schemas, and every conformance `operationId` exists. New dev-only dependencies: `openapi-spec-validator`, `jsonschema`, `pyyaml`.
- `AGENTS.md`: contract-first section gains rules for changing the API (additive changes only within `v1`; breaking change needs a new version; `just api-lint` must pass).

## Non-Goals

Any server code; agents, memory and backend management as resources; authorization beyond one bearer token (users, tenants, roles); rate limiting; WebSocket; file/attachment upload; batch operations; idempotency keys for `createTurn`; persistence of events; generated clients (the WebUI change generates its own); any cluster or node operations.

## Capabilities

### New Capabilities

- `http-api-contract`: the language-neutral HTTP contract (OpenAPI 3.1, JSON Schemas, examples, conventions) covering sessions, turns, backends, messages and the server-sent event stream, plus the turn lifecycle and error format.
- `api-conformance`: the black-box conformance test suite over HTTP, gated by capabilities reported by `getInfo`, with a deterministic conformance backend profile.

### Modified Capabilities

None. No existing `openspec/specs/*` capability requirements change; this change introduces HTTP surface that no current spec covers.

## Impact

- Code: `api/` (openapi.yaml, schemas/, examples/, CONVENTIONS.md), `tools/` (api lint command), `justfile` (api-lint recipe), `AGENTS.md` (contract-first rules).
- Dependencies: `openapi-spec-validator`, `jsonschema`, `pyyaml` as dev-only dependencies of `aodev-tools`.
- Unaffected: `py/` and `rs/` runtime code (no implementation changes), `web/` (consumes the contract later).
- Depends on: `refine-message-model` (messages as a union by role, content as typed parts, generation metadata on assistant messages). This change has NOT been applied yet; if applied first it refines the message schemas this contract references. Without it, this contract would freeze `content` as a plain string.

## Risks and Open Questions

- **Detached turns need server-side buffering**, which the contract promises through the retention rule. Any implementation, including the cluster, must hold or proxy that buffer; the rule is deliberately weak after a turn ends (messages are the durable result).
- **Cost of the turn-as-resource model** versus a response-bound stream is real (one more round trip, retention to implement). The benefits are resumption, explicit cancellation and multi-client viewing, which matter for planned native and mobile clients.
- **Strict request schemas versus forward compatibility**: a newer client talking to an older server gets `400` for fields the server does not know. Accepted for catching typos; revisit if it hurts.
- **Dependence on `refine-message-model`**: the schemas for messages, parts and generation metadata are taken from it. This change must either wait for `refine-message-model` or freeze `content` as a plain string and refine later.
- Open questions: whether turn paths should be nested under sessions (proposed) or top-level (`/v1/turns/{id}`); whether events should repeat `turn_id` in `data`; whether `getSession` should embed the latest messages; `410` versus `404` for expired events (proposed: `410`); whether the conformance backend profile should also cover a reasoning part.
