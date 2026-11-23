# Spec Delta

## MODIFIED Requirements

### Requirement: Agent writes validate configuration

`createAgent` SHALL require a nonblank `name` and a configured `backend_id`. The API SHALL trim surrounding name whitespace. Omitted `system_prompt`, `max_steps`, and `model` SHALL default to an empty string, 100, and null. `max_steps` SHALL be a positive integer. An explicit model SHALL reference the selected backend's configured model binding or, for a backend that advertises model discovery, a model identifier in its live catalog. Agent request bodies SHALL be strict.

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

#### Scenario: Default maximum steps

- **WHEN** an agent is created without `max_steps`
- **THEN** its maximum step count is 100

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

`createSession` SHALL accept `agent_id` and optional `title` for reference creation, or the deprecated inline configuration with optional `title`. Inline creation SHALL require `backend_id`, default omitted `system_prompt` to an empty string and `max_steps` to 100, and accept an optional `model` using the same model binding semantics. An omitted or null inline `model` SHALL resolve the configured binding when known. OpenAPI SHALL mark all inline configuration fields deprecated. Session creation SHALL store only the resolved agent reference and SHALL NOT retain per-session configuration overrides.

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
