# api-conformance Specification

## Purpose

Defines the black-box conformance test suite over HTTP for the API contract: configuration by base URL and optional token, schema validation of every response body, server-sent event reading, capability-gated tests from `getInfo`, and a deterministic conformance backend profile for testing turns without a model.

## Requirements

### Requirement: Conformance suite is black-box over HTTP
The conformance suite SHALL be black-box tests over HTTP, configured by `CONFORMANCE_BASE_URL` and optional `CONFORMANCE_TOKEN`.

#### Scenario: Base URL and token configuration
- **WHEN** the conformance suite runs
- **THEN** it reads `CONFORMANCE_BASE_URL` and optional `CONFORMANCE_TOKEN`

### Requirement: Response body schema validation
The harness SHALL validate every response body against the schemas of the contract.

#### Scenario: Response bodies validated
- **WHEN** a response is received
- **THEN** its body is validated against the corresponding contract schema

### Requirement: Server-sent event reading
The harness SHALL read server-sent events from `streamTurnEvents`.

#### Scenario: SSE events are read
- **WHEN** `streamTurnEvents` is invoked
- **THEN** the harness reads the SSE event stream

### Requirement: Capability gating
The suite SHALL gate tests on the capabilities reported by `getInfo` (`sessions`, `turns`, `turn-events-resume`, `backends`). Core capabilities SHALL be mandatory.

#### Scenario: Tests gated on capabilities
- **WHEN** `getInfo` reports capabilities
- **THEN** tests are gated accordingly, and core capabilities are mandatory

### Requirement: Covered behaviour - info and capabilities
The suite SHALL cover info and capabilities.

#### Scenario: Info and capabilities tested
- **WHEN** `getInfo` is invoked
- **THEN** the suite validates API version, implementation and capabilities

### Requirement: Covered behaviour - session CRUD with pagination
The suite SHALL cover session create, list with pagination, get, patch and delete, including panel state in the patch on implementations advertising `session-panel`.

#### Scenario: Session CRUD tested
- **WHEN** session operations are invoked
- **THEN** create returns 201, list is paginated and newest-updated first, get returns the session, patch updates title and, when `session-panel` is advertised, panel state, delete returns 204

### Requirement: Covered behaviour - messages listing and order
The suite SHALL cover messages listing and order.

#### Scenario: Messages listed ascending
- **WHEN** `listMessages` is invoked
- **THEN** messages are returned in ascending order

### Requirement: Covered behaviour - full turn
The suite SHALL cover a full turn with event order and persisted messages.

#### Scenario: Full turn with event order
- **WHEN** `createTurn` is invoked and events are streamed
- **THEN** events arrive in order and messages are persisted

### Requirement: Covered behaviour - tool turn
The suite SHALL cover a tool turn.

#### Scenario: Tool turn tested
- **WHEN** a turn requests a tool call
- **THEN** the tool call, its result and a final reply are observed

### Requirement: Covered behaviour - failed turn
The suite SHALL cover a failed turn.

#### Scenario: Failed turn tested
- **WHEN** a turn fails
- **THEN** the turn ends with `turn.failed` carrying reason, error_kind and detail

### Requirement: Covered behaviour - cancellation
The suite SHALL cover cancellation.

#### Scenario: Cancellation tested
- **WHEN** `cancelTurn` is invoked
- **THEN** the turn ends with `turn.cancelled`

### Requirement: Covered behaviour - busy session
The suite SHALL cover a busy session.

#### Scenario: Busy session tested
- **WHEN** `createTurn` is invoked on a session with an active turn
- **THEN** the response is `409 session_busy`

### Requirement: Covered behaviour - reconnection and events_expired
The suite SHALL cover reconnecting with `Last-Event-ID` and `events_expired`.

#### Scenario: Reconnection with Last-Event-ID
- **WHEN** a client reconnects with `Last-Event-ID`
- **THEN** events after that id are replayed

#### Scenario: events_expired tested
- **WHEN** events are no longer retained
- **THEN** the response is `410 events_expired`

### Requirement: Covered behaviour - problem documents
The suite SHALL cover problem documents for each error code.

#### Scenario: Problem documents for each error code
- **WHEN** each error condition is triggered
- **THEN** a Problem+JSON document with the corresponding `code` is returned

### Requirement: Covered behaviour - strict request validation
The suite SHALL cover strict request validation.

#### Scenario: Strict request validation tested
- **WHEN** a request body contains an unknown field
- **THEN** the request is rejected

### Requirement: Covered behaviour - unknown ids
The suite SHALL cover unknown ids.

#### Scenario: Unknown ids tested
- **WHEN** an unknown session or turn id is used
- **THEN** the response is `404` with the appropriate code

### Requirement: Covered behaviour - bearer token handling
The suite SHALL cover bearer token handling when a token is configured.

#### Scenario: Bearer token handling
- **WHEN** a token is configured and a request is made without it
- **THEN** the response is `401 unauthorized`

### Requirement: Conformance backend profile
To test turns deterministically without a model, an implementation started in conformance mode SHALL expose a backend with id `conformance`. The reply SHALL contain the text of the last user message delivered in at least two `model.delta` events. A user message starting with `/tool <name> <rest>` SHALL cause one tool call, its result and a final reply. `/fail` SHALL make the backend fail. `/slow` SHALL keep the turn running until cancelled.

#### Scenario: Conformance backend echoes last user message
- **WHEN** the `conformance` backend receives a turn
- **THEN** the reply contains the last user message text in at least two `model.delta` events

#### Scenario: Conformance backend handles /tool
- **WHEN** a user message starts with `/tool <name> <rest>`
- **THEN** one tool call, its result and a final reply are produced

#### Scenario: Conformance backend /fail
- **WHEN** a user message is `/fail`
- **THEN** the backend fails

#### Scenario: Conformance backend /slow
- **WHEN** a user message is `/slow`
- **THEN** the turn keeps running until cancelled

### Requirement: Conformance covers typed messages and reasoning
The black-box suite SHALL validate typed message shapes, assistant backend metadata, reasoning deltas and persisted parts, and rejection of reasoning user input, while retaining existing coverage.

#### Scenario: Reasoning and validation
- **WHEN** the suite invokes `/think` and submits a reasoning input part
- **THEN** it verifies the reasoning stream and stored part and the `400 validation_error`

### Requirement: Routing errors remain available without credentials
The black-box suite SHALL check JSON routing errors without credentials, including an unknown path and a disallowed method, regardless of whether a bearer token is configured.

#### Scenario: Protected deployment routing errors
- **WHEN** the suite requests an unknown path or disallowed method without credentials
- **THEN** it observes the corresponding 404 or 405 problem response

### Requirement: Conformance covers viewer, authors, and participants

The black-box suite SHALL exercise `getMe`, validate author fields in message responses and events, verify session participant coverage, and check that turn input rejects client-supplied authorship.

#### Scenario: Authored tool turn

- **WHEN** the suite calls `getMe` and runs the deterministic tool turn
- **THEN** the input author matches the viewer and assistant authors match the configured agent participant
- **AND** the returned content identifies a tool distinct from the calling agent
- **AND** the result links to the streamed call by id and its author matches the persisted message
- **AND** the session's participants include all authors exactly once after the suite reads history across multiple pages

#### Scenario: Client-supplied author

- **WHEN** the suite submits turn input with an `author` field
- **THEN** it observes `400 validation_error`

#### Scenario: Protected viewer endpoint

- **WHEN** the suite targets a bearer-protected deployment
- **THEN** it verifies that invalid or missing credentials for `getMe` receive `401 unauthorized`

### Requirement: Conformance covers Agent lifecycle and session references

The black-box suite SHALL gate Agent lifecycle and reference creation checks on the `agents` capability, validate Agent and session responses against the contract, and retain inline session coverage for all implementations supporting sessions.

#### Scenario: Agent lifecycle over HTTP

- **WHEN** the implementation advertises `agents`
- **THEN** the suite covers create with `Location`, read, paginated list, update, and idempotent archive
- **AND** it verifies stable IDs, readable archived records, and bearer protection when configured

#### Scenario: Session read reflects current agent configuration

- **WHEN** the suite creates a session, edits the referenced agent, and reads the existing session
- **THEN** it verifies the same agent reference and the updated configuration in the session response
- **AND** it verifies listing by agent ID and continued use of existing sessions

#### Scenario: Inline compatibility

- **WHEN** the suite creates a session through deprecated inline configuration
- **THEN** it verifies creation succeeds and the session subsequently reports the resolved persisted agent configuration

#### Scenario: Agent and session write failures

- **WHEN** writes use invalid fields, duplicate names, unknown or archived IDs, or mixed session creation modes
- **THEN** the suite verifies the documented status, Problem code, and absence of partial writes

#### Scenario: Default maximum steps

- **WHEN** the suite creates an Agent without `max_steps`
- **THEN** the response reports a value of 100

### Requirement: Conformance covers backend model catalogs

The conformance suite SHALL gate model catalog checks on `backend-model-catalog` and exercise the HTTP contract using a deterministic backend fixture. The fixture SHALL provide multiple identifiers and support a controlled catalog change without requiring installed models.

#### Scenario: Read a catalog after a provider change

- **WHEN** the suite reads a participating backend's catalog, changes the fixture's catalog and reads it again
- **THEN** each response validates against OpenAPI and the second response reflects the change

#### Scenario: Bind a model from a catalog

- **WHEN** the suite creates an Agent with a listed identifier and creates a session referencing that Agent
- **THEN** the Agent and session report the selected identifier
- **AND** an Agent write with a nondefault identifier missing from the catalog is rejected

#### Scenario: Check access and unsupported IDs

- **WHEN** the suite invokes discovery without valid credentials on an authenticated server, or invokes it with valid credentials for an unknown or unsupported backend
- **THEN** the response validates against the corresponding OpenAPI problem shape and code

### Requirement: Conformance covers Skill management and captured attachments

The HTTP-only suite SHALL gate Skill checks on the skills capability and validate responses against shared schemas. It SHALL cover CRUD, cursor pagination, strict input, bearer protection, duplicate names, attachment conflicts, and current Skill resolution in existing sessions. It SHALL verify storage remains intact after rejected writes.

#### Scenario: Lifecycle and name normalization

- **WHEN** an implementation advertises skills
- **THEN** the suite covers create with Location, read, update, paginated list, delete, and unknown IDs
- **AND** duplicate name checks include tabs, line breaks, nonbreaking spaces, and distinct case and internal whitespace

#### Scenario: Existing sessions resolve Skill edits and detachment

- **WHEN** the suite attaches Skills to an Agent, creates a session, then edits or detaches a Skill and reads or continues the session
- **THEN** Agent responses show the current IDs and session responses show the current Skill values
- **AND** a later turn uses the edited attachment set
- **AND** deleting a detached Skill does not remove session history

#### Scenario: Invalid and conflicting writes

- **WHEN** the suite sends unknown fields, null required values, duplicate attachment IDs, unknown Skill references, or deletion of attached Skills
- **THEN** it verifies the documented problem status and code and absence of partial writes
- **AND** an archived Agent's retained attachment also prevents deletion

#### Scenario: Protected operations

- **WHEN** authentication is enabled and the suite calls Skill operations without valid credentials
- **THEN** it receives the existing unauthorized problem and bearer challenge

### Requirement: Conformance covers qualified Skill attachments

The HTTP-only suite SHALL gate qualified attachment checks on `skill-references` and validate new response fields against the shared schemas. It SHALL exercise canonical managed paths, reference order, legacy ID projection, and atomic rejection of malformed or unknown selections.

#### Scenario: Create, rename, and detach

- **WHEN** the suite creates two managed Skills and attaches their returned paths to an agent, renames one Skill, and then clears the agent's references
- **THEN** the agent returns the paths in attachment order, the renamed path still identifies the same managed record, and clearing the list also clears the managed ID projection

#### Scenario: Invalid writes preserve an existing agent

- **WHEN** the suite submits duplicate, malformed, mixed-field, or unknown references together with an agent name change
- **THEN** it verifies the documented problem status and code and that both the agent name and references stay intact

#### Scenario: Legacy client continues to work

- **WHEN** a client on a supporting server creates and edits an agent using only `skill_ids`
- **THEN** the server accepts valid legacy requests and returns compatible managed IDs

### Requirement: Conformance covers project management and membership

The HTTP-only suite SHALL gate project management and membership checks on `projects`, use the advertised active workspace, and validate success and Problem responses against the contract. The suite SHALL use a documented workspace fixture for directory checks.

#### Scenario: Project lifecycle and rejected writes

- **WHEN** the suite creates, reads, paginates, updates and deletes projects
- **THEN** it verifies workspace ownership, stable IDs, Location, name conflicts and bearer protection when configured
- **AND** it verifies strict inputs, unknown and mismatched IDs, directory validation and unchanged state after a rejected write

#### Scenario: Session membership and deletion conflict

- **WHEN** the suite creates projectless and project sessions with inline settings and with an agent reference where available
- **THEN** it verifies membership on create, read, patch and list, including combined filters and pagination
- **AND** it checks that a project with sessions cannot be deleted and can be deleted after those sessions are removed

### Requirement: Conformance covers the contextual Skill catalog

The HTTP-only suite SHALL gate catalog checks on `project-skill-catalog` and use a documented workspace fixture with workspace and project definitions. It SHALL validate origin metadata, qualified references, context selection and page boundaries against the contract.

#### Scenario: Scoped paginated listing

- **WHEN** the suite lists Skills with project, agent and combined selectors
- **THEN** it verifies the expected global, workspace and project entries without unrelated project definitions or duplicate pages
- **AND** a project name or directory update affects the next catalog read and an available reference can be attached

#### Scenario: Invalid selectors and protected operations

- **WHEN** the suite submits malformed or unknown selectors, or lacks credentials on a protected deployment
- **THEN** it receives the documented Problem response and bearer challenge where applicable

### Requirement: Conformance covers agent scope

The black-box suite SHALL gate agent scope checks on `agent-scope`. It SHALL verify global defaults, scope validation and omission semantics, and workspace-bound selection when the target reports an active workspace. A suite with multiple workspace contexts sharing agent data SHALL also verify list and session creation eligibility across contexts.

#### Scenario: No active workspace
- **WHEN** the target advertises agent scope and reports a null active workspace
- **THEN** the suite verifies global defaults and rejection of a non-null workspace ID without partial writes

#### Scenario: Active workspace
- **WHEN** the target advertises agent scope and reports an active workspace
- **THEN** the suite verifies bind, list, select, retain, and clear through HTTP under a stable agent ID
- **AND** it verifies that writing a different workspace ID leaves storage intact

#### Scenario: Another workspace can see the same agent data
- **WHEN** the suite can access the same agent records from a different workspace or without a workspace
- **THEN** it verifies that paginated lists exclude out-of-scope agents, direct new session selection fails, and existing sessions still resolve their agent reference

### Requirement: Covered behaviour - structured user input

The black-box suite SHALL gate structured input tests on `user-input`. A conformance server advertising it SHALL make `/ask-user` on the conformance backend produce a deterministic request with single- and multiple-choice questions and finish the same turn after answer or dismissal.

#### Scenario: Discover, answer and resume via HTTP

- **WHEN** the suite starts a deterministic input turn and disconnects or reconnects
- **THEN** it validates the request and resolution event schemas, the waiting state, the pending list and stable identifiers
- **AND** it verifies answer validation, busy protection, successful resolution and exactly one linked result on the original turn

#### Scenario: Dismissal, stale requests and cancellation

- **WHEN** the suite dismisses, retries a resolved request, targets an unknown request or cancels a waiting turn
- **THEN** it verifies the documented outcome, problem codes and absence of duplicate results

### Requirement: Conformance covers session panel state and board change events

The HTTP-only suite SHALL gate session panel checks on `session-panel` and board event checks on `session-panel` together with `project-kanban-board`. It SHALL validate panel defaults, reads and rejected patches against the contract, and SHALL read `board.updated` from `streamSessionEvents` after board mutations made through HTTP.

#### Scenario: Panel state over HTTP

- **WHEN** the suite creates a session, reads it, patches `panel`, and sends an invalid panel patch
- **THEN** it verifies the closed default, the stored values after the patch, and a validation problem for the invalid patch

#### Scenario: Board change events over HTTP

- **WHEN** the suite opens a session stream for a session in a project with an enabled board and mutates the board through HTTP
- **THEN** it reads one `board.updated` event for that project in event order
- **AND** a session stream of another project receives none

### Requirement: Conformance covers OpenSpec project support

The HTTP-only suite SHALL gate OpenSpec checks on `openspec` and use documented fixtures for a project directory with an OpenSpec root and for the reported CLI version. It SHALL validate state, change, artifact and archive reads, the disabled project and unknown change responses, enabling outcomes for a supported, an unsupported and a missing CLI, and `openspec.updated` after enabling and disabling, against the contract.

#### Scenario: Reads and refusals

- **WHEN** the suite reads a fixture project's OpenSpec state, a change, an artifact and the archive, and requests an unknown change and a disabled project
- **THEN** it verifies the documented shapes and the `openspec_change_not_found` and `openspec_unavailable` problems

#### Scenario: Enabling outcomes

- **WHEN** the suite enables OpenSpec support with a supported reported version, an unsupported one and no CLI
- **THEN** it verifies the enabled project, `openspec_version_unsupported` with the reported version and range, and `openspec_cli_unavailable`

#### Scenario: Change events over HTTP

- **WHEN** the suite opens a session stream for a session in the fixture project and enables and disables OpenSpec support through HTTP
- **THEN** it reads one `openspec.updated` event per change in event order

### Requirement: Conformance covers built-in documentation

When `built-in-documentation` is advertised, the conformance suite SHALL verify the capability, default exclusion from stored reads, audience and origin selection, entry fields, direct read, read-only mutations, statistics counts, pagination, and invalid filter handling. When the capability is absent, documentation tests SHALL be skipped.

#### Scenario: A supporting server is exercised

- **WHEN** the suite runs against a server advertising `built-in-documentation`
- **THEN** it verifies that default list and search return only stored entries
- **AND** it selects documentation by audience and origin and validates origin, audiences, document, and heading
- **AND** it reads a documentation chunk by ID

#### Scenario: Documentation mutations are exercised

- **WHEN** the suite patches or deletes a built-in documentation ID
- **THEN** it receives `409 memory_read_only`
- **AND** the entry remains readable

#### Scenario: Documentation statistics are exercised

- **WHEN** the suite reads memory statistics
- **THEN** it validates the documentation availability and per-audience chunk counts
- **AND** stored totals remain separate

#### Scenario: Documentation pagination and validation are exercised

- **WHEN** the suite follows a documentation cursor or supplies invalid selectors
- **THEN** pages continue without stored entries or duplicates
- **AND** invalid selectors return `400 validation_error`

#### Scenario: An unsupported server is skipped

- **WHEN** the suite runs against a server that does not advertise `built-in-documentation`
- **THEN** documentation-specific tests are skipped
- **AND** the existing memory tests continue

### Requirement: Covered behaviour - execution correlation
The HTTP suite SHALL verify server-assigned turn IDs across admission, event streams, nested messages, committed history and terminal resources for successful, tool, failed and cancelled runs. It SHALL exercise strict input and gate optional features by advertised capability.

#### Scenario: Consecutive outcomes
- **WHEN** the suite runs a tool exchange, a backend failure and a cancelled slow turn in one session
- **THEN** each run has a distinct ID, every emitted run event and associated message matches its own ID and later reads preserve the corresponding outcome

### Requirement: Exercise negotiated session moves

The HTTP-only suite SHALL branch on advertised `session-project-move` support and validate responses against the contract. Project creation and filtering coverage SHALL still run on servers advertising only `projects`.

#### Scenario: Moves available

- **WHEN** a supporting server receives assignment, reassignment, repeated destination, omission and explicit removal patches
- **THEN** the suite verifies response IDs, subsequent reads, filtered pagination, projectless listing and project deletion eligibility

#### Scenario: Rejection preserves state

- **WHEN** a mixed patch contains a malformed or missing destination, or changes membership during active work
- **THEN** the suite checks the corresponding 400, 404 or 409 Problem and verifies unchanged title and membership by reading the session again

#### Scenario: Legacy strictness

- **WHEN** a server with projects lacks the move capability
- **THEN** both a valid project ID and explicit null on update return 400 validation_error for project_id without applying other fields

### Requirement: Verify linked session summaries over HTTP

The HTTP-only suite SHALL gate summary checks on project-board-session-summaries, check its capability dependencies and validate board, single-card and history responses against the contract. Existing board and run coverage SHALL remain independent of summary support.

#### Scenario: Counts, priority and freshness

- **WHEN** a fixture starts with an empty card and creates more than three linked sessions including controlled active work and, with user-input, a waiting session
- **THEN** the suite verifies zero and populated counts, three-entry priority order, matching card reads and complete newest-first history
- **AND** it verifies current titles and activity after rename and completion without changing launch times

#### Scenario: Removed or moved sessions

- **WHEN** the suite moves a session where supported and deletes a linked session
- **THEN** it verifies historical association and unavailable entries without live session details
- **AND** requests under another project or a disabled board disclose no summaries

#### Scenario: Compatibility

- **WHEN** the server supports board runs without summaries
- **THEN** the suite continues to exercise board and launch history operations without requiring summary fields

### Requirement: Exercise agent board proposals over HTTP

The HTTP-only suite SHALL gate edit cases on project-board-edit-approval and exercise deterministic tool calls through public session turns. It SHALL validate pending requests, stream events, answers, persisted review pages, board reads and Problem responses. Existing tool-approval checks SHALL continue independently.

#### Scenario: Typed creation and edit

- **WHEN** a fixture creates a typed card and proposes a title and description update
- **THEN** the suite checks the effective type, unchanged board before acceptance, preview contents after reconnect and one edit after matching acceptance
- **AND** it checks replay, preserved creation retry, complete history and one board event where supported

#### Scenario: No authorization

- **WHEN** the suite exercises invalid edits, denial, chat assent, unavailable or wrong preview IDs, reusable decisions and cancellation
- **THEN** it verifies no unauthorized mutation, no reusable grant, correct pending or terminal state and a fresh prompt on a new valid call

#### Scenario: Race across sessions

- **WHEN** two sessions review the same revision and attempt to approve different fields
- **THEN** exactly one acceptance succeeds and the loser receives conflict, remains visible as stale and cannot change the winner's values
- **AND** a separate case checks that a direct card mutation also invalidates an outstanding review

### Requirement: Verify task session links over HTTP

The HTTP-only suite SHALL gate link checks on task-session-links and use the active workspace. It SHALL validate summaries, pages, literal admission, retries, title behavior and Problem responses against the contract. Checks for moves, runs, agent calls and group chat SHALL use appropriate supported fixtures.

#### Scenario: Origins and movement

- **WHEN** a conversation creates and takes tasks, launches are added, and the conversation moves from A to B and then to No project
- **THEN** the suite follows both HTTP directions after each step, checks canonical IDs and original ownership, verifies unique pairs with complete events across pages, and confirms launch-only history and old preview counts
- **AND** new submissions against an old project are rejected without losing historical reads

#### Scenario: Literal input and replay

- **WHEN** the suite submits a card containing a slash command and mentions, retries after acceptance and then deliberately submits again with a fresh request ID
- **THEN** it verifies literal messages, normal recipients, two origin events on one pair, one backlog take and no command dispatch or extra launch
- **AND** conflicting retries, busy chats and malformed requests leave persisted state unchanged

#### Scenario: Title and transition rules

- **WHEN** the suite exercises untitled, renamed and explicitly cleared chats with backlog, active and completed cards
- **THEN** it checks first-link naming, preserved user choices, unchanged existing takers and stable session IDs after task edits

#### Scenario: Backward compatibility

- **WHEN** the capability is missing
- **THEN** existing project, session and run tests continue without requiring link fields

### Requirement: Verify task result history over HTTP

The HTTP-only suite SHALL select workflow versions by advertised capabilities in existing board, link, edit and scenario tests. It SHALL validate request failures, worker and history representations, concurrency, replay and context through a deterministic fixture. Existing v1 checks SHALL still execute against legacy implementations.

#### Scenario: Parallel execution and outcomes

- **WHEN** the suite starts a manual worker and a group run on one card
- **THEN** it verifies two workers, intermediate In progress after one result, and final Done only for a last completed outcome
- **AND** it exercises failed and cancelled final outcomes with zero workers and In progress, including an earlier successful result

#### Scenario: Repeat after Done

- **WHEN** a completed card is started again through each available entry point
- **THEN** the suite verifies preserved history, one worker per accepted request, unchanged literal first message and chronological earlier summaries in the new work context
- **AND** a result committed after admission is absent from that fixed snapshot

#### Scenario: Target selection and race

- **WHEN** concurrent Finish calls select the same worker and the winner retries its request
- **THEN** the suite verifies one committed result, identical replay, a conflicting second decision and unchanged unrelated workers
- **AND** malformed summaries, foreign references and retired routes produce the documented Problems without mutation

#### Scenario: Scenario documents

- **WHEN** each supported Ideas, Review or Debate fixture succeeds, stops or fails
- **THEN** successful task and launch reads reference the same document, unsuccessful ones expose only a textual task outcome, and all terminal workers disappear once
- **AND** a paused scenario and a normal chat reply retain their workers
