# HTTP API contract delta

## MODIFIED Requirements

### Requirement: Backend operations
The API SHALL expose `getInfo`, `listBackends`, `getBackend` and `checkBackend`. `listBackends` is read-only in this version. `getBackend` returns id, kind, model and optional `node`. `checkBackend` is a readiness probe returning `{ok, detail}` for the backend's configured or intrinsic model.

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

## ADDED Requirements

### Requirement: Turn failures identify missing model selection

A turn that fails because a required model or backend model source was never selected SHALL use reason `backend_error`, error kind `model_required`, and a detail identifying the appropriate configuration action. The SSE failure and persisted failed turn SHALL carry the same diagnostic.

#### Scenario: Existing agent has no effective model
- **WHEN** an existing agent with a null model starts a turn against an enabled Ollama, Reflection, or OpenRouter backend with no default
- **THEN** the failed event and fetched turn report `backend_error` with `error_kind: model_required`
- **AND** their detail identifies agent model selection and backend default configuration as ways to proceed

#### Scenario: A selected model disappears
- **WHEN** the provider reports that a model selected for the turn no longer exists
- **THEN** the failure retains `model_not_found` and its detail directs the caller to verify the selected model
