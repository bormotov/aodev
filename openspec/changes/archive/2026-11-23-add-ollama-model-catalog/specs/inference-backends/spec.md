# Spec Delta

## ADDED Requirements

### Requirement: Ollama exposes a live model catalog

Ollama model discovery SHALL read the configured instance's `/api/tags` with the backend's credentials and timeouts. It SHALL return distinct model identifiers in stable lexical order, retaining tags and case. Discovery SHALL require neither a configured default model nor a successful readiness check and SHALL perform no model load or generation.

#### Scenario: Catalog is available without a ready default

- **WHEN** the provider lists models and the configured default is absent or unset
- **THEN** discovery returns the listed identifiers
- **AND** readiness still reflects the status of the configured default

#### Scenario: The provider has no models

- **WHEN** Ollama successfully returns an empty model list
- **THEN** discovery succeeds with an empty list

#### Scenario: The catalog cannot be read

- **WHEN** the request fails or the response violates the catalog shape
- **THEN** discovery reports a failure

### Requirement: Ollama uses the selected generation model

Each Ollama completion SHALL use the model bound to the effective turn configuration when present and otherwise use the backend default. The selected model SHALL apply to every completion in the turn without changing the shared backend default.

#### Scenario: Agents on one backend use different models

- **WHEN** concurrent turns on one Ollama backend have different captured model bindings
- **THEN** each request to Ollama carries its own bound identifier, including requests following client tool results

#### Scenario: The captured model has been removed

- **WHEN** Ollama reports that the model requested by an existing session is missing
- **THEN** the turn fails through the existing `model_not_found` path
