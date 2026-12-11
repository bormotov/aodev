# Spec Delta

## MODIFIED Requirements

### Requirement: The Agent form offers models from the selected backend
For a backend with advertised catalog support, the Agent form SHALL offer the exact identifiers returned by discovery as explicit choices, retain the backend-default choice, and show loading, empty and failure states with a refresh action. For other backends, the form SHALL retain its configured-binding choices. For a `llamacpp` backend, the form SHALL also accept a user-entered model identifier and offer distinct identifiers saved on other agents using that same backend as suggestions.

#### Scenario: Select an Ollama model
- **WHEN** a user selects a supported Ollama backend and chooses a listed model
- **THEN** the existing Agent operation receives the exact identifier in `model`
- **AND** selecting backend default sends a null model when setting the binding

#### Scenario: Switch backends before the old request finishes
- **WHEN** a user changes backend while the old catalog is loading
- **THEN** the form clears the old model selection and shows only choices for the new backend
- **AND** a late response for the previous backend cannot replace those choices

#### Scenario: The catalog changes while editing
- **WHEN** a successful refresh no longer lists a newly selected model
- **THEN** the form identifies that choice as unavailable and requires a new choice before saving it
- **AND** an existing stored binding can still be retained for an edit on the same backend

#### Scenario: The catalog is empty or unavailable
- **WHEN** the catalog returns no models or a request fails
- **THEN** the form explains the state and allows a retry or saving with backend default
#### Scenario: The catalog is empty or unavailable

- **WHEN** the catalog returns no models or a request fails
- **THEN** the form explains the state and allows a retry or saving with backend default
- **AND** a failed fetch never exposes a stale list as fresh choices

#### Scenario: Enter a llama.cpp model identifier
- **WHEN** a user creates or edits an agent on a `llamacpp` backend and enters an identifier not present among the suggestions
- **THEN** the form submits that exact identifier as the agent model

#### Scenario: Suggest identifiers saved on the same backend
- **WHEN** the model field is opened for a `llamacpp` backend with other agents that have explicit model identifiers
- **THEN** the form offers each distinct identifier used by agents on that backend as a selectable suggestion
- **AND** identifiers from other backends are not offered
- **AND** the user can still enter an identifier absent from the suggestions

#### Scenario: Choose backend default for llama.cpp
- **WHEN** a user leaves the model field empty for a `llamacpp` backend
- **THEN** the Agent operation receives a null model and llama.cpp uses the backend configured model source
