# Spec Delta

## ADDED Requirements

### Requirement: Agent operations expose persistent resources

The v1 API SHALL advertise `agents` in `getInfo` when it supports Agent operations and session creation by reference. Agent operations SHALL use the existing bearer security. An Agent SHALL expose its server-assigned opaque `id`, `name`, `backend_id`, nullable `model`, `system_prompt`, `max_steps`, and `archived` state.

#### Scenario: Create and read an agent
- **WHEN** a client sends a valid `POST /v1/agents` (`createAgent`)
- **THEN** it receives `201`, the Agent with `archived: false`, and a `Location` header
- **AND** `GET /v1/agents/{agent_id}` (`getAgent`) returns that Agent

#### Scenario: List agents
- **WHEN** a client calls `GET /v1/agents` (`listAgents`)
- **THEN** it receives `200` and `{items, next_cursor}` with agents in ascending ID order, including archived records
- **AND** `limit` and `cursor` follow the shared pagination contract

#### Scenario: Access requires credentials when authentication is enabled
- **WHEN** a client invokes a protected Agent operation without valid credentials
- **THEN** the API returns `401 unauthorized` with a bearer challenge

### Requirement: Agent writes validate configuration

`createAgent` SHALL require a nonblank `name` and a configured `backend_id`. The API SHALL trim surrounding name whitespace. Omitted `system_prompt`, `max_steps`, and `model` SHALL default to an empty string, 8, and null. `max_steps` SHALL be a positive integer. An explicit model SHALL reference the selected backend's configured model binding. Agent request bodies SHALL be strict.

#### Scenario: Invalid fields
- **WHEN** an agent write supplies an unknown field, a blank name, an invalid field type, an unconfigured backend, or a model incompatible with the resulting backend
- **THEN** the API returns `400 validation_error` and leaves storage intact

#### Scenario: Duplicate name
- **WHEN** a client creates an agent or renames an active agent to a name already used by another active agent, applying the store's comparison rule
- **THEN** the API returns `409 agent_name_conflict` and leaves storage intact

### Requirement: Agent update and archive preserve identity

`PATCH /v1/agents/{agent_id}` (`updateAgent`) SHALL return `200` with the updated active Agent. The merge patch SHALL accept only configuration fields, preserve omitted values, and accept null for `model` to select the backend default. `POST /v1/agents/{agent_id}/archive` (`archiveAgent`) SHALL be idempotent and return `200` with the archived Agent. Archive SHALL preserve existing sessions. The API SHALL expose archival as the Agent removal operation.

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

Every session representation from an implementation advertising `agents` SHALL include `agent_id` from the persisted reference and `agent` with the captured configuration. The existing snapshot fields SHALL be preserved and the snapshot SHALL add the captured `model`, with null denoting backend default. A session with no recoverable historical configuration SHALL retain its stored reference and carry a null snapshot.

#### Scenario: Agent edits affect future sessions only
- **WHEN** a client creates a session, edits its agent, and creates another session from that agent
- **THEN** both sessions carry the same `agent_id` and each carries the configuration captured at its own creation
- **AND** the first session keeps its captured configuration in subsequent reads and turns

#### Scenario: Filter by the reported agent reference
- **WHEN** a client uses a session's reported `agent_id` to filter `listSessions`
- **THEN** the session is included in the matching results
- **AND** historical filter values that matched before the change continue to match

### Requirement: Session creation modes are exclusive

`createSession` SHALL accept `agent_id` and optional `title` for reference creation, or the deprecated inline configuration with optional `title`. Inline creation SHALL require `backend_id`, default omitted `system_prompt` to an empty string, and accept an optional `model` using the same model binding semantics. An omitted or null inline `model` SHALL capture the configured binding when known. OpenAPI SHALL mark all inline configuration fields deprecated.

#### Scenario: Reject mixed input
- **WHEN** a client sends `agent_id` alongside any inline configuration field
- **THEN** the API returns `400 validation_error` and creates no session

#### Scenario: Select an unknown or archived agent
- **WHEN** a client selects an unknown agent or an archived agent
- **THEN** the API returns `404 agent_not_found` or `409 agent_archived`, respectively, and creates no session

#### Scenario: Capture the configured default model
- **WHEN** a client creates a session from an agent whose `model` is null
- **THEN** the snapshot captures the current configured model binding, or retains null if only a backend default is available

## MODIFIED Requirements

### Requirement: Errors use RFC 9457 problem+json

Errors SHALL use `application/problem+json` (RFC 9457) with an extra machine-readable `code`. Error codes: `validation_error` (400), `unauthorized` (401), `session_not_found`, `turn_not_found`, `backend_not_found`, `agent_not_found` (404), `session_busy`, `session_conflict`, `agent_name_conflict`, `agent_archived` (409), `events_expired` (410), `internal_error` (500).

#### Scenario: Problem document carries a code
- **WHEN** an error response is returned
- **THEN** the body is a Problem+JSON document with a `code` field

### Requirement: Session operations

The API SHALL expose `createSession` (201 with `Location`; body selects an agent by ID when supported or carries inline configuration), `listSessions` (newest-updated first, filter `agent_id`), `getSession` (summary incl. `active_turn_id` or null), `updateSession` (JSON merge patch; only `title` mutable) and `deleteSession` (204; `409 session_busy` while a turn runs).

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

### Requirement: createSession defaults max_steps when omitted

`createSession` SHALL accept an inline body without `max_steps` and use the default of eight, matching the CLI default. For creation by reference, the captured `max_steps` SHALL come from the selected agent.

#### Scenario: Omitted max_steps uses the default
- **WHEN** a session is created with inline configuration without `max_steps`
- **THEN** the stored agent snapshot uses eight
