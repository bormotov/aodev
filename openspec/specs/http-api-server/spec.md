# http-api-server Specification

## Purpose

Defines the single-host HTTP implementation of the v1 contract: how requests are validated and answered, how sessions and messages are served, how turns run detached from HTTP connections with resumable event streams, and how authentication, configuration and process lifecycle behave.

## Requirements

### Requirement: The server implements the v1 contract
The server SHALL expose every operation defined in `api/openapi.yaml` under the `/v1` base path and SHALL report its supported capabilities through `getInfo`. Response bodies MUST conform to the contract's JSON Schemas and MUST NOT add fields that the schema forbids.

#### Scenario: Every contract operation is routed
- **WHEN** each method and path in `api/openapi.yaml` is requested
- **THEN** the server handles the operation rather than returning an unmatched-route error

#### Scenario: Info reports core capabilities
- **WHEN** `getInfo` is invoked
- **THEN** the response reports `sessions`, `turns` and `backends`
- **AND** reports `turn-events-resume` when event replay is available

### Requirement: The contract is the source of truth for shapes
Request and response DTOs SHALL be generated from `api/schemas/` and committed, and domain objects SHALL be mapped to them by explicit mapping code. A staleness check SHALL fail lint when the committed DTOs no longer match the schemas.

#### Scenario: Committed DTOs match the schemas
- **WHEN** the staleness check runs against unchanged contract schemas
- **THEN** it reports no differences

#### Scenario: Stale DTOs are reported
- **WHEN** a contract schema changes without regenerating the committed DTOs
- **THEN** the staleness check fails and names the drifted model

### Requirement: Requests are strict and bounded
Request bodies SHALL reject unknown fields with `400 validation_error`, naming the offending fields. A body larger than the configured maximum MUST be refused with `413 payload_too_large`, and an unsupported content type MUST return `415 unsupported_media_type`.

#### Scenario: Unknown field is rejected
- **WHEN** a request body carries a field the contract does not define
- **THEN** the response is `400 validation_error` naming that field

#### Scenario: Oversized body is refused
- **WHEN** a request body exceeds the configured maximum size
- **THEN** the response is `413 payload_too_large`

#### Scenario: Unsupported media type is refused
- **WHEN** a request carries a content type the operation does not accept
- **THEN** the response is `415 unsupported_media_type`

### Requirement: Errors are problem documents
Errors SHALL use `application/problem+json` and carry the contract `code`, except negotiated HTML for unmatched routes and disallowed methods. Domain failures MUST map to contract codes. An unmatched route returns `404 not_found`, a wrong method `405 method_not_allowed`, and an unexpected failure `500 internal_error` without leaking internal details.

#### Scenario: Domain failure maps to a code
- **WHEN** an operation targets an unknown session
- **THEN** the response is a problem document with `session_not_found`

#### Scenario: Unmatched route
- **WHEN** a request targets a path no operation defines without preferring HTML
- **THEN** the response is a problem document with `not_found`

#### Scenario: Unexpected failure hides internals
- **WHEN** an unhandled exception occurs while serving a request
- **THEN** the response is `500 internal_error`
- **AND** the body contains no traceback or exception text

### Requirement: Session resources reflect stored state and the runner
`createSession` SHALL return `201` with the stored agent snapshot and a `Location` header. `listSessions` SHALL be newest-updated first with limit, cursor and agent filter. `getSession` SHALL carry `active_turn_id` from the turn runner. `updateSession` SHALL apply a merge patch where `title` is mutable and `title: null` clears it, and where `panel` is mutable on implementations advertising `session-panel`. `deleteSession` SHALL return `204`, or `409 session_busy` while a turn runs.

#### Scenario: Create returns 201 and Location
- **WHEN** a session is created with an inline agent configuration
- **THEN** the response is `201` with the session and a `Location` header

#### Scenario: Clear the title
- **WHEN** `updateSession` is sent with `title: null`
- **THEN** the stored title becomes empty

#### Scenario: Store the panel state
- **WHEN** `updateSession` is sent with `panel` on an implementation advertising `session-panel`
- **THEN** the stored session reports the new `open` and `tab` values

#### Scenario: Delete rejects a busy session
- **WHEN** `deleteSession` is invoked while a turn is active
- **THEN** the response is `409 session_busy` with the active turn id

#### Scenario: Get reports the active turn
- **WHEN** `getSession` is invoked while a turn is active
- **THEN** `active_turn_id` is that turn's id
- **AND** it is null when no turn is active

### Requirement: Message listing is ascending and cursor-paginated
`listMessages` SHALL return the session's visible messages in ascending sequence order, applying the contract's visibility rule before the page limit and next-cursor calculation. Each returned message MUST carry a stable id, its role, its content and a creation timestamp.

#### Scenario: Ascending page
- **WHEN** a session has several messages and `listMessages` is invoked
- **THEN** messages are ordered oldest first
- **AND** `next_cursor` is null on the last page

#### Scenario: Messages remain readable after the turn ends
- **WHEN** a turn has finished and its event stream is gone
- **THEN** its visible messages are still returned by `listMessages`

#### Scenario: Hidden records occur between visible messages
- **WHEN** a session has two visible messages separated by hidden assistant records and the client requests pages with a limit of one
- **THEN** following the first page's cursor returns the second visible message with its original ID
- **AND** hidden records consume no page slots

#### Scenario: Only hidden records follow the last visible message
- **WHEN** the page reaches the last visible message and only hidden assistant records follow it
- **THEN** the server returns a null `next_cursor`

### Requirement: createTurn returns before the turn completes
`createTurn` SHALL validate that the body carries exactly one of `text` or `content`, resolve per-turn overrides, append the user message, create the turn record and return `202` with the `Turn` (status `running`), a `Location` header and the appended user message id, without waiting for the turn to finish.

#### Scenario: 202 with running turn
- **WHEN** a valid turn request is made
- **THEN** the response is `202` with status `running` and a non-empty `user_message_id`

#### Scenario: Exactly one input form
- **WHEN** a turn request carries both `text` and `content`, or neither
- **THEN** the response is `400 validation_error`

### Requirement: Turns run detached from HTTP connections
A turn SHALL continue when the event-stream connection closes, and several clients MAY watch the same turn. Closing a stream MUST NOT cancel the turn or discard persisted messages.

#### Scenario: Disconnect does not cancel
- **WHEN** a client closes the event stream while the turn is running
- **THEN** the turn continues to a terminal status

#### Scenario: Multiple watchers
- **WHEN** two clients open the event stream for one turn
- **THEN** both receive the turn's events

### Requirement: The event stream replays from a position
Each turn SHALL keep an ordered event log with sequence ids increasing from one. A subscriber SHALL receive events after its `Last-Event-ID`, or the whole log when no position is given. Events of a running turn MUST be retained; after a terminal event they SHALL be retained for the configured retention period. A request for an evicted or unknown position MUST return `410 events_expired`.

#### Scenario: Replay after Last-Event-ID
- **WHEN** a client reconnects with `Last-Event-ID: 3`
- **THEN** it receives the events with ids greater than three, in order

#### Scenario: Expired events
- **WHEN** a client requests a position that is no longer retained
- **THEN** the response is `410 events_expired`

#### Scenario: Retention and eviction
- **WHEN** a terminal turn is older than the retention period or beyond the retained-turn cap
- **THEN** its events are dropped and later stream requests return `410 events_expired`

### Requirement: Event volume is bounded
A turn SHALL fail with reason `event_limit_exceeded` when its streamed events exceed the configured per-turn maximum, rather than silently dropping events. A committed repetition's `model.interrupted` and `turn.failed` SHALL form the terminal notification and SHALL be delivered independently of the progress-event cap.

#### Scenario: Event limit reached
- **WHEN** a turn produces more events than the configured maximum
- **THEN** the turn ends failed with reason `event_limit_exceeded`

### Requirement: One active turn per session
At most one turn SHALL be active per session. During group answers new user messages MUST fail with `409 answers_pending`. Otherwise, a second `createTurn` MUST fail with `409 session_busy` carrying the active turn id. The rule SHALL be enforced both in memory and by the session store so that a second process cannot start a second active turn.

#### Scenario: Busy session
- **WHEN** `createTurn` is invoked for a session with an active turn
- **THEN** the response is `409 session_busy` with the active turn id

#### Scenario: Group handoff
- **WHEN** a new user message arrives while group answers are running, waiting or changing participants
- **THEN** both submission versions reject it with `409 answers_pending` before appending input or starting work
- **AND** approval answers, stop requests and system and cross-session delivery remain available

### Requirement: Turn status and outcome are durable
A turn SHALL end in exactly one terminal status: `finished`, `failed` or `cancelled`. A failed turn MUST carry a reason and human-readable detail, and the backend error kind when applicable. The turn record SHALL be readable through `getTurn` after the process restarts.

#### Scenario: Failed turn carries its outcome
- **WHEN** a turn fails because the backend failed
- **THEN** `getTurn` reports status `failed` with reason `backend_error` and a detail

### Requirement: Cancellation is explicit and idempotent
`cancelTurn` SHALL request cancellation of a running turn, wait at most the configured period for it to stop, and return the turn as it stands. Cancelling a finished turn MUST change nothing. Group Stop all MUST retain partial visible text marked cancelled and close pending approvals. When individual cancellation wins, the current uncommitted partial assistant text MUST NOT be stored, and the user message MUST remain.

#### Scenario: Cancel twice
- **WHEN** `cancelTurn` is invoked twice for one turn
- **THEN** both requests return the turn without error

#### Scenario: Partial text is discarded
- **WHEN** a turn is cancelled while assistant text is partial
- **THEN** the partial text is not stored and the user message remains

#### Scenario: Stop all races with handoff
- **WHEN** message-scoped Stop all wins before dispatch of the next participant
- **THEN** the server records queued cancellations without dispatch, closes current approvals and retains any current partial visible answer once with a cancelled marker
- **AND** late callbacks cannot restart work or alter a later message

### Requirement: Startup and shutdown reconcile running turns

The runner SHALL preserve and restore durable single-agent user-input continuations only. At startup all other interrupted turns SHALL fail with `server_restarted`. Shutdown SHALL refuse new turns, cancel non-preserved running turns within the grace period and record `server_shutdown` failures. The process MUST exit after the configured wait even if a backend has not stopped.

#### Scenario: Orphaned turn is failed

- **WHEN** the server starts and the store holds an interrupted running turn without a durable user-input continuation
- **THEN** that turn is recorded as failed with reason `server_restarted`

#### Scenario: Graceful shutdown

- **WHEN** the server shuts down while a turn runs without a durable user-input continuation
- **THEN** the turn is recorded as failed with reason `server_shutdown`
- **AND** the process exits within the grace period

#### Scenario: A user-input wait survives server shutdown

- **WHEN** the server shuts down with a single-agent durable user-input continuation
- **THEN** shutdown preserves the continuation and exits within the grace period
- **AND** startup restores the wait or schedules the continuation if its answer already committed

#### Scenario: Group restart
- **WHEN** startup finds interrupted group answers
- **THEN** it closes pending requests, cancels all queued turns and releases the group before accepting messages
- **AND** it schedules no group continuation even if an answer committed before shutdown

### Requirement: Server-sent events are framed and resumable
The event stream SHALL use `text/event-stream`, write `event:`, `id:` and `data:` per event, send a heartbeat comment at least every fifteen seconds, set `Cache-Control: no-store` and `X-Accel-Buffering: no`, and close after the terminal event. The heartbeat interval SHALL be injectable for tests.

#### Scenario: Framing and headers
- **WHEN** a client opens the event stream
- **THEN** the response has the SSE content type and the no-buffering headers
- **AND** each event carries `event:`, `id:` and `data:` lines

#### Scenario: Heartbeat while idle
- **WHEN** no event has been produced for the heartbeat interval
- **THEN** the server writes a comment line to keep the connection alive

### Requirement: Responses carry a request id
Every response SHALL carry an `X-Request-ID` header, echoing a client-supplied value when present and otherwise generating one. The same id SHALL appear in the request log record.

#### Scenario: Client request id is echoed
- **WHEN** a request carries `X-Request-ID: abc`
- **THEN** the response carries `X-Request-ID: abc`

### Requirement: Bearer authentication is enforced where required
Operations that declare bearer security SHALL require a valid token by default, including on loopback. The configured environment token takes precedence over a persistent local token; comparison MUST be constant time. Missing or wrong credentials return `401 unauthorized` with `WWW-Authenticate: Bearer`. `getInfo` and backend reads remain public. Explicit `--no-auth` disables authentication only on loopback; conformance mode uses it.

#### Scenario: Missing token
- **WHEN** a token is configured and a secured operation is called without it
- **THEN** the response is `401 unauthorized` with `WWW-Authenticate: Bearer`

#### Scenario: Public operations stay public
- **WHEN** a token is configured and `getInfo` is called without it
- **THEN** the request succeeds

#### Scenario: Local token persists
- **WHEN** the server starts without an environment token
- **THEN** it creates a random token beside the database with mode 0600 if absent and reuses it on later starts

#### Scenario: Rotation while running
- **WHEN** the local token is rotated
- **THEN** subsequent requests using the old token fail and the new token succeeds without restarting the server

### Requirement: The server refuses unsafe bind addresses
The server SHALL bind to a loopback address by default. It MUST refuse to start on a non-loopback address while no token is configured, exiting with code 2 without binding the socket. Conformance mode MUST also refuse a non-loopback bind.

#### Scenario: Non-loopback without token
- **WHEN** the server is asked to bind a non-loopback address and no token is configured
- **THEN** startup fails with exit code 2 and no socket is bound

### Requirement: Cross-origin access is opt-in
Cross-origin access SHALL be disabled by default. When origins are configured, the server SHALL allow the `Authorization`, `Content-Type` and `Last-Event-ID` request headers and expose `Location` and `X-Request-ID`. Preflight requests for unconfigured origins MUST NOT be allowed.

#### Scenario: No origins configured
- **WHEN** cross-origin access is unconfigured and a preflight request arrives
- **THEN** the request is not granted cross-origin access

#### Scenario: Configured origin
- **WHEN** a preflight request comes from a configured origin
- **THEN** the response allows it with the documented headers

### Requirement: Server settings follow options, environment, file, default

Server settings SHALL use the managed configuration source order, reading persisted options from the `[server]` table of the managed and explicit TOML sources. Settings SHALL include bind address, port, token variable name, origins, event retention, retained-turn cap, per-turn event cap, request size limit, cancellation wait and shutdown grace.

#### Scenario: Option wins

- **WHEN** an option is set by the managed file, an explicit file, the environment, and a CLI option
- **THEN** the CLI option value is used

#### Scenario: Defaults are bounded

- **WHEN** no server settings are supplied
- **THEN** the server binds loopback, retains terminal events for at least five minutes and caps event volume

### Requirement: Backend resources are listable and checkable
`listBackends` SHALL return every configured backend read-only. `getBackend` SHALL return one backend or `404 backend_not_found`. `checkBackend` SHALL return `{ok, detail}` without loading a model.

#### Scenario: Unknown backend
- **WHEN** `getBackend` or `checkBackend` names an unconfigured backend
- **THEN** the response is `404 backend_not_found`

#### Scenario: Readiness probe
- **WHEN** `checkBackend` is invoked for a configured backend
- **THEN** the response carries `ok` and `detail`

### Requirement: Conformance mode implements the backend profile
When started in conformance mode, the server SHALL use a temporary database, refuse a non-loopback bind, and expose a backend with id `conformance` that echoes the last user text in at least two deltas, handles `/tool <name> <rest>` with one tool call and a final reply, fails on `/fail` and keeps running on `/slow` until cancelled.

#### Scenario: Conformance reply is streamed in parts
- **WHEN** the `conformance` backend handles a normal user message
- **THEN** the reply contains that text in at least two `model.delta` events

#### Scenario: Conformance failure and cancellation
- **WHEN** the user message is `/fail`
- **THEN** the turn fails
- **AND** when it is `/slow` the turn stays running until cancelled

### Requirement: Optional static web hosting
The server SHALL accept `--web-dir` and `[server] web_dir` for an optional directory of built static UI files. When an effective directory is available, it SHALL serve the UI at `/` and assets outside `/v1`. CLI configuration SHALL override environment and file configuration. In the absence of an explicit setting, the regular server command SHALL use the WebUI bundled in the installed package when present.

#### Scenario: Serve an installed build
- **WHEN** a valid web directory is configured
- **THEN** the root serves its index and asset requests serve files from that directory
- **AND** `/v1` continues to route to the API

#### Scenario: Hosting is disabled
- **WHEN** no web directory is configured and the server has no packaged WebUI available
- **THEN** the server does not serve a UI and unmatched routes follow the routing error requirements

#### Scenario: Use the packaged WebUI by default
- **WHEN** a user runs `aodev serve` from the installed wheel without setting a web directory
- **THEN** the server serves the packaged WebUI regardless of the working directory
- **AND** the packaged path is not written to the user's managed configuration as an explicit setting

#### Scenario: Override the packaged WebUI
- **WHEN** the installed package contains a WebUI and the user explicitly configures a web directory
- **THEN** the server uses the explicit directory with the existing configuration precedence and validation

### Requirement: Static hosting is confined and protected
Static files SHALL be publicly retrievable even when API bearer authentication is enabled, SHALL be confined to the configured directory, and SHALL carry a restrictive Content-Security-Policy that supports the UI and configured API connections without inline scripts or remote images. API authentication SHALL remain unchanged.

#### Scenario: Token-protected deployment serves the UI
- **WHEN** a browser requests the UI without a token on a token-protected server
- **THEN** the UI is served with the CSP
- **AND** a protected API operation without a token returns 401

#### Scenario: File escape is requested
- **WHEN** an asset path or symlink resolves outside the configured directory
- **THEN** the server does not serve the outside file

### Requirement: The server maps typed messages and reasoning
The server SHALL map typed parts and generation metadata between the domain and generated API DTOs, emit the part type for each delta, and reject non-text user input with `400 validation_error`.

#### Scenario: Typed response and request validation
- **WHEN** a reasoning turn completes and a user submits a reasoning part
- **THEN** the response and events use the contract's typed shapes and the invalid input is rejected

### Requirement: Loopback Host validation
On a loopback bind the server SHALL accept loopback host names and configured `[server] allowed_hosts`, rejecting other Host values with `400 invalid_host`.

#### Scenario: Rebinding host rejected
- **WHEN** a loopback server receives a request with an unapproved Host
- **THEN** it returns `400` with problem code `invalid_host`

### Requirement: Public routing error negotiation
Unknown paths and disallowed methods SHALL return 404 or 405 without credentials. When Accept prefers HTML the server SHALL return a self-contained script-free page with a restrictive CSP and a link to `/` if UI hosting is enabled, otherwise identify itself as an API server. Other requests SHALL retain problem JSON.

#### Scenario: Browser navigation fails
- **WHEN** a request preferring HTML targets an unknown path while a UI is hosted
- **THEN** it receives a 404 HTML page linking to `/` without authentication

#### Scenario: API request uses wrong method
- **WHEN** an unauthenticated JSON request uses an unsupported method on a known route
- **THEN** it receives a 405 problem document with `method_not_allowed`

### Requirement: The server uses one source of viewer identity

The server SHALL resolve the same human identity for `getMe` and accepted turn input. The local implementation SHALL use one stable implicit human after bearer validation or when auth is disabled. The participant id SHALL be independent of token material.

#### Scenario: Local unauthenticated mode

- **WHEN** the server runs with authentication disabled and accepts a turn
- **THEN** `getMe` and the stored user message report the same identity

#### Scenario: Token rotation

- **WHEN** a deployment rotates its bearer credential
- **THEN** an authenticated request using the effective credential sees the same viewer identity

### Requirement: Session responses reflect all stored authors

The server SHALL derive participants from the session's stored agent and committed message authors for create, list, get, and update responses. It SHALL deduplicate by kind and id and attach known labels.

#### Scenario: Participant coverage across session representations

- **WHEN** a session with user, assistant, and tool messages is retrieved, listed, or renamed
- **THEN** each representation includes every persisted author and the configured agent
- **AND** a participant appears once even when it authored several messages

### Requirement: The server binds HTTP input to the initiating viewer

Eligible interactive HTTP turns SHALL bind pending requests to the authenticated viewer identity used for the turn's user message. Session waiting state, pending discovery, input events and mutations SHALL respect that binding and the session and turn association. Requests SHALL use the existing authentication and authorization path.

#### Scenario: The caller is ineligible or the path names another session

- **WHEN** a different viewer or a request with a mismatched session and turn attempts access
- **THEN** the server discloses no pending question or option data through those input operations or events
- **AND** it neither resolves the request nor resumes the turn

### Requirement: Turn cancellation can end a suspended HTTP turn

The server SHALL route `cancelTurn` on a waiting turn through durable cancellation, release the session and invalidate its pending request. It SHALL publish the existing terminal cancellation event and preserve the original request in history.

#### Scenario: Cancel a suspended turn over HTTP

- **WHEN** the user invokes `cancelTurn` while a question is pending
- **THEN** the turn becomes cancelled, pending discovery is empty and `waiting_for_user` is false
- **AND** a subsequent answer or dismissal returns `409 user_input_not_pending`
- **AND** the turn stream closes following `turn.cancelled`


### Requirement: Publish repetition interruption after durable finalization

When repetition interrupts an HTTP turn, the server SHALL commit the interrupted assistant message and its failed turn outcome together before publishing the interruption. The event SHALL participate in normal ordered SSE replay during retention. The outcome SHALL release the session for its next turn.

#### Scenario: Live event references committed history
- **WHEN** a subscriber receives `model.interrupted`
- **THEN** the partial message is immediately readable from session history
- **AND** `getTurn` reports the matching terminal failure

#### Scenario: Reconnection after the last progress event
- **WHEN** an SSE client reconnects with the sequence ID of the last model delta during the retention period
- **THEN** the server replays the interruption and terminal failure in sequence

#### Scenario: Cancellation competes with interruption
- **WHEN** an explicit cancel request races with repetition finalization
- **THEN** only the first committed terminal transition takes effect
- **AND** if cancellation wins there is no interrupted partial message or interruption event

### Requirement: Execution-specific finalization
Cancellation, error handling and recovery SHALL finalize only the matching active turn and preserve its snapshot. Late callbacks MUST NOT release a newer turn's reservation or publish a second terminal outcome.

#### Scenario: Cancel a previous turn
- **WHEN** a client repeats cancellation for a terminal turn after a new turn starts
- **THEN** the earlier outcome is returned unchanged and the newer turn remains active

#### Scenario: Recover interrupted generation
- **WHEN** startup finds an interrupted running turn without recoverable work
- **THEN** it records failure with server_restarted and a finish time against that ID and clears its reservation

#### Scenario: Recover durable input
- **WHEN** startup finds a pending input request or accepted answer awaiting resumption
- **THEN** the original turn retains its reservation and identity through recovery
