# Spec Delta

## MODIFIED Requirements

### Requirement: Session creation modes are exclusive

`createSession` SHALL accept optional `title` with either `agent_id` or inline `backend_id`. Inline `system_prompt` defaults to empty and `max_steps` to 100. Optional inline `model` follows model binding rules, using the configured binding when known for null or omission. OpenAPI SHALL deprecate all inline configuration fields. Sessions SHALL store the resolved agent reference and any session role IDs without per-session configuration overrides.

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

## ADDED Requirements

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
