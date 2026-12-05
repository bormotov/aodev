# Spec Delta

## ADDED Requirements

### Requirement: HTTP exposes the effective session command catalog

Implementations supporting HTTP session commands SHALL advertise `session-commands` in `getInfo`. Authenticated `listSessionCommands` at `GET /v1/sessions/{session_id}/commands` SHALL provide the caller's effective commands in name order with standard cursor pagination. Each entry SHALL include `name`, `description`, `kind` (`system` or `template`), nullable `argument_hint`, and `source` (`system`, `project`, `workspace`, `global`, or `built-in`).

#### Scenario: Catalog follows session context

- **WHEN** a caller lists commands for a session with a project template shadowing a workspace template
- **THEN** the catalog lists one entry for that name with project source and the project's metadata
- **AND** another project's private command and host filesystem paths are absent

#### Scenario: Catalog describes command arguments

- **WHEN** a caller lists commands
- **THEN** `search` has a query hint and `help` and `compact` have a null hint
- **AND** each template has a hint reflecting how its argument string or positional placeholders are used

#### Scenario: Session is inaccessible

- **WHEN** an authenticated caller lacks access to the requested session
- **THEN** discovery, invocation, history and the session stream return `404 session_not_found`

### Requirement: HTTP accepts structured command invocations

`invokeSessionCommand` at `POST /v1/sessions/{session_id}/commands` SHALL accept a strict JSON object with a required case-sensitive `name` and optional string `arguments` defaulting to the empty string. Accepted invocations SHALL return `202` with a stable invocation ID, the command identity, and a discriminator indicating whether the receipt carries a normal `Turn` or identifies a system action.

#### Scenario: Invoke a nested command

- **WHEN** a caller submits the name `team/review` and an argument string
- **THEN** the same template and argument grammar apply as for `/team/review` with those arguments
- **AND** the receipt identifies the invocation and the created turn, and the Location header points to that turn

#### Scenario: Invoke a system action

- **WHEN** a caller submits `help` without arguments
- **THEN** the receipt identifies a system invocation and the session stream reports its result
- **AND** no inference turn or ordinary user message is created

### Requirement: Rejected HTTP invocations return problem documents

HTTP command input SHALL use `application/problem+json` for rejection before admission. Rejected commands SHALL create no invocation, model turn, or ordinary message.

#### Scenario: Name is unknown or unavailable

- **WHEN** a syntactically valid name has no callable command in the authorized session context
- **THEN** the response is `404 command_not_found` with guidance to discover commands
- **AND** the response does not reveal whether the name exists in another context

#### Scenario: Arguments are invalid

- **WHEN** the request is malformed, `search` has a blank query, or `compact` or `help` receives a nonblank argument
- **THEN** the response is `400 validation_error` with safe usage guidance for an argument error

#### Scenario: Session is busy

- **WHEN** a compact request conflicts with an active or awaiting-input turn, or a turn or compact request conflicts with an active compaction
- **THEN** the conflicting request returns `409 session_busy`
- **AND** the problem carries the active turn ID when the blocker is a turn

### Requirement: Session SSE reports command invocations and outcomes

`streamSessionEvents` SHALL carry `command.invoked` for each admitted invocation and `command.completed` or `command.failed` for each system action. Events SHALL identify the session, invocation, and command. A system invocation starts `running` and has one terminal state, `done` or `failed`. A template invocation SHALL link its turn and user message. Command events SHALL be available independently of change-plan review support.

#### Scenario: Observe compaction progress

- **WHEN** a client follows the session stream during an admitted compaction
- **THEN** the stream publishes the running invocation before its terminal outcome
- **AND** a successful outcome reports the compaction result and memory disposition when applicable, including a distinct no-op result for irreducible history
- **AND** a failed outcome provides a safe failure code and detail

#### Scenario: Display search results

- **WHEN** an authorized search completes
- **THEN** its typed result carries bounded hits with source, record ID, scope, excerpt text, and a truncation flag
- **AND** an empty result carries an empty hit list and is distinct from unavailable or failed search

#### Scenario: Resume an interrupted subscription

- **WHEN** a client reconnects using a retained `Last-Event-ID`
- **THEN** events after that cursor replay in session order with stable SSE IDs across commands and any authorized change-plan events
- **AND** an expired cursor returns `410 events_expired`

### Requirement: Session history preserves command provenance and outcomes

`listSessionCommandInvocations` at `GET /v1/sessions/{session_id}/commands/invocations` SHALL expose cursor-paginated durable command history in admission order with invocation IDs and current outcomes. A template's expanded text SHALL be the stored user message and SHALL carry optional command provenance visible through `listMessages`. System actions SHALL remain outside the model transcript.

#### Scenario: Read template provenance after the turn

- **WHEN** a client reads messages and command history after a template turn
- **THEN** the user message contains the expansion and identifies the original command and invocation
- **AND** the invocation links to the same turn and message and expansion is evaluated only once

#### Scenario: Recover outcomes after replay expiry

- **WHEN** a client has no retained stream cursor and reads command history
- **THEN** it can recover accepted invocations and the available results, including results already stored before HTTP support
- **AND** a system action interrupted by a restart reaches a terminal failure unless its outcome was already committed

#### Scenario: Search result access has changed

- **WHEN** a caller who can read the session lacks current access to the originating result resource
- **THEN** live SSE, SSE replay, and history omit the protected payload and present a safe unavailable result for that viewer
- **AND** command arguments are not exposed in command events or command history
