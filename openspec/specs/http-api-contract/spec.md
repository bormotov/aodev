# http-api-contract Specification

## Purpose

Defines the language-neutral HTTP API contract (OpenAPI 3.1, JSON Schemas, examples and conventions) for sessions, turns, backends, messages and the server-sent event stream, plus the turn lifecycle and error format, so all implementations and clients meet at a single reviewed contract before any server code is written.

## Requirements

### Requirement: Contract files live under api/
The HTTP API contract SHALL be specified in language-neutral files under `api/`: `openapi.yaml` (OpenAPI 3.1), shared JSON Schemas (2020-12) under `api/schemas/`, one validated example per schema under `api/examples/`, and conventions under `api/CONVENTIONS.md`. Every operation SHALL have an `operationId`.

#### Scenario: Contract directory contains required files
- **WHEN** a reviewer inspects `api/`
- **THEN** `openapi.yaml`, `schemas/`, `examples/` and `CONVENTIONS.md` exist

#### Scenario: Every operation has an operationId
- **WHEN** `openapi.yaml` is parsed
- **THEN** every `operation` object carries an `operationId`

### Requirement: Base path and content conventions

The default API base path SHALL be `/v1`. The versioned Memory writes, Agent and Role create and patch operations, and command-aware turn submission SHALL use `/v2`. Request and response bodies SHALL be JSON in UTF-8, except the event stream which uses `text/event-stream`.

#### Scenario: Base path is /v1

- **WHEN** `openapi.yaml` is parsed
- **THEN** the versioned Memory writes, Agent and Role create and patch operations, and command-aware turn submission resolve under `/v2` and remaining operations including retired routes under `/v1`

#### Scenario: Event stream uses text/event-stream

- **WHEN** the `streamTurnEvents` operation is inspected
- **THEN** its response content type is `text/event-stream`

### Requirement: Identifiers are opaque strings
Identifiers SHALL be opaque strings matching `^[A-Za-z0-9_-]{1,128}$`. Clients MUST NOT parse identifier structure.

#### Scenario: Identifier pattern is enforced
- **WHEN** `openapi.yaml` defines identifier schemas
- **THEN** identifier strings match `^[A-Za-z0-9_-]{1,128}$`

### Requirement: Timestamps are RFC 3339 UTC
Timestamps SHALL be RFC 3339, UTC, with a trailing `Z`.

#### Scenario: Timestamp format is RFC 3339 UTC
- **WHEN** a response carries a timestamp field
- **THEN** the timestamp matches RFC 3339 with `Z` suffix

### Requirement: Pagination uses limit and cursor
List endpoints SHALL support `limit` (1 to 200, default 50) and an opaque `cursor`. Responses SHALL be `{items, next_cursor}` with `next_cursor` null at the end.

#### Scenario: Pagination response shape
- **WHEN** a list endpoint returns a page
- **THEN** the body has `items` and `next_cursor`, and `next_cursor` is null on the last page

#### Scenario: Limit bounds
- **WHEN** `limit` is outside 1 to 200
- **THEN** the request is rejected

### Requirement: Evolution inside v1 is additive only

Changes inside `v1` SHALL be additive only, with the explicit retirement of superseded Memory writes and Agent and Role create and patch operations at their respective v2 cutovers. Clients MUST ignore unknown response fields, unknown event types and unknown content part types. Request bodies SHALL be strict (`additionalProperties: false`).

#### Scenario: Clients ignore unknown fields

- **WHEN** a response contains a field the client does not know
- **THEN** the client ignores it without error

#### Scenario: Request bodies are strict

- **WHEN** a client sends a write payload containing an unknown field to an active operation
- **THEN** the request is rejected

### Requirement: Errors use RFC 9457 problem+json
Errors SHALL use `application/problem+json` (RFC 9457) with an extra machine-readable `code`. Error codes: `validation_error` (400), `unauthorized` (401), `session_not_found`, `turn_not_found`, `backend_not_found`, `agent_not_found` (404), `session_busy`, `answers_pending`, `session_conflict`, `agent_name_conflict`, `agent_archived` (409), `events_expired` (410), `internal_error` (500).

#### Scenario: Problem document carries a code
- **WHEN** an error response is returned
- **THEN** the body is a Problem+JSON document with a `code` field

### Requirement: The contract is node-agnostic
No path, request field or required response field SHALL refer to a node or host. A backend resource MAY carry an optional `node`; an implementation without that notion omits it.

#### Scenario: No required node field
- **WHEN** `openapi.yaml` is inspected
- **THEN** no required path, request or response field refers to a node or host

### Requirement: Backend operations
The API SHALL expose `getInfo`, `listBackends`, `getBackend` and `checkBackend`. `listBackends` is read-only in this version. `getBackend` returns id, kind, model and optional `node`. `checkBackend` is a readiness probe returning `{ok, detail}`.

#### Scenario: listBackends is read-only
- **WHEN** `listBackends` is invoked
- **THEN** no server state is modified

#### Scenario: checkBackend returns ok and detail
- **WHEN** `checkBackend` is invoked
- **THEN** the response carries `ok` and `detail`

#### Scenario: A catalog backend has no configured default
- **WHEN** a catalog backend reports `model: null` in backend metadata
- **THEN** the field represents the unset backend default
- **AND** a public readiness response identifies the scope of the check and may direct the caller to choose an agent model through the authenticated catalog
- **AND** the response includes no catalog entries, credentials, or provider payloads

### Requirement: API information can report the server release
The `getInfo` response SHALL keep `version` as the API contract version and MAY include `server_version` as the release version of the running server implementation. Existing clients SHALL remain compatible when `server_version` is present or absent.

#### Scenario: Implementation reports its release
- **WHEN** a client requests `getInfo` from an implementation that knows its release version
- **THEN** the response includes that release in `server_version`
- **AND** `version` continues to identify the API contract version

#### Scenario: Implementation release is unknown
- **WHEN** an implementation cannot determine its release version
- **THEN** it may omit `server_version` while returning the API contract `version`

### Requirement: Turn failures identify missing model selection

A turn that fails because a required model or backend model source was never selected SHALL use reason `backend_error`, error kind `model_required`, and a detail identifying the appropriate configuration action. The SSE failure and persisted failed turn SHALL carry the same diagnostic.

#### Scenario: Existing agent has no effective model
- **WHEN** an existing agent with a null model starts a turn against an enabled Ollama, Reflection, or OpenRouter backend with no default
- **THEN** the failed event and fetched turn report `backend_error` with `error_kind: model_required`
- **AND** their detail identifies agent model selection and backend default configuration as ways to proceed

#### Scenario: A selected model disappears
- **WHEN** the provider reports that a model selected for the turn no longer exists
- **THEN** the failure retains `model_not_found` and its detail directs the caller to verify the selected model

### Requirement: Backend model catalogs are discoverable over HTTP
A server supporting model discovery SHALL advertise `backend-model-catalog` in `getInfo` and expose `GET /v1/backends/{backend_id}/models` (`listBackendModels`). Optional `Backend.supports_model_catalog` metadata on list and detail responses SHALL identify participating backend IDs. The operation SHALL require bearer authentication when enabled and SHALL return `{"models": [{"id": "..."}]}` on success.

#### Scenario: Read or refresh a catalog
- **WHEN** an authorized client reads the catalog of an enabled participating backend
- **THEN** the response is `200` with the current list, including an empty array if the provider has no models
- **AND** each request reads the provider anew and sends `Cache-Control: no-store`

#### Scenario: Credentials are required
- **WHEN** authentication is enabled and a request has no valid bearer credential
- **THEN** the API returns `401 unauthorized` with a bearer challenge

#### Scenario: Backend is unknown or does not provide a catalog
- **WHEN** the requested ID is unknown or the backend does not support discovery
- **THEN** the API returns `404 backend_not_found` for an unknown ID or `404 backend_model_catalog_unsupported` for a backend without discovery

#### Scenario: Catalog cannot be read
- **WHEN** discovery is supported but the configured backend is disabled, unreachable, or times out
- **THEN** the API returns `503 backend_model_catalog_unavailable`
- **AND** a disabled backend is never contacted

#### Scenario: Provider response fails
- **WHEN** the provider returns an unsuccessful response or malformed catalog
- **THEN** the API returns `502 backend_model_catalog_bad_response`
- **AND** problem documents omit provider URLs, credentials and raw payloads

#### Scenario: Readiness probes stay public
- **WHEN** a caller checks backend readiness through the public `checkBackend` operation
- **THEN** the response reports readiness for the configured model without disclosing other catalog entries

### Requirement: Session operations
The API SHALL expose `createSession` (201 with `Location`; body selects an agent by ID when supported or carries inline configuration), `listSessions` (newest-updated first, filter `agent_id`), `getSession` (summary incl. `active_turn_id` or null), `updateSession` (JSON merge patch; `title` mutable, plus `panel` on implementations advertising `session-panel` and `project_id` on implementations advertising `session-project-move`) and `deleteSession` (204; `409 session_busy` while a turn runs).

#### Scenario: createSession returns 201 with inline agent config
- **WHEN** `createSession` is invoked with an inline agent configuration
- **THEN** the response is `201` and carries the session

#### Scenario: createSession returns 201 with an agent reference
- **WHEN** `createSession` is invoked with an active Agent ID on an implementation supporting Agent operations
- **THEN** the response is `201` and carries the session and its `Location`

#### Scenario: listSessions is newest-updated first
- **WHEN** `listSessions` is invoked
- **THEN** sessions are ordered newest-updated first

#### Scenario: deleteSession rejects busy session
- **WHEN** `deleteSession` is invoked while a turn runs
- **THEN** the response is `409 session_busy`

### Requirement: Session panel state in the contract

An implementation advertising `session-panel` SHALL include `panel` in session responses as an object with boolean `open` and nullable `tab`, and SHALL accept the same object in the `updateSession` merge patch. A `tab` SHALL be an opaque identifier. Unknown request fields SHALL remain rejected.

#### Scenario: Read and update panel state

- **WHEN** a client reads a session and then sends a merge patch with `panel`
- **THEN** the response carries the stored `open` and `tab` values and the patch replaces them

#### Scenario: Server without the capability

- **WHEN** a server does not advertise `session-panel`
- **THEN** session responses omit `panel` and a merge patch carrying `panel` is rejected as a validation error

### Requirement: Message listing
The API SHALL expose `listMessages` for a session in ascending order with cursor pagination. An assistant record SHALL be listed only if it has at least one nonempty text or reasoning part, an unsupported content part, a tool call, a positive reported input or output token count, or an explanatory finish reason. Empty or whitespace-only text and reasoning parts MUST NOT make the record visible on their own. An explanatory finish reason is a nonblank `generation.finish_reason` other than `stop`. Internal metadata alone MUST NOT make the record visible.

#### Scenario: listMessages is ascending
- **WHEN** `listMessages` is invoked
- **THEN** messages are returned in ascending order

#### Scenario: Assistant record carries only internal metadata
- **WHEN** an assistant record has empty content, no tool calls, absent or zero token counts, and a missing, blank, or `stop` finish reason
- **THEN** the record is omitted from history regardless of backend, model, or duration

#### Scenario: Assistant record carries only empty reasoning
- **WHEN** an assistant record has only empty or whitespace-only text and reasoning parts, no tool calls, absent or zero token counts, and a missing, blank, or `stop` finish reason
- **THEN** the record is omitted from history

#### Scenario: Assistant record carries a tool call without arguments
- **WHEN** an assistant record has empty content and a tool call with empty arguments
- **THEN** history returns the record with the tool call, including its name and ID

#### Scenario: Assistant record reports token consumption
- **WHEN** an assistant record has empty content, no tool calls, an ordinary `stop` finish reason, and positive input or output token consumption
- **THEN** history returns the record with its generation usage

#### Scenario: Assistant record reports an explanatory finish reason
- **WHEN** an assistant record has empty content, no tool calls, no token consumption, and a finish reason such as `length` or `interrupted`
- **THEN** history returns the record with that reason and any available interruption details

### Requirement: Turn operations
The API SHALL expose `createTurn` (202 with the turn and a `Location` header), `getTurn` (status and outcome) and `cancelTurn` (idempotent; returns the turn).

#### Scenario: createTurn returns 202 with Location header
- **WHEN** `createTurn` is invoked
- **THEN** the response is `202`, carries a `Turn`, and includes a `Location` header

#### Scenario: cancelTurn is idempotent
- **WHEN** `cancelTurn` is invoked twice for the same turn
- **THEN** both return the turn without error

### Requirement: Turn lifecycle - create returns immediately
`createTurn` SHALL validate the request, append the user message to the session, start the turn and return `202` immediately with the `Turn` (status `running`) and the id of the appended user message. The body carries exactly one of `text` (shorthand) or `content` (typed parts), and optional `overrides` (`backend_id`, `max_steps`) that apply to this turn only.

#### Scenario: createTurn returns 202 immediately
- **WHEN** `createTurn` is invoked
- **THEN** the response is `202` without waiting for turn completion

### Requirement: Turn lifecycle - event stream for progress
Clients SHALL follow turn progress through `streamTurnEvents`. Closing or losing that connection does NOT cancel the turn. A client MAY reconnect any number of times, and several clients MAY watch one turn.

#### Scenario: Disconnect does not cancel the turn
- **WHEN** the event stream connection is closed
- **THEN** the turn continues running

#### Scenario: Multiple clients watch one turn
- **WHEN** two clients open `streamTurnEvents` for the same turn
- **THEN** both receive events

### Requirement: Turn lifecycle - explicit cancellation
Client cancellation SHALL be explicit via `cancelTurn` or group Stop all. For `cancelTurn` only the user message and previously committed output remain. Harness-detected repetition SHALL use the interruption outcome.

#### Scenario: Partial assistant text is not stored on cancel
- **WHEN** `cancelTurn` cancels a turn while assistant text is partial
- **THEN** the partial text is not stored, and the user message remains

### Requirement: Turn lifecycle - one active turn per session
At most one turn SHALL be active per session. Except during group answer processing, `createTurn` on a busy session SHALL fail with `409 session_busy`, carrying the id of the active turn. A write that conflicts with a concurrent session change SHALL fail with `409 session_conflict`.

#### Scenario: createTurn on busy session fails
- **WHEN** `createTurn` is invoked for a single-agent session with an active turn
- **THEN** the response is `409 session_busy` and carries the active turn id

### Requirement: Turn lifecycle - terminal status
A turn SHALL end in exactly one terminal status: `finished`, `failed` or `cancelled`. A failed turn SHALL carry `reason`, `error_kind` and `detail`. Reasons include `backend_error`, `tool_error`, `max_steps_exceeded`, `session_conflict`, `storage_error` and `server_restarted`. Clients MUST tolerate unknown reasons. A tool failure SHALL NOT end a turn: its diagnostic is delivered as a tool result and the turn continues. `tool_error` remains a known reason for turns recorded by earlier releases.

#### Scenario: Turn ends in exactly one terminal status
- **WHEN** a turn completes
- **THEN** the turn has exactly one of `finished`, `failed`, `cancelled`

#### Scenario: A tool failure does not fail the turn
- **WHEN** a tool call fails during a turn
- **THEN** the turn can still end with status `finished`

### Requirement: Turn result is the session messages
The authoritative result of a turn SHALL be its visible session messages, readable through `listMessages` at any time, including after the event stream is gone.

#### Scenario: Messages readable after stream ends
- **WHEN** a turn has ended and its event stream is gone
- **THEN** the turn's visible messages are still readable via `listMessages`

### Requirement: Event stream framing
Event framing SHALL use standard server-sent events: `event:` is the event type, `id:` is a sequence number unique and increasing within the turn, `data:` is a JSON object. The server SHALL send a comment line as heartbeat at least every 15 seconds and close the stream after the terminal event.

#### Scenario: SSE framing with event, id, data
- **WHEN** an event is streamed
- **THEN** it uses `event:`, `id:` and `data:` fields

#### Scenario: Heartbeat every 15 seconds
- **WHEN** the stream is open with no events
- **THEN** a comment line is sent at least every 15 seconds

### Requirement: Event stream resumption
A client SHALL reconnect with `Last-Event-ID`, and the server SHALL replay everything after it. The server SHALL retain the events of a running turn and SHOULD retain them for at least 5 minutes after it ends. A request for events no longer retained SHALL fail with `410 events_expired`; the client then reads the turn and messages instead.

#### Scenario: Resumption with Last-Event-ID
- **WHEN** a client reconnects with `Last-Event-ID`
- **THEN** the server replays events after that id

#### Scenario: events_expired for missing events
- **WHEN** a client requests events no longer retained
- **THEN** the response is `410 events_expired`

### Requirement: Event types

Event types SHALL include `turn.started`, `memory.recalled`, `model.requested`, `model.delta` (`step`, `part` of `text` or `reasoning`, `text`), `model.responded` (the full assistant message), `tool.called`, `tool.returned`, and terminal events `turn.finished`, `turn.failed`, `turn.cancelled` (each carries the `Turn`). Implementations advertising `user-input` SHALL also support `user_input.requested` and `user_input.resolved`. Event payloads are transient. Messages, turn records and structured input state are durable.

#### Scenario: Terminal events carry the Turn

- **WHEN** `turn.finished`, `turn.failed` or `turn.cancelled` is streamed
- **THEN** it carries the `Turn` resource

### Requirement: Security - bearer scheme
The contract SHALL declare an HTTP bearer scheme and the `401` problem. Whether a deployment requires a token is a deployment matter; the contract does not describe cross-origin rules or bind addresses.

#### Scenario: Bearer scheme declared
- **WHEN** `openapi.yaml` security schemes are inspected
- **THEN** an HTTP bearer scheme is declared

### Requirement: Conformance suite
The conformance suite SHALL be black-box tests over HTTP, configured by `CONFORMANCE_BASE_URL` and optional `CONFORMANCE_TOKEN`. It SHALL validate every response body against contract schemas, read SSE events, and gate tests on capabilities reported by `getInfo`. Core capabilities SHALL be mandatory.

#### Scenario: Conformance gates on capabilities
- **WHEN** the conformance suite runs
- **THEN** tests are gated on `getInfo` capabilities, and core capabilities are mandatory

### Requirement: Conformance backend profile
To test turns deterministically without a model, an implementation started in conformance mode SHALL expose a backend with id `conformance`: the reply contains the text of the last user message delivered in at least two `model.delta` events; a user message starting with `/tool <name> <rest>` causes one tool call, its result and a final reply; `/fail` makes the backend fail; `/slow` keeps the turn running until cancelled. The reserved conformance tool name `fail` causes a resolved tool invocation to fail, and that failure is reported as a tool result without failing the turn.

#### Scenario: Conformance backend echoes last user message
- **WHEN** the `conformance` backend receives a turn
- **THEN** the reply contains the last user message text in at least two `model.delta` events

#### Scenario: Conformance exercises both failure sources

- **WHEN** separate turns submit `/fail` and `/tool fail example`
- **THEN** `/fail` produces `backend_error` with the model producer as its source
- **AND** `/tool fail example` returns the tool diagnostic as a result and the turn finishes
  without `turn.failed`

#### Scenario: Conformance exhausts the step budget

- **WHEN** a turn submits `/tool echo example` with a per-turn `max_steps` of one
- **THEN** the turn fails with `max_steps_exceeded`
- **AND** the model request, failed event, and fetched failed turn identify the same agent

### Requirement: Additional problem codes cover routing and payload failures
The contract SHALL define problem codes `not_found` (404), `method_not_allowed` (405), `payload_too_large` (413) and `unsupported_media_type` (415) in addition to the existing codes, so implementations can report routing and payload failures without inventing codes outside the contract.

#### Scenario: Routing failure uses an existing code
- **WHEN** a request targets an unknown path
- **THEN** the problem document carries `not_found`

#### Scenario: Payload failure uses an existing code
- **WHEN** a request body exceeds the limit or has an unsupported content type
- **THEN** the problem document carries `payload_too_large` or `unsupported_media_type` respectively

### Requirement: Documented failure reasons include runner limits and shutdown
The contract SHALL document `event_limit_exceeded` and `server_shutdown` among the reasons a failed turn may carry, so a turn failed by the runtime rather than the loop still reports a known reason.

#### Scenario: Runtime failure reason is documented
- **WHEN** a turn fails because it exceeded the event cap or the server shut down
- **THEN** its reason is `event_limit_exceeded` or `server_shutdown`
- **AND** clients that do not know the reason tolerate it

### Requirement: Validation problems may list offending fields
The Problem schema SHALL allow an optional `errors` extension member carrying a list of offending field names or locations, so a validation failure can be actionable without leaving the contract.

#### Scenario: Validation problem lists fields
- **WHEN** request validation rejects one or more fields
- **THEN** the problem document may include an `errors` list naming them
- **AND** the document still validates against the Problem schema

### Requirement: createSession defaults max_steps when omitted
`createSession` SHALL accept an inline body without `max_steps` and use the default of eight, matching the CLI default. For creation by reference, the captured `max_steps` SHALL come from the selected agent.

#### Scenario: Omitted max_steps uses the default
- **WHEN** a session is created with inline configuration without `max_steps`
- **THEN** the stored agent snapshot uses eight

### Requirement: A null title clears the session title
A merge patch to a session SHALL treat `title: null` as clearing the title to the empty string, so a client can remove a title without a separate operation.

#### Scenario: Null clears the title
- **WHEN** a session with a title receives a merge patch with `title: null`
- **THEN** the stored and returned title is empty

### Requirement: Messages use role-tagged typed content
Session messages SHALL be a discriminated union of user, assistant and tool messages with opaque id and ordered content parts. Text and reasoning parts have a type and text. Assistant messages carry tool calls and optional generation metadata; tool messages require a tool call id. System messages are not exposed. Existing message timestamps remain available.

#### Scenario: Assistant reasoning
- **WHEN** an assistant message contains reasoning and text
- **THEN** the API returns both as distinct ordered typed parts

### Requirement: Unknown content parts remain forward compatible
Clients MUST ignore unknown part types. A server returning an unknown stored part SHALL expose its original JSON object unchanged. Request input MUST accept only text parts.

#### Scenario: Invalid reasoning input
- **WHEN** `createTurn` supplies a reasoning part as user input
- **THEN** the API returns `400 validation_error`

### Requirement: Turn input supports text and typed parts
`createTurn` SHALL accept exactly one of text shorthand or an array of text content parts. The updated content array replaces the earlier string form as the explicitly authorized one-time breaking revision of draft v1.

#### Scenario: Typed user input
- **WHEN** a turn is submitted with text parts
- **THEN** the stored user message contains those parts in order

### Requirement: Generation metadata describes each model call
Assistant generation metadata SHALL include backend id and optionally model, open-string finish reason, usage and duration in milliseconds. Usage contains optional prompt and completion token counts.

#### Scenario: Assistant model call metadata
- **WHEN** an assistant message is produced by a model call
- **THEN** its generation metadata contains the backend id and available reported fields

### Requirement: Reasoning conformance profile
The conformance backend SHALL handle `/think <text>` by producing a reasoning delta and persisted reasoning part before the normal response. `model.delta` SHALL identify text or reasoning; `model.responded` and `tool.returned` SHALL carry their corresponding role-specific messages.

#### Scenario: Conformance reasoning
- **WHEN** a conformance turn uses `/think example`
- **THEN** the stream and persisted assistant message include reasoning `example`

### Requirement: Invalid Host problem code
The contract SHALL document `invalid_host` as a 400 problem code for deployments that validate the Host header.

#### Scenario: Host is rejected
- **WHEN** an implementation rejects an invalid Host
- **THEN** its problem document uses code `invalid_host`

### Requirement: Backend capability metadata

Backend responses SHALL permit an optional `capabilities` object describing `tool_mode`,
`stateful` and `reports_usage`. Its presence SHALL NOT be required of existing implementations or
clients.

#### Scenario: Capability discovery
- **WHEN** a backend response includes capabilities
- **THEN** clients can discover its tool mode, statefulness and usage reporting

### Requirement: Additional backend error kinds

The contract SHALL document `rate_limited`, `refused` and `unsupported_language` as additional
backend error kinds without changing existing kinds.

#### Scenario: Native backend refusal
- **WHEN** a turn fails with a refusal from its backend
- **THEN** its error kind can be `refused`

### Requirement: Message responses expose author identities

Each transcript message returned by the v1 API SHALL include an `author` with `kind` and `id`. This includes messages embedded in turn events. Clients MUST treat the pair as identity, tolerate unfamiliar kinds, and treat ids as opaque. Tool ids SHALL distinguish sources. Existing request shapes, message roles, and call linkage SHALL be preserved.

#### Scenario: Author is present in history and in events

- **WHEN** an assistant or tool message appears in an event and in session history
- **THEN** both representations have the same author identity
- **AND** a tool result remains linked by `tool_call_id`

#### Scenario: Client submits an author

- **WHEN** a client adds an `author` field to turn input
- **THEN** the API returns `400 validation_error`

### Requirement: Session responses expose derived participants

Every v1 session representation SHALL include `participants`, containing the configured agent when present and every distinct persisted author. Entries SHALL carry `kind` and `id` and include `label` where known. Participants SHALL cover the complete persisted history independently of message pagination.

#### Scenario: Newly created session

- **WHEN** a session is created with an agent and no messages
- **THEN** its participants contain that agent

#### Scenario: Repeated authors

- **WHEN** the same author appears on multiple message pages
- **THEN** the session contains one participant for that identity

### Requirement: The viewer operation returns the current participant

The API SHALL expose `GET /v1/me` with operation id `getMe`. It SHALL use bearer security and return the resolved current human as a participant. Its identity SHALL match that used for user messages submitted by that viewer.

#### Scenario: Viewer with valid credentials

- **WHEN** the viewer calls `getMe` on a deployment requiring authentication and provides valid credentials
- **THEN** the API returns `200` with the current participant

#### Scenario: Missing or invalid credentials

- **WHEN** the viewer calls `getMe` on a deployment requiring authentication without valid credentials
- **THEN** the API returns `401 unauthorized` with a bearer challenge

### Requirement: Producer-attributable events carry their own author

The v1 API SHALL include `author`, with the same identity shape as `Message.author`, in
`memory.recalled`, `model.requested`, `model.delta`, `model.responded`, `tool.called`, and
`tool.returned`. A recall author SHALL have kind `memory` and the configured memory
implementation's stable opaque id. For events carrying a message, `author` MUST equal
`message.author` and the author in session history.

#### Scenario: A client resumes at a model delta

- **WHEN** a client resumes after the request event and receives a text or reasoning delta
- **THEN** the delta itself identifies the agent producing it by `kind` and `id`
- **AND** the identity agrees with the request and the persisted assistant response for that output

#### Scenario: An authoritative message is delivered

- **WHEN** a client receives `model.responded` or `tool.returned` and later reads the embedded
  message from session history
- **THEN** its event author, embedded message author, and stored message author are equal

#### Scenario: A successful recall is streamed

- **WHEN** a client receives `memory.recalled`
- **THEN** the event carries an `author` with kind `memory` and a stable id matching the author id pattern
- **AND** the event exposes only the recall producer identity alongside its existing event metadata
- **AND** the recall creates no transcript message or session participant

### Requirement: Tool call events name the caller and resolved executor

The `author` of `tool.called` SHALL identify the invoking agent. When the executor is resolved,
`tool_author` MUST identify that producer using the same source-qualified identity as its output.
`tool_author` SHALL be omitted if no producer resolves. Result linkage SHALL continue to use the call
id.

#### Scenario: A resolved tool is about to run

- **WHEN** a source-qualified tool or a subagent registered as a tool is called
- **THEN** `tool.called` identifies the caller and executor before the result is available
- **AND** output produced by the tool is attributed to that executor in `tool.returned`

#### Scenario: A call names an unresolved tool

- **WHEN** `tool.called` reports a call for which no tool is resolved
- **THEN** it identifies the invoking agent and omits `tool_author`

### Requirement: Tool calls carry an optional display label

A `ToolCall` in an assistant message and the `tool_call` payload of `tool.called` SHALL accept an
optional nonempty string `label`. The label is harness-resolved display metadata for the call
target, such as a Skill name. It MUST NOT replace `arguments` or be sent to an inference backend
as model or tool input. Clients MUST treat an absent label as unlabeled.

#### Scenario: A labeled call streams and persists

- **WHEN** a server advertising `tool-call-labels` runs a turn whose tool call resolves a label
- **THEN** `tool.called` carries the label
- **AND** the linked assistant message carries the same label on that tool call
- **AND** reading the session history returns the persisted label

#### Scenario: An unlabeled call keeps the existing shape

- **WHEN** a tool call resolves no label
- **THEN** the tool call omits `label` and its id, name, and arguments are unchanged

#### Scenario: Replaying a labeled call omits the label from inference input

- **WHEN** history containing a labeled tool call is projected into a model request
- **THEN** the backend receives only the call id, name, and arguments from that call

### Requirement: Older load_skill calls resolve their name on read

When serving message history, a server advertising `tool-call-labels` SHALL resolve an unlabeled
`load_skill` call from the session's current Skill context and include the resolved name as
`label`. It MUST NOT rewrite the stored message or change the call arguments. If the Skill cannot
be resolved, the call remains unlabeled.

#### Scenario: An older load_skill call names its Skill

- **WHEN** a stored `load_skill` call has no label and its Skill ID resolves in the current session context
- **THEN** the message response includes the Skill name as the call label
- **AND** the stored message remains unchanged

#### Scenario: An older load_skill target is unavailable

- **WHEN** a stored `load_skill` call has no label and its Skill ID no longer resolves
- **THEN** the response omits the label and keeps the original arguments

### Requirement: The tool-call-labels capability reports label support

`getInfo` SHALL include `tool-call-labels` when the implementation can attach and persist
tool-call labels. The capability is additive; implementations without it keep the existing
tool-call shape.

#### Scenario: A supporting server advertises the capability

- **WHEN** a client reads `getInfo` from a server that supports tool-call labels
- **THEN** `tool-call-labels` appears in `capabilities`

#### Scenario: An older server omits the capability

- **WHEN** a server does not advertise `tool-call-labels`
- **THEN** clients do not require the `label` field and continue to render unlabeled calls

### Requirement: Failed turns expose their source

A newly finalized failed `Turn` SHALL expose its recorded `source` in the turn endpoint and in both
source fields of any emitted `turn.failed` event. The shape SHALL match `Message.author`. Runtime
sources SHALL use kind `runtime` with stable opaque ids independent of deployment node and process.
Turns with other statuses SHALL omit the field.

#### Scenario: A newly finalized failure is attributed by reason

- **WHEN** a turn ends with a failure
- **THEN** the recorded source SHALL follow this table, and `reason`, `error_kind`, and `detail`
  retain their semantics

| Failure reason | Source |
| --- | --- |
| Any existing reason for an error raised by memory recall | Configured memory implementation with kind `memory` and the same stable id as on a successful recall |
| `backend_error` | Turn agent, including when the turn uses a backend override |
| `tool_error` during invocation | Resolved tool registration |
| `tool_error` during lookup | Tool registry |
| `max_steps_exceeded` | Turn agent |
| `repetition_detected` | Turn agent |
| `event_limit_exceeded` | Turn runner |
| `session_not_found` | Session store |
| `session_conflict` | Session store |
| `storage_error` | Responsible store for a storage operation failure, or the turn runner for a general exception that it classifies as `storage_error` |
| `server_shutdown` | Turn runner |
| `server_restarted` | Turn runner that reconciles the orphaned turn |

#### Scenario: Attributed failure is available through the turn operation

- **WHEN** a failed event is emitted and the client fetches the failed turn, including after the
  event retention period
- **THEN** the failed event's top-level `source`, its embedded turn's `source`, and the fetched
  turn's `source` identify the same producer or runtime component

#### Scenario: An orphaned turn is reconciled after a restart

- **WHEN** startup reconciliation marks an orphaned turn failed
- **THEN** the durable turn carries reason `server_restarted` and the runtime identity of the
  component that reconciled it

#### Scenario: A legacy failure remains readable

- **WHEN** a client fetches an older failed turn recorded without a source
- **THEN** the turn remains readable with its original reason and an absent `source`

### Requirement: The event stream reports the diagnostic of an attempted client tool call

An attempted client-mode tool call that fails with a recorded diagnostic SHALL emit `tool.returned`
with the persisted message and the same call id, and the turn SHALL continue. The return event
author SHALL identify the diagnostic's executor. Every sibling call SHALL be represented by its own
reply in session history. The `tool_result` text SHALL match the plain-language diagnostic in the
linked tool message in the event and in session history.

#### Scenario: A resolved tool invocation raises

- **WHEN** a client observes a failed invocation
- **THEN** it receives a linked diagnostic in `tool.returned`
- **AND** no `turn.failed` follows and a later `model.responded` shows the model reacting to it

#### Scenario: A sibling call follows a failure

- **WHEN** the stored call list contains a failed call and a later call
- **THEN** the later call is invoked and has its own linked reply in session history

#### Scenario: The client reads a known error after reopening a chat

- **WHEN** a failed invocation has a known safe cause and the client later reads the session messages
- **THEN** the linked tool message contains the same cause in words as the streamed `tool_result`

### Requirement: Agent operations expose persistent resources

The v1 API SHALL advertise `agents` in `getInfo` when it supports Agent operations and session creation by reference. Agent operations SHALL use the existing bearer security. An Agent SHALL expose its server-assigned opaque `id`, `name`, `backend_id`, nullable `model`, `system_prompt`, `max_steps`, and `archived` state.

#### Scenario: Create and read an agent
- **WHEN** a client sends a valid `POST /v2/agents` (`createAgent`)
- **THEN** it receives `201`, the Agent with `archived: false`, and a `Location` header
- **AND** `GET /v1/agents/{agent_id}` (`getAgent`) returns that Agent

#### Scenario: List agents
- **WHEN** a client calls `GET /v1/agents` (`listAgents`)
- **THEN** it receives `200` and `{items, next_cursor}` with eligible agents in ascending ID order, including eligible archived records
- **AND** `limit` and `cursor` follow the shared pagination contract

#### Scenario: Access requires credentials when authentication is enabled
- **WHEN** a client invokes a protected Agent operation without valid credentials
- **THEN** the API returns `401 unauthorized` with a bearer challenge

### Requirement: Agent writes validate configuration

`createAgent` SHALL require a nonblank `name` and a configured `backend_id`. The API SHALL trim surrounding name whitespace. Omitted `system_prompt`, `max_steps`, and `model` SHALL default to an empty string, 100, and null. `max_steps` SHALL be a positive integer. An explicit model SHALL reference the selected backend's configured model binding or, for a backend that advertises model discovery, a model identifier in its live catalog. For a `llamacpp` backend, an explicit nonblank model identifier SHALL be accepted without catalog validation. Agent request bodies SHALL be strict.

#### Scenario: Invalid fields

- **WHEN** an agent write supplies an unknown field, a blank name, an invalid field type, an unconfigured backend, or a model incompatible with the resulting backend
- **THEN** the API returns `400 validation_error` and leaves storage intact

#### Scenario: Duplicate name

- **WHEN** a client creates an agent or renames an active agent to a name already used by another active agent, applying the store's comparison rule
- **THEN** the API returns `409 agent_name_conflict` and leaves storage intact

#### Scenario: Bind a discovered model

- **WHEN** a create or patch sets an explicit model other than the configured binding and the selected backend's live catalog contains that exact identifier
- **THEN** the API stores and returns the identifier as the Agent's model

#### Scenario: A catalog model vanishes before saving

- **WHEN** a write requires catalog validation and the returned list lacks the requested identifier
- **THEN** the API returns `400 validation_error` for `model` and leaves storage intact

#### Scenario: The catalog fails during validation

- **WHEN** a write requires catalog validation and discovery fails
- **THEN** the API returns the documented model validation failure and leaves storage intact

#### Scenario: Bind an agent-specific llama.cpp model

- **WHEN** a create or patch supplies a non-null model identifier for a configured `llamacpp` backend
- **THEN** the API stores and returns that exact identifier without contacting the model catalog

#### Scenario: Default maximum steps

- **WHEN** an agent is created without `max_steps`
- **THEN** its maximum step count is 100

#### Scenario: Preserve an existing model binding
- **WHEN** an agent patch retains the existing backend and model, including a stored model that has since disappeared
- **THEN** the API preserves the binding without contacting the provider

#### Scenario: Change backend while supplying a model
- **WHEN** a patch changes the backend and supplies an explicit model
- **THEN** the API validates the supplied model against the resulting backend
- **AND** a patch that omits the model field preserves it under the existing merge-patch semantics

#### Scenario: The selected backend changes during validation
- **WHEN** a patch changes the model using the stored backend and that backend changes concurrently after catalog validation
- **THEN** the API returns `409 agent_model_binding_conflict` and does not apply the patch against a different backend

### Requirement: Agent update and archive preserve identity

`PATCH /v2/agents/{agent_id}` (`updateAgent`) SHALL return `200` with the updated active Agent. The merge patch SHALL accept only configuration fields, preserve omitted values, and accept null for `model` to select the backend default. `POST /v1/agents/{agent_id}/archive` (`archiveAgent`) SHALL be idempotent and return `200` with the archived Agent. Archive SHALL preserve existing sessions. The API SHALL expose archival as the Agent removal operation.

#### Scenario: Update an active agent
- **WHEN** a client changes the name and sets `model` to null
- **THEN** the returned Agent retains its ID and its other configuration fields

#### Scenario: Update an archived agent
- **WHEN** a client patches an archived agent
- **THEN** the API returns `409 agent_archived`

#### Scenario: Archive an agent twice
- **WHEN** a client archives an agent twice
- **THEN** both calls return the same Agent identity with `archived: true`
- **AND** the archived Agent remains readable and its existing sessions can still run turns

#### Scenario: Unknown agent resource
- **WHEN** a client reads, patches, or archives a well-formed unknown Agent ID
- **THEN** the API returns `404 agent_not_found`

### Requirement: Sessions expose the stored agent reference and snapshot

Every full session representation from an implementation advertising `agents` SHALL include `agent_id` from the persisted reference and `agent` with the current resolved configuration of that agent, including current Skill values when the `skills` capability is advertised. A session with no recoverable agent reference or configuration SHALL retain its stored reference when available and carry a null `agent`. Session summary items need not include the full configuration.

#### Scenario: Existing session reads reflect agent edits

- **WHEN** a client reads an existing session after its agent or attached Skills are edited
- **THEN** the response carries the same `agent_id` and the current configuration and Skill values
- **AND** the session history and message authors remain unchanged

#### Scenario: Session representation during an active turn

- **WHEN** an agent is edited while a turn is running and the session is read
- **THEN** the session representation reports the current agent configuration
- **AND** the running turn continues with the configuration resolved when it started

#### Scenario: Filter by the reported agent reference

- **WHEN** a client uses a session's reported `agent_id` to filter `listSessions`
- **THEN** the session is included in the matching results
- **AND** historical filter values that matched before the change continue to match

### Requirement: Session creation modes are exclusive

`createSession` SHALL accept optional `title` with one of `agent_id`, inline `backend_id` or, with `multi-agent-chats`, `agent_participants`. Inline `system_prompt` defaults to empty and `max_steps` to 100. Optional inline `model` follows model binding rules, using the configured binding when known for null or omission. OpenAPI SHALL deprecate all inline configuration fields. Sessions SHALL store each resolved agent reference and any session role IDs without per-session configuration overrides.

#### Scenario: Reject mixed input

- **WHEN** a client sends `agent_id` alongside any inline configuration field
- **THEN** the API returns `400 validation_error` and creates no session

#### Scenario: Select an unknown or archived agent

- **WHEN** a client selects an unknown agent or an archived agent
- **THEN** the API returns `404 agent_not_found` or `409 agent_archived`, respectively, and creates no session

#### Scenario: Inline defaults

- **WHEN** a client creates a session through inline configuration and omits `max_steps`
- **THEN** the resolved persisted agent has a maximum step count of 100

#### Scenario: Inline session uses resolved agent

- **WHEN** a client creates a session through the inline compatibility path
- **THEN** the API resolves a persisted agent before creating the session
- **AND** subsequent session responses expose that agent's current configuration

### Requirement: Skill resources are discoverable and protected

Implementations supporting Skill management SHALL advertise `skills` in `getInfo`. Skill operations SHALL use existing bearer authentication and node-agnostic opaque IDs. A Skill response SHALL contain `id`, `name`, `description`, Markdown `body`, and nullable `project_label`. The label SHALL remain reserved metadata.

#### Scenario: Authenticated access
- **WHEN** authentication is enabled and a client calls a Skill operation without valid credentials
- **THEN** it receives `401 unauthorized` with the existing bearer challenge

### Requirement: Skill operations expose a complete lifecycle

The API SHALL expose `POST /v1/skills` (`createSkill`), `GET /v1/skills` (`listSkills`), and `GET`, `PATCH`, and `DELETE /v1/skills/{skill_id}` (`getSkill`, `updateSkill`, `deleteSkill`). Create SHALL return `201` with a Skill and Location, read and update SHALL return `200` with a Skill, and delete SHALL return `204`. Updates SHALL use JSON merge patch and preserve the ID.

#### Scenario: Create, read, update, and delete
- **WHEN** a client creates a valid unattached skill, reads it, patches its body, and deletes it
- **THEN** each operation returns the documented status, creation reports its resource Location, the body changes under the same ID, and subsequent reads return `404 skill_not_found`

#### Scenario: List with pagination
- **WHEN** a client lists skills
- **THEN** it receives `{items, next_cursor}` in ascending opaque ID order with the shared limit bounds and cursor semantics
- **AND** edits between pages do not change ordering by ID

### Requirement: Skill requests validate instruction fields

Create SHALL require nonblank name and description and a string body, which can be empty. Optional project_label SHALL default to null. PATCH SHALL preserve omitted fields, allow null only to clear project_label, and reject unknown or immutable fields. Invalid JSON, types, blank names after trimming, blank descriptions, and invalid parameters SHALL return `400 validation_error` with field locations and no partial writes.

#### Scenario: Strict body and null handling
- **WHEN** a write supplies an unknown field, client-assigned ID, null body, or whitespace-only name or description
- **THEN** it returns `400 validation_error` without changing storage

#### Scenario: Clear reserved metadata
- **WHEN** a patch sets project_label to null and omits body
- **THEN** the label is cleared and the stored body is preserved

### Requirement: Skill failures use existing problem documents

Skill errors SHALL use application/problem+json. Well-formed unknown resource IDs SHALL return `404 skill_not_found`. Duplicate names SHALL return `409 skill_name_conflict` under the managed name comparison rule. Deleting an attached skill SHALL return `409 skill_in_use`, including attachments to archived agents. These failures SHALL leave storage intact.

#### Scenario: Attached deletion
- **WHEN** a client deletes a skill referenced by an active or archived agent
- **THEN** it receives `409 skill_in_use` and the skill and references remain readable

#### Scenario: Duplicate or unknown resource
- **WHEN** a client creates or renames to a conflicting Skill name, or reads, patches, or deletes an unknown Skill ID
- **THEN** the API returns the matching documented problem status and code

### Requirement: Agent resources expose and replace skill attachments

On implementations advertising skills, Agent responses SHALL include ordered unique `skill_ids` for managed records referenced by the agent. Without `skill_refs`, Agent create SHALL accept `skill_ids` defaulting to an empty array. Legacy Agent PATCH SHALL preserve omitted attachments and replace the managed subset when supplied, with an empty array detaching all managed references. Null and duplicate IDs SHALL return `400 validation_error`. An unknown attached ID SHALL return `404 skill_not_found`. Validation and writing SHALL be atomic.

#### Scenario: Attach and detach
- **WHEN** a client creates an agent with multiple skill IDs and later patches skill_ids to an empty array
- **THEN** responses report the managed attachments in supplied order followed by no managed attachments

#### Scenario: Invalid attachment leaves all fields intact
- **WHEN** an agent patch changes its name and supplies an unknown skill ID
- **THEN** it returns `404 skill_not_found` and preserves the name and attachments

#### Scenario: Archived agent remains protected
- **WHEN** a client changes attachments on an archived agent
- **THEN** the existing `409 agent_archived` behavior applies

#### Scenario: Legacy editing a mixed list
- **WHEN** a legacy client replaces skill_ids on an agent with managed and disk attachments
- **THEN** the returned managed ID projection matches the submitted order, compatible behavior is retained for retained managed IDs, and disk and bare-name references keep their relative order

### Requirement: Session responses expose captured skill values

On implementations advertising skills, every nonnull session agent snapshot SHALL expose `skills` containing full captured Skill values in attachment order. Legacy snapshots with no skills SHALL expose an empty array. Existing null snapshots SHALL remain null. Reads SHALL use captured values independently of the current skill or agent records.

#### Scenario: Shared skill changes after capture
- **WHEN** a client creates a session by agent reference, edits a shared skill, and creates a second session
- **THEN** the two snapshots contain their respective captured values, and the earlier snapshot remains unchanged on later reads

#### Scenario: Skill is detached and deleted
- **WHEN** a captured skill is detached from every agent and deleted
- **THEN** existing sessions retain its full captured data and new sessions omit it

### Requirement: Built-in Skill catalog entries are opt-in

Servers supporting the built-in layer SHALL advertise `built-in-skills` alongside `disk-skills` and `skill-references`. The disk catalog and, where supported, the contextual catalog SHALL accept the optional boolean query parameter `include_built_in`, defaulting to false. Existing managed Skill operations SHALL address managed records only.

#### Scenario: An existing catalog client lists Skills

- **WHEN** a client omits the inclusion option or sets it to false
- **THEN** the catalog returns its existing entry variants without built-in entries

#### Scenario: An inclusion value is invalid

- **WHEN** a client sends an invalid boolean to a supporting catalog
- **THEN** the server returns `400 validation_error` identifying `include_built_in`

### Requirement: The API exposes a read-only disk Skill catalog

Implementations providing a disk Skill catalog SHALL advertise `disk-skills` in `getInfo` alongside `skills` and expose authenticated `GET /v1/disk-skills` (`listDiskSkills`). The operation SHALL return `{items, next_cursor}` using the shared limit bounds and cursor semantics, ordered by opaque ID.

#### Scenario: Supported catalog with results

- **WHEN** an authorized client lists the disk catalog
- **THEN** by default each item contains an opaque ID, name, description, workspace or project origin, an opaque scope ID, a scope label, the source layout, and the source-relative file path
- **AND** if more results exist, the cursor yields the next page without duplicate IDs
- **AND** the response omits server absolute paths, instruction bodies and raw frontmatter

#### Scenario: Empty catalog and older server

- **WHEN** a supporting server has no disk Skill entries
- **THEN** the operation returns an empty page
- **AND** a server without the catalog capability does not expose the operation

#### Scenario: Missing credentials

- **WHEN** authentication is enabled and a request to list disk Skills lacks valid credentials
- **THEN** the response is `401 unauthorized` with the existing bearer challenge

#### Scenario: Client requests built-in definitions

- **WHEN** an authorized client sets `include_built_in=true` on a supporting server
- **THEN** the page can include built-in entries alongside workspace and project entries, even when there is no active workspace
- **AND** built-in entries have origin `built-in`, the scope label `Built-in`, a qualified reference, the existing layout and relative path metadata, and no workspace or project scope ID
- **AND** the inclusion filter applies before pagination

### Requirement: Disk Skill catalog entries are isolated from managed operations

Managed Skill CRUD and legacy managed attachments SHALL address only managed Skill records. A catalog ID SHALL identify a read-only entry on the disk catalog surface. Qualified agent attachment paths SHALL allow disk selections through `skill_refs`.

#### Scenario: A disk Skill and a managed Skill share a name

- **WHEN** a disk Skill shares its name with a managed Skill
- **THEN** the disk definition appears in the disk catalog and the managed record appears in the managed list

#### Scenario: A catalog ID is sent to a managed operation

- **WHEN** a client submits a disk catalog ID to managed Skill lookup, update, deletion, or managed attachment by ID
- **THEN** the operation returns the existing `404 skill_not_found` response and leaves the disk file and managed state intact

### Requirement: The API exposes qualified Skill attachments

Implementations supporting qualified attachments SHALL advertise `skill-references` alongside `skills`. On those implementations, Agent responses SHALL expose ordered unique `skill_refs`. Managed Skill responses SHALL expose their canonical `skill_ref`. Disk catalog entries SHALL expose `skill_ref` for built-in entries and when the workspace and optional project can be identified. Existing opaque IDs SHALL retain their resource semantics.

#### Scenario: The catalog cannot attribute a project to a workspace

- **WHEN** the server lists a project definition whose workspace cannot be established
- **THEN** the entry remains readable and omits `skill_ref`

#### Scenario: Existing selections round-trip

- **WHEN** a client reads an agent with migrated attachments and submits its returned `skill_refs`
- **THEN** the attachment order and selection behavior are preserved

#### Scenario: Built-in attachment round-trips

- **WHEN** a client attaches an available built-in reference using `skill_refs`
- **THEN** Agent reads include the saved reference in order
- **AND** the built-in reference is absent from the managed `skill_ids` projection

### Requirement: Qualified attachment writes validate and replace the full list

Agent POST and PATCH SHALL accept `skill_refs`. Omitting both attachment fields SHALL preserve attachments on PATCH and give an empty list on POST. A supplied `skill_refs` array SHALL replace the full list, including clearing it with an empty array. The API SHALL validate the resulting agent and attachments atomically.

#### Scenario: Malformed or ambiguous input

- **WHEN** a write supplies noncanonical paths, duplicate references, null, both attachment fields, or an out-of-scope reference
- **THEN** it returns `400 validation_error` with the applicable field location and changes no fields

#### Scenario: Reference availability changes

- **WHEN** a client newly attaches an unknown path or newly submits an emitted-only legacy selector
- **THEN** a well-formed unknown path returns `404 skill_not_found` and a newly introduced legacy selector returns `400 validation_error`
- **AND** a previously saved reference remains retainable in an otherwise valid edit even when its source is no longer discoverable

### Requirement: Skill installation operations are discoverable and authenticated

Supporting implementations SHALL advertise `skill-installation` alongside `skills` in `getInfo`. The API SHALL expose authenticated `GET /v1/skill-install-targets` to list supported targets and `POST /v1/skill-install-previews` to create a preview. Targets SHALL use a system-store discriminator or an opaque workspace ID and SHALL omit host filesystem paths.

#### Scenario: Available targets
- **WHEN** an authorized client lists targets
- **THEN** it sees the system-store target and, when eligible, the active workspace target with a display label

#### Scenario: Unsupported or unauthenticated client
- **WHEN** installation is unsupported or credentials are missing on a server requiring authentication
- **THEN** unavailable install routes are omitted and unauthenticated calls to available routes receive the existing bearer challenge

### Requirement: Skill installation uses explicit preview and decision requests

A strict preview request SHALL contain only the source link and target. A successful preview SHALL return `201`, an opaque preview ID and expiration, and the reviewed manifest and conflict information. `POST /v1/skill-install-previews/{preview_id}/confirm` SHALL require an explicit create or replace action. `DELETE /v1/skill-install-previews/{preview_id}` SHALL cancel an outstanding preview and return `204`.

#### Scenario: Confirm reviewed destination
- **WHEN** the client submits an allowed confirmation for the current preview
- **THEN** the operation returns `200` with the saved managed Skill or disk catalog representation for the bound destination

#### Scenario: Preview and confirmation fail safely
- **WHEN** a request is invalid, the source fetch fails, the preview is unknown or stale, or a conflict prevents the requested action
- **THEN** the API returns a documented problem status and code with no partial installation
- **AND** a preview owned by another viewer is treated as unknown

### Requirement: Skill responses can expose installation provenance

Managed Skill and disk catalog responses SHALL expose optional read-only provenance with the source link and immutable commit when available. Ordinary Skill create and patch SHALL retain strict request validation. Disk paths in installation previews and results SHALL be relative to the applicable workspace or Skill source as documented.

#### Scenario: Existing and imported records coexist
- **WHEN** a client reads Skill lists containing imported and manually created definitions
- **THEN** imported definitions carry their available provenance and manually created definitions without provenance omit it

### Requirement: Project operations are discoverable and workspace-scoped

Implementations supporting project management SHALL advertise `projects` and return `active_workspace_id` in `getInfo`. They SHALL expose authenticated POST and GET on `/v1/workspaces/{workspace_id}/projects` and GET, PATCH and DELETE on `/v1/workspaces/{workspace_id}/projects/{project_id}`. Project responses SHALL contain opaque `id` and `workspace_id`, `name`, and nullable workspace-relative `directory`.

#### Scenario: Complete project lifecycle

- **WHEN** a client creates, reads, patches, and deletes a project
- **THEN** create returns 201 with the Project and its Location, read and patch return 200 with the Project, and delete returns 204
- **AND** patch preserves the identity and workspace

#### Scenario: List projects in a workspace

- **WHEN** a client lists projects in a visible workspace
- **THEN** it receives only that workspace's projects in ascending opaque ID order with shared cursor pagination, including an empty page when no projects exist

#### Scenario: Unknown or inaccessible resource

- **WHEN** the workspace in a project route is unknown or unavailable to the caller
- **THEN** the API returns `404 workspace_not_found`
- **AND** a project ID that is unknown or belongs to another workspace on a visible workspace route returns `404 project_not_found`

#### Scenario: Protected operations and capability discovery

- **WHEN** a request lacks valid credentials on a bearer-protected implementation
- **THEN** project operations return `401 unauthorized` with the bearer challenge
- **AND** implementations without `projects` omit the project routes

### Requirement: Project writes validate names and directories

Project create SHALL require a nonblank name and accept an optional nullable directory. Merge patch SHALL change only supplied name and directory fields. Names SHALL be trimmed with case-sensitive comparison within the workspace. A nonnull directory SHALL be a relative path resolving to an existing accessible directory within that workspace. Invalid inputs SHALL return `400 validation_error` with the offending field.

#### Scenario: Edit the name or clear the directory

- **WHEN** a client patches only the name or explicitly sets the directory to null
- **THEN** the other field retains its value
- **AND** an omitted or null directory creates a valid directoryless project

#### Scenario: Invalid request leaves storage intact

- **WHEN** a write supplies an unknown or immutable field, a null or blank name, or an absolute, missing, inaccessible, escaping or nondirectory path
- **THEN** the API returns a Problem response and the write has no effect

#### Scenario: Conflicting name is scoped to its workspace

- **WHEN** a create or rename requests a name already used in that workspace after trimming
- **THEN** the API returns `409 project_name_conflict` and commits no changes
- **AND** the same name in another workspace is valid
- **AND** a pre-existing duplicate remains editable when its comparison name is unchanged

### Requirement: Project deletion preserves session membership

The API SHALL reject deletion with `409 project_in_use` while any session references the project. Deletion and session creation SHALL prevent dangling references under concurrent requests. Project deletion SHALL leave workspace files and agent attachments intact.

#### Scenario: Deletion races with session creation

- **WHEN** project deletion and session creation for the same project race
- **THEN** either session creation succeeds and deletion conflicts, or deletion succeeds and creation fails with `404 project_not_found`

#### Scenario: Delete after the last session is removed

- **WHEN** a client deletes a project after deleting its last session
- **THEN** project deletion succeeds and later reads return `404 project_not_found`

### Requirement: Sessions can be created and filtered by project

With `projects`, `createSession` SHALL accept optional nullable `project_id` in either creation mode and persist a valid reference. Create, read, list and update responses SHALL include the stored nullable `project_id`. `listSessions` SHALL accept `project_id`, intersect it with `agent_id` when supplied, and preserve newest-updated ordering and cursor pagination. Session patch SHALL preserve membership unless `session-project-move` is advertised and `project_id` is supplied.

#### Scenario: Use the stored membership

- **WHEN** an eligible agent or valid inline request creates a session for a visible project in the active workspace
- **THEN** the session reports that project ID and later reads and turns use the same membership after a project rename or directory update
- **AND** the filtered list contains only matching sessions across all pages

#### Scenario: Preserve projectless sessions

- **WHEN** creation omits `project_id` or submits null, or a supporting server reads a pre-existing projectless session
- **THEN** the session's project ID is null
- **AND** the unfiltered session list continues to include projectless sessions

#### Scenario: Unknown or incompatible project

- **WHEN** a valid create or list request selects a project that is unknown or outside the active workspace
- **THEN** the API returns `404 project_not_found`
- **AND** a rejected create persists neither a session nor an inline agent
- **AND** a project selection preserves existing agent eligibility rules and errors

#### Scenario: Project selection is optional for existing clients

- **WHEN** a client sends a malformed project ID, supplies `project_id` on session patch without `session-project-move`, or sends a project creation or list selector to an implementation without `projects`
- **THEN** the implementation returns `400 validation_error` for `project_id`

### Requirement: Patch session membership

Servers supporting moves SHALL advertise `session-project-move` alongside `projects`. Authenticated `PATCH /v1/sessions/{session_id}` with `application/merge-patch+json` SHALL accept an opaque project ID or null in `project_id`. Omission SHALL preserve membership. The server SHALL apply all supplied fields atomically under existing session and workspace access checks and return the updated session with 200.

#### Scenario: Assign, switch and detach

- **WHEN** the client sets project_id to A, then B, then null
- **THEN** each response and subsequent read show the same session ID and the requested membership
- **AND** filtered lists reflect each change and repeating a destination leaves membership unchanged

#### Scenario: Validate the whole patch

- **WHEN** a client combines a title change with a malformed project_id or an unknown field
- **THEN** the response is 400 validation_error and no fields change

#### Scenario: Inaccessible project

- **WHEN** a well-formed destination does not exist or is outside the active workspace
- **THEN** the response is 404 project_not_found and no fields change

#### Scenario: Busy session

- **WHEN** a client requests a different membership during an active turn or scenario
- **THEN** the response is 409 session_busy and no fields change

### Requirement: The API exposes a contextual Skill catalog

Implementations offering contextual Skill discovery SHALL advertise `project-skill-catalog` alongside `projects`, `agents`, `skills` and `skill-references`. Authenticated `GET /v1/skill-catalog` (`listSkillCatalog`) SHALL expose a paginated list of metadata with IDs, names, descriptions, origin, scope labels and qualified references. The operation SHALL accept the optional `include_built_in` boolean, defaulting to false. Existing managed and disk Skill operations SHALL retain their current representations and behavior.

#### Scenario: List every visible scope

- **WHEN** a client lists the catalog without selectors
- **THEN** it sees global managed definitions, the active workspace definitions, and eligible definitions of stored projects in that workspace
- **AND** entries report `origin` as `global`, `workspace` or `project`
- **AND** workspace and project entries carry their opaque scope ID and display label, with the current project name as the project label
- **AND** global entries have no scope ID and use the label `Global`

#### Scenario: Page through metadata

- **WHEN** a client lists a catalog with multiple definitions sharing a name
- **THEN** the definitions remain distinct and pages over an unchanged result have no skipped or duplicate entries
- **AND** the catalog uses the shared `{items, next_cursor}` envelope and limit bounds
- **AND** the catalog exposes metadata and canonical `skill_ref` values while omitting bodies, raw frontmatter and absolute paths

#### Scenario: Client requests built-in definitions in context

- **WHEN** an authorized client sets `include_built_in=true` on a supporting contextual catalog
- **THEN** it also includes built-in definitions with origin `built-in`, the scope label `Built-in`, their qualified reference, and no scope ID
- **AND** a valid project or agent selector retains built-in entries and applies its existing rules to other origins before pagination

### Requirement: Context selectors restrict the Skill catalog

The catalog SHALL accept optional `project_id` and `agent_id` query selectors. A project selector SHALL restrict project entries to that project. An agent selector SHALL restrict results to scopes eligible for that agent to attach. Both selectors SHALL intersect before pagination. The catalog SHALL return `404 project_not_found` or `404 agent_not_found` for an unknown or out-of-scope selector.

#### Scenario: Select an agent and project

- **WHEN** a client selects a visible global or active-workspace agent and a visible project in the active workspace
- **THEN** the result contains eligible global, workspace, and selected project definitions whether or not they are attached
- **AND** a canonical reference offered for an active agent can be submitted as a new attachment while its definition remains available

#### Scenario: Select an agent without a project

- **WHEN** a client selects a visible agent and omits the project selector
- **THEN** the result includes eligible definitions across all stored projects in the active workspace

#### Scenario: A selector is malformed

- **WHEN** a request supplies an empty or malformed `project_id` or `agent_id`
- **THEN** the API returns `400 validation_error` with the offending field

#### Scenario: Show project changes without a restart

- **WHEN** a client creates, renames, moves, clears the directory of, or deletes a project
- **THEN** subsequent catalog reads reflect the current project names and eligible directories
- **AND** a directoryless or unavailable project still allows eligible workspace and global definitions

### Requirement: Agent scope is exposed through the v1 API

Implementations supporting agent scope SHALL advertise `agent-scope` in `getInfo` and include nullable `active_workspace_id`, an opaque ID for the active workspace. Agent responses SHALL include nullable `workspace_id`, with null representing global scope. The server SHALL resolve the active workspace for listing and new session selection.

#### Scenario: A client connects to a server with agent scope
- **WHEN** a client reads `getInfo` from a server advertising `agent-scope`
- **THEN** it receives the active workspace ID or null when there is no workspace

#### Scenario: A client reads agent scope
- **WHEN** an Agent is returned by a create, list, get, update, or archive operation on a server advertising `agent-scope`
- **THEN** the response includes its stored workspace ID or null for global scope

### Requirement: Agent writes accept workspace scope

Agent create and patch SHALL accept optional nullable `workspace_id`. Omission on create SHALL default to global. Omission on patch SHALL preserve the binding. Explicit null SHALL set global scope. A supplied non-null ID SHALL match the active workspace. Invalid values SHALL return `400 validation_error` for `workspace_id` and leave storage intact.

#### Scenario: Bind and clear scope
- **WHEN** a client creates an Agent with the active workspace ID, patches another field, and then patches `workspace_id` to null
- **THEN** the workspace binding survives the unrelated edit and the final response reports global scope under the same Agent ID

#### Scenario: Establish a workspace binding on edit
- **WHEN** a client patches a global Agent with the active workspace ID
- **THEN** the response reports the new binding under the same Agent ID

#### Scenario: Reject an invalid or unavailable workspace
- **WHEN** a client supplies an invalid ID, an ID different from the active workspace, or a non-null ID without an active workspace
- **THEN** the write fails with `400 validation_error` for `workspace_id`, with no changes applied

### Requirement: New sessions require an eligible agent

On implementations advertising `agent-scope`, `createSession` by agent reference SHALL return `404 agent_not_found` for an agent bound to another workspace or for any workspace-bound agent when there is no active workspace. An ineligible request SHALL leave storage intact. Existing session operations SHALL continue to resolve the stored agent reference.

#### Scenario: A client submits an ineligible agent ID directly
- **WHEN** a client posts a known workspace-bound agent ID outside that workspace
- **THEN** the API returns `404 agent_not_found` and creates no session

#### Scenario: Existing session and new selection are evaluated separately
- **WHEN** a global agent with an existing chat becomes workspace-bound and a client outside that workspace accesses the chat
- **THEN** the chat is still readable and resumable with the original agent ID
- **AND** a new session by that agent ID is rejected in that context

### Requirement: Memory v2 writes replace retired v1 operations

Servers advertising `memory-write-v2` SHALL serve POST `/v2/memory/entries`, POST `/v2/sessions/{session_id}/memory/entries`, and PATCH `/v2/memory/entries/{entry_id}`. They SHALL retire POST `/v1/memory/entries` and PATCH `/v1/memory/entries/{entry_id}` as part of the same cutover and return `410 memory_write_version_retired` for authorized requests to those operations. Existing v1 Memory reads and soft deletion SHALL remain available.

#### Scenario: Create in resolved session context

- **WHEN** a client posts valid text and optional metadata to the v2 session memory collection
- **THEN** the URL's session ID selects an accessible stored session whose resolved context the harness uses to create or deduplicate the entry

#### Scenario: Attempt a superseded v1 write

- **WHEN** an authorized client calls the retired v1 POST or PATCH on a server advertising `memory-write-v2`
- **THEN** it receives `410 memory_write_version_retired` as a problem document identifying the v2 replacement
- **AND** the memory store receives no mutation

#### Scenario: Read across API versions

- **WHEN** an entry is created through v2 and a client uses its ID with the existing v1 read selectors or soft-delete endpoint
- **THEN** the v1 operation addresses the same entry and applies its existing visibility or deletion rules

### Requirement: Clients can discover a pending input request

Implementations supporting HTTP structured input SHALL advertise `user-input` in `getInfo` and include `waiting_for_user` in every Session representation. Authenticated `listPendingUserInput` at `GET /v1/sessions/{session_id}/user-input` SHALL return `200` with an `items` array containing the pending request visible to the caller or an empty array. The existing active turn remains reserved while waiting.

#### Scenario: Reload during a wait

- **WHEN** the intended user retrieves or lists sessions during a pending wait
- **THEN** the affected session has `waiting_for_user: true` and the original `active_turn_id`
- **AND** `listPendingUserInput` returns that request independently of stream retention
- **AND** creating another turn or deleting the session returns `409 session_busy`

#### Scenario: No input is pending

- **WHEN** an existing session has no pending request visible to the caller
- **THEN** its waiting indicator is false and the pending list is empty

### Requirement: Structured input has stable identifiers and ordered display data

A request SHALL carry opaque `id` and `turn_id` values and an ordered, nonempty `questions` array. Each question SHALL carry its opaque `id`, nonblank `text`, `mode` of `single` or `multiple`, and an ordered, nonempty `options` array. Options SHALL carry opaque `id`, nonblank `label` and optional `description`. Text SHALL be literal display data. The transport SHALL convey no permission or approval.

#### Scenario: Event and discovery agree

- **WHEN** a client encounters the same request through SSE and the pending operation
- **THEN** request, question and option IDs, order and display data agree

### Requirement: Clients can answer or dismiss a pending request

Authenticated `answerUserInput` and `dismissUserInput` SHALL accept POSTs at `/v1/sessions/{session_id}/user-input/{request_id}/answer` and `/dismiss` under the same resource. Answer accepts a strict JSON object with an `answers` array conforming to the harness answer rules. Dismissal takes no body. Both operations SHALL return `202` after committing the outcome and SHALL resume the original turn asynchronously.

#### Scenario: One submission mixes answer types across questions

- **WHEN** a submission has one entry per question, each with its `question_id` and either valid `option_ids` or nonblank `text`
- **THEN** the server accepts the submission whether it uses one answer type or both across different questions

#### Scenario: Resolve an input request

- **WHEN** the intended user answers or dismisses a pending request
- **THEN** the response identifies the request and turn and the `answered` or `dismissed` outcome
- **AND** the request disappears from the pending list and the session ceases waiting for that request
- **AND** the original turn continues with one result linked to the original tool call

### Requirement: Invalid or stale input uses problem documents

Input operations SHALL use the existing `application/problem+json` format. The server SHALL leave the wait unchanged on validation failure and prevent duplicate results on retries and races.

#### Scenario: Invalid answer

- **WHEN** an answer omits a question, contains a foreign option ID, violates selection cardinality, or combines options and text in one entry
- **THEN** it returns `400 validation_error` and leaves the request pending

#### Scenario: Unknown or resolved request

- **WHEN** a resolution targets an unknown request, a request outside the session, or one unavailable to the caller
- **THEN** it returns `404 user_input_not_found`
- **WHEN** a resolution instead targets a request the caller could act on that has already been answered, dismissed or cancelled
- **THEN** it returns `409 user_input_not_pending`

#### Scenario: Unknown session or unauthenticated request

- **WHEN** an input operation targets an unknown session
- **THEN** it returns `404 session_not_found`
- **WHEN** an input operation lacks valid credentials on a token-protected deployment
- **THEN** it returns the existing `401` problem

### Requirement: Input events follow committed state

The turn SSE stream SHALL publish `user_input.requested` after the pending request is durable and `user_input.resolved` after answer or dismissal commits, before streaming resumed work. Both SHALL include the same request payload as discovery and the original turn ID. A resolution event SHALL identify the outcome while keeping submitted answers in the normal result path.

#### Scenario: Observe a request and its resolution

- **WHEN** an authorized client watches a turn that requests input and the user responds
- **THEN** the stream emits the request followed by its resolution and any ensuing execution events
- **AND** the wait keeps the stream open with normal heartbeats

#### Scenario: Discover a restored wait after replay expires

- **WHEN** a process restart restores a wait whose SSE history is unavailable
- **THEN** a request for unavailable replay returns `410 events_expired`
- **AND** the client can load pending input and open a fresh stream for subsequent events on the original turn

### Requirement: Repetition interruption is available live and in session history

Implementations advertising `stream-repetition-detection` in `getInfo` SHALL publish `model.interrupted` before `turn.failed` when a repetition stops generation. The interruption event SHALL carry the turn ID, step, assistant author, partial message ID, and an `interruption` object with kind `repetition_detected`, the triggering part (`text` or `reasoning`), and a nonempty sample of at most 80 Unicode code points from one copy of the fragment.

#### Scenario: Live clients receive the interruption
- **WHEN** a model response stops on a detected repetition
- **THEN** the SSE stream publishes one `model.interrupted` event followed by one terminal `turn.failed`
- **AND** the terminal event and `getTurn` report reason `repetition_detected` with human-readable detail and no backend error kind
- **AND** the interruption event's author matches the stored assistant message's author

#### Scenario: Clients recover the interruption from transcript history
- **WHEN** a client reads the interrupted assistant message through `listMessages`, including after SSE retention expires
- **THEN** its generation metadata has `finish_reason: interrupted` and carries the same `interruption` object, including the originating turn ID
- **AND** the message ID matches the live interruption event and its typed content contains the preserved partial generation

#### Scenario: Existing response shapes remain readable
- **WHEN** a client fetches a message with no repetition interruption
- **THEN** the interruption object is absent

### Requirement: Conformance can trigger streamed repetition

Implementations advertising `stream-repetition-detection` in conformance mode SHALL support the reserved prompt `/repeat` on their conformance backend. It SHALL produce incrementally streamed reasoning with an exact loop long enough to exercise detection under the conformance profile, followed by further output only if consumption continues.

#### Scenario: Repetition fixture can be tested over HTTP
- **WHEN** the conformance suite starts a turn containing `/repeat` on an implementation advertising the capability
- **THEN** the suite can observe the interruption event and verify the durable message and turn through the normal HTTP operations

### Requirement: The Agent API advertises and configures system information tools

Implementations supporting the suite SHALL advertise `agent-system-information` in Info. Existing authenticated Agent create and update operations SHALL accept optional boolean `system_information_enabled`. Agent responses SHALL include its effective value when support is advertised. The suite SHALL use existing turn operations.

#### Scenario: An older client creates an Agent
- **WHEN** a client creates an Agent against a supporting server and omits the new field
- **THEN** the server returns the Agent with `system_information_enabled` set to false

#### Scenario: A client reads and edits the setting
- **WHEN** a client detects support in Info and enables the setting through Agent management
- **THEN** subsequent Agent reads return true and normal update omission preserves it

#### Scenario: A client supplies an invalid setting
- **WHEN** an Agent create or update includes null or a non-boolean value in the opt-in field
- **THEN** the request fails validation without saving any part of the change

### Requirement: Versioned turn submission interprets plain slash text

`submitSessionInput` at `POST /v2/sessions/{session_id}/turns` SHALL accept the `createTurn` input shape. It SHALL apply the session command parsing and escaping rules to `text`. Command input SHALL use the same admission, response and event contract as structured invocation. Ordinary input SHALL return the existing `202 Turn` with Location. The `/v1` turn submission SHALL retain literal input and its existing response contract.

#### Scenario: Plain and structured command inputs agree

- **WHEN** a caller submits `{"text":"/search release notes"}` or invokes `search` with arguments `release notes` in an equivalent session context
- **THEN** both run the same action with the same result shape and produce the same kind of invocation receipt and events
- **AND** an unknown command in either input form returns the same problem code

#### Scenario: Escaped text and typed content are literal

- **WHEN** a caller sends `text` beginning with `//` or sends `content` containing text parts beginning with a slash
- **THEN** the escaped shorthand removes one leading slash and typed content preserves its parts
- **AND** both start ordinary turns without command provenance

#### Scenario: Ordinary text retains turn options

- **WHEN** a caller sends ordinary text, a bare slash, a slash followed immediately by whitespace, or escaped text with ordinary turn overrides
- **THEN** the request uses normal turn validation, overrides and event streaming

#### Scenario: Slash command input rejects turn overrides

- **WHEN** command-aware shorthand dispatches a command and contains nonempty `overrides`
- **THEN** the response is `400 validation_error` before command admission

### Requirement: The built-in documentation capability is advertised

Servers that load the packaged documentation artifact SHALL advertise `built-in-documentation` in `getInfo`. Servers without it SHALL omit the capability. The capability SHALL NOT introduce a new endpoint.

#### Scenario: A loaded artifact is advertised

- **WHEN** a client reads `getInfo` from a server with a valid documentation artifact
- **THEN** `built-in-documentation` appears in `capabilities`

#### Scenario: An absent artifact is omitted

- **WHEN** a client reads `getInfo` from a server without a loaded documentation artifact
- **THEN** `built-in-documentation` does not appear in `capabilities`

#### Scenario: No documentation endpoint is added

- **WHEN** a client discovers a server advertising `built-in-documentation`
- **THEN** documentation is available through the existing memory operations
- **AND** no new documentation endpoint is required

### Requirement: Memory entries expose origin and audiences

`MemoryEntry` SHALL include `origin` of `stored` or `built-in`, `audiences` containing `user` or `developer`, and nullable `document` and `heading`. Stored entries SHALL use empty audiences and null document and heading. Built-in entries SHALL use nonempty audiences and values for both document and heading.

#### Scenario: A stored entry is represented

- **WHEN** a client reads a stored memory entry
- **THEN** its origin is `stored`, its audiences are empty, and document and heading are null

#### Scenario: A built-in entry is represented

- **WHEN** a client reads a built-in documentation entry
- **THEN** its origin is `built-in`, its audiences are nonempty, and document and heading identify the source section

#### Scenario: Older clients ignore the fields

- **WHEN** a client validates an unchanged stored memory response that includes the new fields
- **THEN** the fields remain additive within v1

### Requirement: Memory read operations accept documentation selectors

Memory list and search SHALL accept optional `origin` of `stored` or `built-in` and optional `audience` of `user`, `developer`, or `all`. Omitting both SHALL select stored entries. Supplying an audience without an origin SHALL imply `built-in`. `origin=stored` with an audience, or any invalid value, SHALL return `400 validation_error`. Results SHALL keep the existing envelope and pagination shape.

#### Scenario: Default reads use stored memory

- **WHEN** a client omits both selectors
- **THEN** the response contains only stored entries

#### Scenario: Selectors choose documentation

- **WHEN** a client supplies an audience or `origin=built-in`
- **THEN** the response contains only built-in documentation matching the selection

#### Scenario: Invalid selectors are rejected

- **WHEN** a client supplies an invalid origin or audience, or combines `origin=stored` with an audience
- **THEN** the API returns `400 validation_error` with the offending parameter

#### Scenario: A cursor stays within the selected source

- **WHEN** a client follows a cursor produced for a documentation query
- **THEN** the next page continues the same source and filters
- **AND** no stored entry appears in the documentation page

### Requirement: Documentation mutations return the read-only problem

PATCH and DELETE on a built-in documentation ID SHALL return `409 memory_read_only` with a problem document. An unknown ID SHALL return `404 memory_not_found`. The response SHALL identify the requested ID and no mutation SHALL occur.

#### Scenario: A patch is rejected

- **WHEN** a client patches a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** the documentation artifact remains unchanged

#### Scenario: A delete is rejected

- **WHEN** a client deletes a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** the entry remains readable

#### Scenario: An unknown ID remains not found

- **WHEN** a client patches or deletes an ID that is neither stored nor built-in
- **THEN** the API returns `404 memory_not_found`

### Requirement: Memory statistics expose documentation counts

The memory statistics response SHALL include optional `documentation` metadata reporting whether built-in documentation is available and its chunk counts by audience. Stored total, deleted, scope, and project counts and the last stored write time SHALL exclude documentation.

#### Scenario: Documentation counts are present

- **WHEN** a client reads statistics with documentation available
- **THEN** the response reports each available audience and its chunk count

#### Scenario: Documentation is unavailable

- **WHEN** a client reads statistics without a loaded artifact
- **THEN** the response reports documentation as unavailable

### Requirement: Session backend failure history
Servers advertising `session-backend-errors` SHALL expose `listSessionBackendErrors` at `GET /sessions/{session_id}/backend-errors` under message history authorization. It SHALL return only failed turns with reason `backend_error` in stable completion order using standard limit, opaque cursor, items and next_cursor semantics. Existing message and event formats SHALL remain unchanged.

#### Scenario: Recover a failed turn
- **WHEN** an authorized client reads history after event expiry
- **THEN** the entry includes turn_id, reason, safe human-readable detail, finished_at, nullable after_message_id and available error_kind and source matching the turn
- **AND** the anchor identifies a visible message or is null when no anchor is available

#### Scenario: Unsafe diagnostic
- **WHEN** a stored failure contains credentials, raw provider payloads, prompts or tool arguments
- **THEN** history excludes that material and supplies a safe explanation even when the original detail cannot be reused

#### Scenario: Page across mixed outcomes
- **WHEN** two backend failures surround a cancellation, a tool failure and a successful turn and the client follows pages of size one
- **THEN** it receives each backend failure once in order and no other outcomes

#### Scenario: Access isolation
- **WHEN** a caller lacks session access or requests an unknown session
- **THEN** the response follows listMessages authorization and missing-session rules and exposes no failure data

#### Scenario: Stored statistics are unchanged

- **WHEN** documentation is available
- **THEN** stored totals, deleted counts, scope counts, project counts, and last write time describe only stored memory

### Requirement: Explicit managed Skill selections block deletion
Servers advertising agent-roles SHALL return 409 skill_in_use when an agent or role explicitly selects the managed Skill, including archived records. Existing attachment and integration blockers still apply. An explicit exclusion or selection solely by release defaults SHALL NOT block deletion. New explicit managed selections SHALL validate the target atomically with deletion.

#### Scenario: Delete a default-selected Skill
- **WHEN** an agent inherits a managed Skill solely from release defaults
- **THEN** the Skill can be deleted and stops appearing in the next resolved configuration

#### Scenario: Delete a Skill pinned by an archived role
- **WHEN** an archived role explicitly selects a managed Skill
- **THEN** deletion returns 409 until the explicit choice is removed

#### Scenario: Delete races with a new pin
- **WHEN** a managed Skill deletion races with an explicit selection
- **THEN** selection commits and deletion conflicts, or deletion commits and selection returns 404 skill_not_found

### Requirement: Role management is discoverable
Servers advertising `agent-roles` SHALL provide authenticated v1 role list, detail, create, patch, duplicate, reference listing, archive and restore operations plus read-only version defaults. Lists SHALL support cursor pagination. Missing resources SHALL return 404, conflicting names and referenced archives 409, malformed or unknown request fields 400.

#### Scenario: Inspect archive blockers
- **WHEN** archival returns a referenced-role conflict
- **THEN** the operator can page through all blocking IDs with agent names and archive state

#### Scenario: Discover version defaults
- **WHEN** an authenticated client requests defaults for a supported context
- **THEN** it receives the server's applicable choices and release identity without supplying agent settings

### Requirement: Clients can distinguish inheritance from explicit settings
Agent create and patch SHALL accept an optional layered settings object with optional role ID and overrides. Role creation SHALL require only a name. Reads SHALL distinguish defaults, role values, individual choices and resolved configuration. Legacy v1 requests without the extension SHALL preserve existing omission semantics. Conflicting representations SHALL fail atomically.

#### Scenario: Opt into defaults without a role
- **WHEN** a client creates an agent with name, backend and an empty layered settings object
- **THEN** the response contains no assigned role or individual overrides and resolves server defaults

#### Scenario: Preserve legacy omission
- **WHEN** a legacy client omits integration and memory selections during creation
- **THEN** both selections remain empty as specified by the original v1 contract

#### Scenario: Reset one value
- **WHEN** a patch resets one override, explicitly sets another to false and omits a third
- **THEN** only the first inherits, the second is pinned off and the third is unchanged

#### Scenario: Reject mixed writes
- **WHEN** a request combines layered settings and legacy capability selections
- **THEN** the server returns 400 and no partial update is visible

### Requirement: Version the combined read permission

The server SHALL advertise `memory-permissions-v2` for the cutover. POST on `/v2/agents` and `/v2/roles` and PATCH on their item paths SHALL keep existing authorization, settings validation and response conventions. Memory choices SHALL be limited to `memory_read`, `memory_add`, `memory_update`, `memory_delete`. Existing reads SHALL return canonical choices. The corresponding v1 writes SHALL be retired.

#### Scenario: Invalid permission
- **WHEN** an authorized settings write supplies `memory_search` or `memory_list` as a permission in a selection or override
- **THEN** it returns 400 validation_error without persisting any part of the request

#### Scenario: Retired operation
- **WHEN** an authorized client uses a superseded v1 create or patch operation
- **THEN** the server returns 410 memory_permissions_version_retired with the replacement route and performs no write

#### Scenario: Observe effective settings
- **WHEN** a client saves only read and retrieves the agent through v1
- **THEN** the memory selection contains only `memory_read` and the effective settings reflect the same choice

### Requirement: Memory responses expose creation context

Every HTTP memory entry SHALL include nullable `workspace_id`, `project_id`, `session_id`, `turn_id`, `agent_id`, `user_id`, `backend_id`, `model` and `method` in `source`. New stored entries SHALL identify the method. Clients SHALL have no authority to populate this object.

#### Scenario: Read a record with partial provenance
- **WHEN** a client lists, searches or fetches a legacy entry or built-in document
- **THEN** all unknown source fields are null and previously recorded values are preserved

#### Scenario: Create via HTTP
- **WHEN** a client creates a new session note with misleading model and method metadata
- **THEN** the response identifies method api with null backend and model and retains metadata separately

### Requirement: Discover and select session roles
Servers supporting session roles SHALL advertise `session-roles` alongside `agents` and `agent-roles`. Both forms of `POST /v1/sessions` SHALL accept optional `session_role_ids`, an array of opaque active role IDs defaulting to empty. Repeated IDs SHALL collapse in first occurrence order. Invalid requests SHALL create no session.

#### Scenario: Select multiple roles
- **WHEN** a user submits IDs A, B, A with an eligible agent
- **THEN** creation returns 201 with Location and session role IDs A, B

#### Scenario: Reject unavailable roles
- **WHEN** a valid selection also includes an unknown or archived role
- **THEN** creation fails with `404 role_not_found` or `409 role_archived` respectively

#### Scenario: Reject invalid input or edits
- **WHEN** creation supplies null, a non-array or malformed ID, or a session patch supplies `session_role_ids`
- **THEN** the server returns `400 validation_error` without changing state

### Requirement: Report role sources separately
With `session-roles`, each Session representation SHALL include `agent_role_ids` for current agent membership, `session_role_ids` for stored assignments and `unavailable_session_role_ids` for the missing or archived subset. Empty collections SHALL be arrays. The existing `agent` field SHALL continue describing the agent's own configuration.

#### Scenario: Read after changes
- **WHEN** the agent switches to role B and session role C is archived
- **THEN** list, get and rename responses show B under agent roles and C under both stored and unavailable session roles

#### Scenario: Legacy creation
- **WHEN** a client omits the field with either creation mode
- **THEN** the response reports empty session and unavailable lists and existing agent behavior is preserved

### Requirement: Session membership representation
Every full Session response SHALL include `session_participants` with one user and one to four ordered agents carrying opaque `id` and `kind` (`user` or `agent`). Only agents SHALL include `agent_id` and, with `session-roles`, individual `session_role_ids`. Group agents SHALL include `display_name`. Top-level agent and role fields SHALL describe the first agent. Author-derived `participants` and viewer semantics SHALL remain unchanged.

#### Scenario: Empty session and later tool use
- **WHEN** a client creates an empty single-agent chat, runs a tool and lists, retrieves or renames the session
- **THEN** the new list always contains the same pair while the legacy list starts with the configured agent and grows to include all persisted authors

#### Scenario: Strict input
- **WHEN** a client supplies `session_participants` in creation or patch input or `participant_id` in turn input
- **THEN** the server rejects the unknown field with 400 validation_error and makes no change

### Requirement: Group creation input
Servers offering group chats SHALL advertise `multi-agent-chats` with `agents` and `session-roles`. The new `agent_participants` array SHALL accept one to four strict objects with required `agent_id`, `display_name` and optional `session_role_ids` under existing eligibility and role validation rules. It MUST exclude top-level agent, inline configuration and role selection fields.

#### Scenario: Invalid group
- **WHEN** a request mixes modes, supplies invalid names, count or unknown fields
- **THEN** it fails with 400 validation_error without creating a session

#### Scenario: Invalid last member
- **WHEN** the final participant references an archived role
- **THEN** creation fails with 409 role_archived and no membership is saved

### Requirement: Address ordinary input
Both createTurn and submitSessionInput SHALL accept optional `recipient_ids` for ordinary messages, including typed parts. Values MUST form a nonempty array of distinct local agent participant IDs. Invalid selections SHALL return 400 validation_error before admission. Success SHALL return 202 and Location for the first running Turn. Each selected Turn SHALL expose its participant_id and shared user_message_id.

#### Scenario: Order independent of selection
- **WHEN** the caller submits B then A in a chat ordered A then B
- **THEN** the response identifies A and the later turn for B references the same stored message

#### Scenario: Reject bad selection
- **WHEN** the field is null, empty, repeated in its entries or includes a user or unknown membership
- **THEN** no input, selection or turn is committed

### Requirement: Read and stop selected work
Full group Session responses SHALL expose `recipient_ids` for the next default and `pending_turns` in execution order, each with participant_id and user_message_id. The active turn SHALL remain separate. POST /v1/sessions/{session_id}/messages/{message_id}/cancel SHALL stop all work for that input idempotently and return 200 with the Session. Existing cancelTurn SHALL target only its named turn.

#### Scenario: Stale stop
- **WHEN** cancellation is retried for a completed message after a later message starts
- **THEN** the later turn and queue remain unchanged

#### Scenario: Observe advancement
- **WHEN** A terminates with B and C previously pending
- **THEN** the session identifies B's active turn and only C remains pending

### Requirement: Group messages while answers are pending
In chats with multiple agent participants, createTurn and submitSessionInput SHALL reject new user messages with HTTP 409 and problem code `answers_pending` until the last answer ends, including during waits and handoffs. The rejection MUST leave history, recipients and execution unchanged. The rule SHALL depend on membership count regardless of recipient count.

#### Scenario: Only one recipient
- **WHEN** A alone is selected in a group and the user submits another message during A's approval wait
- **THEN** the API returns 409 answers_pending and still accepts approval answers and cancellation

### Requirement: Stop all outcomes
Group Stop all SHALL preserve any partial visible assistant answer marked `cancelled` in history and close pending approvals. Every waiting turn SHALL become `cancelled` without starting. Clients SHALL be able to read each cancellation by message and participant after reload, separately from pending work.

#### Scenario: Inspect after stopping
- **WHEN** A has finished, B has streamed text and C is waiting when Stop all succeeds
- **THEN** A's answer is unchanged, B's partial answer is marked cancelled, C has a cancelled outcome without output and no work remains pending

### Requirement: Participant references in history and streams
Messages, output tool calls and participant-produced turn and session events SHALL expose `participant_id` referencing the corresponding session membership. Unassigned records SHALL omit it. Embedded messages, paginated history and replay SHALL agree. Existing author, source, tool, sequence and event identities SHALL remain intact.

#### Scenario: Tool round trip
- **WHEN** a client resumes at a model delta and later reads the assistant call and result in history
- **THEN** the delta, assistant response, call, tool events and result all identify the agent participant
- **AND** the tool result retains its own producer

#### Scenario: Different producers
- **WHEN** a user submits a template command and the turn recalls memory
- **THEN** the invocation event and corresponding user message identify the user participant
- **AND** the recall retains its memory author without a participant ID

#### Scenario: Automated updates
- **WHEN** a session receives a project-wide board refresh notice
- **THEN** the event omits the participant ID

### Requirement: Paginated directories support optional name order
Servers advertising `catalog-name-sort` SHALL accept `sort=name` on every supported operation among `listSkills`, `listDiskSkills`, `listSkillCatalog`, `listAgents`, `listRoles`, `listRoleAgents` and `listProjects`. This explicit option SHALL override the default order after filtering and before pagination. Omission SHALL preserve existing order and cursor behavior. Unsupported sort values SHALL return HTTP 400 with `validation_error`.

#### Scenario: Compatibility
- **WHEN** a client lists managed Skills without sort on a server supporting name order
- **THEN** pages retain ascending opaque ID order even when names sort differently

#### Scenario: Invalid order
- **WHEN** a client requests `sort=unknown` on a supported directory
- **THEN** the response is HTTP 400 with code `validation_error`

### Requirement: Name order spans the eligible directory
For `sort=name` the server SHALL compare Unicode case-folded names in ascending code point order with maximal ASCII digit runs compared by numeric value, then break equal-name ties by ascending opaque ID. Following opaque cursors with unchanged sort, filters, scope and data SHALL return every eligible entry exactly once, regardless of page size.

#### Scenario: Filtering precedes ordering and limiting
- **WHEN** a workspace has Tool 10 and tool 2, another workspace has Alpha, and the client lists the first workspace's projects by name with limit one
- **THEN** the first page contains tool 2 and the second contains Tool 10 with no further cursor

#### Scenario: Ties cross page boundaries
- **WHEN** eligible entries named item 02 and Item 2 have different IDs and the page size is one
- **THEN** the lower ID appears first and the other ID appears exactly once on the next page

### Requirement: Optional execution identity on v1 output
Message responses, including messages embedded in events, and run-produced events SHALL expose the opaque turn_id when linked. Existing event identifiers SHALL agree with the originating turn. Unlinked records SHALL omit the field. Clients MUST NOT supply execution identity in createTurn input.

#### Scenario: Compare history with live output
- **WHEN** a client streams a tool turn and later reads its committed messages
- **THEN** the input, assistant and tool messages and their live representations carry the accepted turn ID and the terminal event agrees with its nested turn

#### Scenario: Read older messages
- **WHEN** a page spans unlinked history and a new turn
- **THEN** only linked messages include turn_id and ordering and pagination are preserved

#### Scenario: Attempt to choose a turn ID
- **WHEN** createTurn input includes turn_id
- **THEN** validation rejects it with HTTP 400 without admitting a turn

### Requirement: Negotiate group mentions
Servers supporting mentions SHALL advertise group-chat-mentions alongside multi-agent-chats and expose boolean mentions_enabled on full Sessions. It SHALL be derived from roster eligibility, never set by a client. New groups SHALL reject names that are not mentionable.

#### Scenario: Reserved name
- **WHEN** a client creates a group with agents named User and Reviewer
- **THEN** HTTP 400 validation_error is returned and no session is created

#### Scenario: Legacy incompatible group
- **WHEN** a stored group has a multiword or reserved participant name
- **THEN** mentions_enabled is false and mention syntax remains literal

### Requirement: Opt into routing on both sends
createTurn and submitSessionInput SHALL accept optional boolean group_mentions on ordinary group messages. True enables mention routing on eligible sessions for either text or content. Omission or false preserves existing routing. Invalid field types, true outside eligible ordinary input or invalid recipient_ids even alongside mentions SHALL return 400 validation_error without mutation. Existing busy and success responses apply.

#### Scenario: Override on either endpoint
- **WHEN** a client selects B and sends @A with group_mentions true
- **THEN** HTTP 202 and Location identify A's turn and Session recipient_ids retain their previous value

#### Scenario: Literal text
- **WHEN** a client selects B and sends @A without the field
- **THEN** B alone answers and becomes the default

### Requirement: Read message addressing
In eligible sessions newly stored ordinary user messages SHALL expose addressed_participant_ids in membership order and a boolean mentions_applied indicating whether parsing was enabled. New visible assistant messages SHALL expose boolean needs_user_attention according to @user. These response fields SHALL survive reload. Historical records without metadata MUST NOT imply a mention or attention flag.

#### Scenario: Reload after cancellation
- **WHEN** a message addressed to A and B has a committed reply calling @user and B is cancelled before starting
- **THEN** history shows both addressed IDs and the attention flag on the reply even after the queue clears

### Requirement: Linked session summaries on board reads

Servers advertising `project-board-session-summaries` SHALL also advertise `project-board-runs`. For authorized enabled boards, getProjectBoard cards and getProjectBoardCard SHALL include `session_count` and `recent_sessions`. Count distinct sessions from the card's launch history, including unavailable ones. Return up to three summaries, using the latest launch per session. Existing mutation payloads and history ordering SHALL remain compatible.

#### Scenario: Select three sessions

- **WHEN** a card has more than three linked sessions
- **THEN** the server orders available waiting sessions first, other available active sessions next and all remaining entries last
- **AND** within each group it orders by descending launch created_at then ascending session_id and returns the first three with the total count

#### Scenario: No launches

- **WHEN** a supporting server returns a card without launch history
- **THEN** session_count is zero and recent_sessions is empty

#### Scenario: Older implementation

- **WHEN** the server lacks the summary capability
- **THEN** existing board reads remain valid without the additional fields and clients can still request supported history

### Requirement: Current linked session metadata

With `project-board-session-summaries`, summaries SHALL include session_id, launch created_at and available. Available summaries and available listProjectBoardCardRuns items SHALL include the current session title and nullable active_turn_id, plus waiting_for_user when user-input is supported. Existing project and session access checks SHALL apply independently. Unavailable entries SHALL omit these new session details.

#### Scenario: Update a linked conversation

- **WHEN** a linked session is renamed or changes activity
- **THEN** the next board, card and history reads reflect its current state without changing the launch timestamp or scenario status semantics

#### Scenario: Historical association

- **WHEN** a launch session moves to another project
- **THEN** the source card retains its launch association and exposes current metadata only while the caller retains access to that session
- **AND** the move creates no launch in the destination project

#### Scenario: Unavailable session

- **WHEN** the linked conversation has been deleted or is inaccessible
- **THEN** the history and any returned summary report available false without title, active_turn_id or waiting_for_user

### Requirement: Bounded result and output previews on board reads

With task-result-history, preview providers SHALL include recent_results on board and individual card GETs with the first min(3, result_count) entries in history order. Each carries ID, creation time, outcome, available author and worker attribution and the first 120 Unicode code points of any summary (or all if shorter). Legacy results without summaries retain their slot. Older providers may omit previews.

#### Scenario: History agreement

- **WHEN** a client reads a board, card and history at the same revision with four results sharing a timestamp
- **THEN** both previews identify the first three committed entries in newest-first history order, including failed and cancelled outcomes
- **AND** a supported empty history has an empty array and zero count

### Requirement: Output previews span the entire authorized history

With task-artifact-references, preview providers SHALL include output_artifact_count and recent_output_artifacts on both reads. Count authorized output link IDs across all results, excluding inputs. Return the first three or fewer in history then output order, each with owning result ID and current resolved reference. Apply existing access rules and omit document bodies, snapshots and transcripts.

#### Scenario: Outputs outside recent results

- **WHEN** the latest three entries have no outputs and an older entry published four links
- **THEN** the output count is four and both reads return its first three links with that older result ID
- **AND** the preview order agrees with paging through history

#### Scenario: Repeated publication and archival

- **WHEN** two different results publish the same document and it moves into an archive
- **THEN** both links retain their identities and respective owners and resolve as in current history
- **AND** ambiguous or unavailable references keep their status without guessed destinations

#### Scenario: No published outputs

- **WHEN** only input artifacts exist
- **THEN** supporting reads report zero outputs and an empty output array
- **AND** servers without artifact support omit both output fields

### Requirement: Board edit approval preview

Servers advertising `project-board-edit-approval` SHALL also advertise tool-approvals and project-kanban-board. Edit requests in listPendingToolApprovalRequests and tool_approval.requested SHALL have eligible_for_reuse false and an identical persisted preview with kind board_card_edit, opaque preview_id, project and card IDs and names, revision, reason and ordered changed fields with before, after and unified diff text. Existing request bindings SHALL remain present.

#### Scenario: Reconnect to a proposal

- **WHEN** a client reconnects after a request event
- **THEN** the pending list supplies the same comparison, including explicit nulls and field boundaries
- **AND** unrelated approvals retain their existing contract without requiring preview fields

### Requirement: Answer an exact board preview

The existing authenticated answerToolApprovalRequest operation SHALL accept optional preview_id. For board edits it SHALL require the matching ID with allow_once and accept deny without it. Only the intended user SHALL be able to decide. Inputs SHALL remain strict and SHALL NOT accept replacement values. A successful allow_once SHALL mean the edit committed. Identical answer retries SHALL return the original resolution.

#### Scenario: Generic or unauthorized approval

- **WHEN** a client submits allow_once without a matching preview_id or submits extra mutation fields
- **THEN** the server returns 400 validation_error without consuming a pending request
- **AND** allow_in_session returns 409 tool_approval_ineligible and creates no permission

#### Scenario: Conflicts and interruptions

- **WHEN** an answer targets a stale, cancelled, failed or expired request or contradicts a recorded decision
- **THEN** it returns 409 tool_approval_not_pending without writing the card
- **AND** stale reviews use the existing failed lifecycle with edit outcome stale in the resolution event and history

### Requirement: Retrieve board review history

Supporting servers SHALL provide authenticated `GET /v1/sessions/{session_id}/board-edit-reviews` with operation ID listBoardEditReviews. It SHALL return cursor-paged terminal reviews newest first with request and call bindings, preview and outcome applied, denied, stale, cancelled, failed or expired. The tool_approval.resolved event SHALL include the edit outcome for board proposals. Existing approval outcomes SHALL keep their meanings.

#### Scenario: Recover a transcript

- **WHEN** the user loads history after a resolved proposal
- **THEN** the review is present exactly once for that request and absent from pending requests
- **AND** a review is never returned through a different session or to a caller lacking session access

#### Scenario: No extension

- **WHEN** the server omits project-board-edit-approval
- **THEN** the client uses existing approval behavior and makes no review history requests

### Requirement: Bidirectional task link reads

Servers advertising `task-session-links` SHALL support projects and project-kanban-board. Authorized session detail and list entries SHALL expose task_link_count and up to three linked_tasks. Board and card reads SHALL expose linked_session_count and up to three linked_sessions. These fields SHALL count distinct endpoints across all origins. Existing session_count, recent_sessions and card run history SHALL retain launch-only semantics.

#### Scenario: Preview ordering

- **WHEN** more than three endpoints exist
- **THEN** tasks are ordered by newest origin first, breaking ties by ascending card ID
- **AND** sessions prioritize waiting, then running, then remaining, using latest association time descending and session ID ascending within each tier

#### Scenario: Stable references

- **WHEN** a client reads links after a move
- **THEN** available task references contain canonical card_id, original project_id, title, supported type, column identity, current label, latest association time and origins
- **AND** session references include session_id, availability, latest association time and origins, with title and current activity only when available

### Requirement: Complete linked resources

Supporting servers SHALL expose authenticated cursor-paged GET operations at `/v1/sessions/{session_id}/tasks` and `/v1/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/sessions`. Pages SHALL return items in preview order with all per-pair events including event_id, origin, created_at and nullable message_id. Reads SHALL use existing independent access and availability checks.

#### Scenario: Historical link with several origins

- **WHEN** a session created and took the same task before leaving its project
- **THEN** both reads still identify one pair with both events, with no requirement that the current session belong to the owning project
- **AND** unavailable resources disclose no inaccessible titles, activity or message details

### Requirement: Resolve historical card addresses

Authenticated GET `/v1/workspaces/{workspace_id}/board-cards/{card_id}` SHALL resolve a globally identified card to its owning project_id and canonical card_id under existing access rules without consulting the chat's current project. Missing, disabled, inaccessible or ambiguous legacy IDs SHALL yield 404 without revealing candidates.

#### Scenario: Old session URL

- **WHEN** an old panel address identifies an accessible card uniquely after a chat move
- **THEN** resolving the address returns the original project and card even if the chat has no current project

### Requirement: Admit Take into chat

Servers with task-session-links SHALL accept authenticated POST to the card take-into-chat route at v2 with task-result-history and v1 otherwise with only required session_id and request_id and optional recipient_ids. The session MUST currently belong to that project. The server SHALL admit literal input from the current card under normal chat rules and return 202 with turn and input message identity. Only a human request SHALL initiate this operation.

#### Scenario: Retry a lost response

- **WHEN** the same user retries the same session-scoped request_id and input
- **THEN** the server returns the original admission without a second message, transition, title change or link event
- **AND** a changed target or recipient selection under that key returns 409 task_chat_request_conflict

#### Scenario: Reject invalid admission

- **WHEN** input is malformed, the board or endpoints are unavailable, membership mismatches or work blocks admission
- **THEN** strict validation yields 400, missing or inaccessible resources use existing 404 responses, and membership or busy conflicts use 409 Problems without partial effects

#### Scenario: Legacy server

- **WHEN** the capability is absent
- **THEN** older representations and existing run operations remain valid and clients issue no new requests

### Requirement: Negotiate versioned board workflow

Servers advertising `task-result-history` SHALL support project-kanban-board and expose authenticated v2 POST actions under /v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id} for take and finish, plus runs with project-board-runs and take-into-chat with task-session-links. Other board operations SHALL keep their existing paths. Requests SHALL reject unknown fields.

#### Scenario: Version selection

- **WHEN** a supporting server receives an authorized POST to a superseded v1 workflow route
- **THEN** it returns 410 board_workflow_version_retired with the replacement path and makes no change
- **AND** clients on servers without task-result-history keep existing v1 behavior and send no history requests

### Requirement: Start and finish contracts

Take SHALL require request_id. Finish SHALL require request_id, worker_id and nonblank summary and record completed. Both SHALL return 200 with the updated card and the admitted worker or saved result respectively. Runs and Take into chat SHALL retain strict inputs, replay keys, admission status and responses with worker_id. With task-run-skill only v2 Run SHALL additionally accept optional skill_ref. Existing access checks SHALL apply.

#### Scenario: Retry or conflict

- **WHEN** an authorized caller retries the same operation key and inputs
- **THEN** the original receipt is returned without duplicate effects
- **AND** changed input under a Take or Finish key returns 409 board_work_request_conflict

#### Scenario: Reject invalid finish

- **WHEN** a user omits the summary, uses whitespace only or sends unsupported fields
- **THEN** the server returns 400 validation_error without removing a worker
- **AND** an unavailable worker on the authorized card, a stale target or a scenario-controlled worker returns 409 board_worker_conflict for an otherwise valid finish

### Requirement: Active workers and task history reads

Supporting board and card responses SHALL include active_workers and result_count. Each worker SHALL expose id, origin, started_at, actor or roster and applicable session and launch IDs. Authenticated GET on the v1 card /results subresource SHALL return cursor-paged task history, newest committed first, with immutable IDs, timestamps, outcomes, attribution, source metadata, summaries and optional document references.

#### Scenario: Older result and stable pagination

- **WHEN** a client pages through equal-time entries while another result arrives
- **THEN** continuation yields older entries without duplication and existing legacy documents remain accessible with an absent summary
- **AND** current worker lists and history use the original project's access and board availability rules

#### Scenario: Preserve attachments

- **WHEN** cancellation or failure records a textual outcome
- **THEN** the task history includes it while the v1 project document list, run document reference and attachment API expose no new document for that outcome

### Requirement: Effective Skill choices for a board launch

Servers advertising task-run-skill SHALL support task-result-history, project-board-runs and skill-references. Authenticated GET /v1/workspaces/{workspace_id}/projects/{project_id}/board/run-skills (listProjectBoardRunSkills) SHALL accept agent_id and optional ordered session_role_ids under session-roles. It SHALL list only effective attached Skills for that prospective membership with qualified skill_ref, name, description and origin, under normal project and board access rules.

#### Scenario: Resolve the prospective membership

- **WHEN** the agent has a direct attachment, an inherited attachment, a selected session-role grant and an explicitly excluded grant
- **THEN** the response includes the first three where resolvable, respects the exclusion and omits merely attachable catalog entries and automatic guidance without an attachment
- **AND** the response contains no instruction bodies and the read creates no session, turn, worker or board event

#### Scenario: Empty or invalid choices

- **WHEN** a valid agent has no eligible Skills
- **THEN** the response is an empty list of choices
- **WHEN** the caller supplies an inaccessible agent, disabled board or invalid role selection
- **THEN** the read follows the same access and membership validation rules as Run without exposing unrelated Skills

### Requirement: Validate a requested Skill on launch

A fresh v2 Run with skill_ref SHALL resolve the exact qualified reference against current effective attachments for the confirmed single participant. Invalid shapes, groups and scenarios with skill_ref SHALL return 400 validation_error. A well-formed but unavailable reference SHALL return 409 board_run_skill_unavailable. Rejection SHALL leave no session, message, worker, history, association or board event.

#### Scenario: Selection changed after preview

- **WHEN** a matching name still exists elsewhere but the chosen attachment is no longer available
- **THEN** the server rejects the fresh request and neither substitutes that name nor starts a plain run

#### Scenario: Other admission checks

- **WHEN** a valid Skill is selected but a dependency blocks a fresh run or the description is blank
- **THEN** existing admission checks still prevent the launch

### Requirement: Requested Skill receipt and history

The v2 Run receipt, v1 run history items and corresponding card task results SHALL include skill_ref and skill_name together when selected, using immutable launch-time values. The replay comparison SHALL include the requested reference or its absence. Authorized identical retries SHALL reuse the original receipt before mutable Skill checks. Unknown request fields SHALL remain rejected.

#### Scenario: Lost response after selection changed

- **WHEN** an authorized caller retries identical launch input after the Skill is detached
- **THEN** the original receipt including both Skill fields is returned without a second message or worker
- **AND** adding, changing or removing skill_ref under the same launch_id returns 409 project_board_run_conflict

#### Scenario: Launch without a selection

- **WHEN** no selection was supplied or a historical launch predates the capability
- **THEN** the requested Skill fields are absent and existing readers retain their previous behavior
