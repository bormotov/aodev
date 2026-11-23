# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Agent writes validate configuration

`createAgent` SHALL require a nonblank `name` and a configured `backend_id`. The API SHALL trim surrounding name whitespace. Omitted `system_prompt`, `max_steps`, and `model` SHALL default to an empty string, 8, and null. `max_steps` SHALL be a positive integer. An explicit model SHALL reference the selected backend's configured model binding or, for a backend that advertises model discovery, a model identifier in its live catalog. Agent request bodies SHALL be strict.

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
- **THEN** it returns the same catalog problem as `listBackendModels` and leaves storage intact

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
