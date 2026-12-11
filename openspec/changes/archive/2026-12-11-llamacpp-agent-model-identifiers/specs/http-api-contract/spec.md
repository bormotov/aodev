# Spec Delta

## MODIFIED Requirements

### Requirement: Agent writes validate configuration

`createAgent` SHALL require a nonblank `name` and a configured `backend_id`. The API SHALL trim surrounding name whitespace. Omitted `system_prompt`, `max_steps`, and `model` SHALL default to an empty string, 100, and null. `max_steps` SHALL be a positive integer. An explicit model SHALL reference the selected backend's configured model binding or, for a backend that advertises model discovery, a model identifier in its live catalog. For a `llamacpp` backend, an explicit nonblank model identifier SHALL be accepted as an agent-specific model selection without catalog validation. Agent request bodies SHALL be strict.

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
