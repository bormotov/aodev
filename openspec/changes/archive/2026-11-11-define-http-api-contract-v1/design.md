# Design

## Context

See `proposal.md` for motivation. The current state: `api/` holds only a stub `openapi.yaml`; there is
no schema directory, no examples, no conventions document, no conformance suite, and no `api lint`
tooling. The Python MVP (`py/`) and Rust cluster skeleton (`rs/`) exist but neither implements HTTP.
The WebUI (`web/`) does not exist yet. Three inference backends and a durable session store have been
built in Python, giving confidence that the message, turn, session and event shapes can be frozen.

Constraints that shape this design:

- The contract is language-neutral and lives only under `api/`; nothing in `py/` or `rs/` changes in
  this change.
- Implementations (Python MVP, Rust cluster) and clients (WebUI) all consume the same contract.
- The change introduces no server code, so all decisions are about the contract surface, not
  implementation internals.
- The contract depends on `refine-message-model` for message shapes (union by role, typed content
  parts, generation metadata). That change has not been applied; this contract assumes the refined
  model or freezes `content` as a plain string.

## Goals / Non-Goals

**Goals:**

- A reviewed, language-neutral HTTP contract (OpenAPI 3.1 + JSON Schemas + examples + conventions)
  covering sessions, turns, backends, messages and the SSE event stream.
- A black-box conformance suite that any implementation can be tested against by URL.
- Contract-first tooling (`just api-lint`) that validates the contract before implementation.
- Documented rules for evolving the contract (additive only within `v1`).

**Non-Goals:**

- Any server code (ASGI server, turn runner, event buffer, persistence, authentication enforcement).
- Agents, memory and backend management as resources (designed for a future version).
- Authorization beyond one bearer token, rate limiting, WebSocket, file upload, batch operations,
  idempotency keys, generated clients, cluster/node operations.

## Decisions

### OpenAPI 3.1 with JSON Schemas (2020-12)

Use OpenAPI 3.1 for `openapi.yaml` and JSON Schemas (2020-12) under `api/schemas/`, with one
validated example per schema under `api/examples/` and conventions under `api/CONVENTIONS.md`.

Alternative considered: OpenAPI 3.0 or a custom IDL. Rejected because OpenAPI 3.1 aligns with JSON
Schema 2020-12, is widely toolable, and lets `jsonschema`/`openapi-spec-validator` validate both the
contract and conformance responses with the same toolchain.

### Turn as a resource with detached execution

`createTurn` returns `202` immediately with a `Turn` resource; progress is observed via
`streamTurnEvents` (SSE). The turn outlives the client connection; cancellation is explicit via
`cancelTurn`; at most one active turn per session.

Alternative considered: a response-bound stream on `createTurn` (streaming reply directly in the
HTTP response). Rejected because a response-bound stream dies with the connection, which makes
mobile and native clients fragile, ties cancellation to disconnects, and cannot be resumed. The
turn-as-resource model supports reconnection, explicit cancellation and multi-client viewing. A
later convenience (`Accept: text/event-stream` on `createTurn`) can be added without breaking this
model.

### Server-sent events for the turn event stream

Use standard SSE (`event:`, `id:`, `data:`) for `streamTurnEvents`, with a heartbeat comment at
least every 15 seconds, stream closed after the terminal event, and resumption via `Last-Event-ID`.

Alternative considered: WebSocket. Rejected because SSE is simpler over plain HTTP, reuses existing
HTTP infrastructure (load balancers, proxies, auth), and the unidirectional server-to-client event
model fits turn progress. WebSocket adds framing and bidirectional complexity not needed here.

### Event retention

The server SHALL retain events of a running turn and SHOULD retain them for at least 5 minutes after
it ends. A request for expired events fails with `410 events_expired`; the client then reads the
turn and messages. Retention is expressed in implementation-neutral terms so a cluster can honour it
as well.

Alternative considered: persist all events forever. Rejected because the contract deliberately
keeps the rule weak after a turn ends — messages are the durable result, not events.

### Additive-only evolution inside v1

Changes inside `v1` are additive only; clients ignore unknown response fields, event types and
content part types; request bodies are strict (`additionalProperties: false`). A breaking change
requires a new API version.

Alternative considered: breaking changes within `v1`. Rejected because clients would break silently
or noisily; additive-only gives a stable surface while allowing growth.

### Strict request bodies

Request bodies use `additionalProperties: false` so typos are errors rather than silent no-ops.

Alternative considered: permissive request bodies. Rejected because silent acceptance of typos
hides client bugs and makes contract evolution ambiguous.

### Security: bearer scheme declared, enforcement is deployment-specific

The contract declares an HTTP bearer scheme and the `401` problem. Whether a deployment requires a
token is a deployment matter (the Python implementation change will refuse a non-loopback bind
without a token). The contract does not describe CORS rules or bind addresses.

Alternative considered: mandatory token in the contract. Rejected because single-host deployments
and local development should not be forced to manage tokens; enforcement belongs to the
implementation change.

### Conformance suite is black-box over URL

The suite runs against `CONFORMANCE_BASE_URL` with optional `CONFORMANCE_TOKEN`, validates response
bodies against contract schemas, reads SSE events, and gates on `getInfo` capabilities.

Alternative considered: in-process tests importing implementation code. Rejected because conformance
must be implementation-agnostic so the same suite runs against Python MVP, Rust cluster, or any
third-party implementation.

### Conformance backend profile

A deterministic `conformance` backend id echoes the last user message (in at least two
`model.delta` events), handles `/tool`, `/fail` and `/slow`. Documented in `api/`.

Alternative considered: requiring a real model. Rejected because conformance must run without a model
and be deterministic.

## Risks / Trade-offs

[Detached turns need server-side buffering] The contract promises retention through the retention
rule. Any implementation, including the cluster, must hold or proxy that buffer. Mitigation: the
rule is deliberately weak after a turn ends; messages are the durable result.

[Cost of turn-as-resource] One more round trip and retention to implement versus a response-bound
stream. Mitigation: benefits (resumption, explicit cancellation, multi-client viewing) matter for
planned native and mobile clients.

[Strict schemas vs forward compatibility] A newer client talking to an older server gets `400` for
unknown fields. Mitigation: accepted for catching typos; revisit if it hurts.

[Dependence on refine-message-model] The message schemas depend on a change that has not been
applied. Mitigation: this contract freezes `content` as a plain string and can be refined when
`refine-message-model` is applied.

## Migration Plan

1. Write `api/openapi.yaml`, `api/schemas/`, `api/examples/`, `api/CONVENTIONS.md`.
2. Write `api/conformance/` black-box tests.
3. Add `aodev-tools api lint` and `just api-lint` recipe; add dev dependencies
   (`openapi-spec-validator`, `jsonschema`, `pyyaml`).
4. Update `AGENTS.md` with contract-first rules.
5. Run `just api-lint` to validate the contract.
6. Execute the conformance suite against a live server in the follow-up change (`add-http-api-server`).

Rollback: because this change adds no server code and only additive files under `api/`,
`tools/` and `justfile`, reverting removes the new files and restores the stub `openapi.yaml`.

## Open Questions

- Whether turn paths should be nested under sessions (`/v1/sessions/{id}/turns/{turn_id}`, proposed)
  or top-level (`/v1/turns/{id}`).
- Whether events should repeat `turn_id` in `data`.
- Whether `getSession` should embed the latest messages.
- `410` versus `404` for expired events (proposed: `410`).
- Whether the conformance backend profile should also cover a reasoning part.
- Whether to wait for `refine-message-model` before finalizing message schemas, or freeze
  `content` as a plain string and refine later. This must be resolved before implementation because
  it changes the contract's message shapes.
