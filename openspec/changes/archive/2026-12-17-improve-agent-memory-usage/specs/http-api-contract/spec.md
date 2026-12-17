# Spec Delta

## MODIFIED Requirements

### Requirement: Base path and content conventions

The default API base path SHALL be `/v1`. The versioned Memory writes, Agent and Role create and patch operations, and command-aware turn submission SHALL use `/v2`. Request and response bodies SHALL be JSON in UTF-8, except the event stream which uses `text/event-stream`.

#### Scenario: Base path is /v1

- **WHEN** `openapi.yaml` is parsed
- **THEN** the versioned Memory writes, Agent and Role create and patch operations, and command-aware turn submission resolve under `/v2` and remaining operations including retired routes under `/v1`

#### Scenario: Event stream uses text/event-stream

- **WHEN** the `streamTurnEvents` operation is inspected
- **THEN** its response content type is `text/event-stream`

### Requirement: Evolution inside v1 is additive only

Changes inside `v1` SHALL be additive only, with the explicit retirement of superseded Memory writes and Agent and Role create and patch operations at their respective v2 cutovers. Clients MUST ignore unknown response fields, unknown event types and unknown content part types. Request bodies SHALL be strict (`additionalProperties: false`).

#### Scenario: Clients ignore unknown fields

- **WHEN** a response contains a field the client does not know
- **THEN** the client ignores it without error

#### Scenario: Request bodies are strict

- **WHEN** a client sends a write payload containing an unknown field to an active operation
- **THEN** the request is rejected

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

## ADDED Requirements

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
