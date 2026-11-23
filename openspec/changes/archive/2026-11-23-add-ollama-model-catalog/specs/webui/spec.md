# Spec Delta

## ADDED Requirements

### Requirement: Backend details show a refreshable model catalog

System backend details SHALL load the model catalog when the server and backend advertise support. The page SHALL show the returned identifiers and an accessible Refresh action scoped to that backend, with distinct loading, empty and error states.

#### Scenario: Refresh the displayed model list

- **WHEN** the user opens a supported backend and activates Refresh after the provider's models have changed
- **THEN** the page requests the catalog again and replaces the displayed list with the result
- **AND** the user can still run the separate readiness check

#### Scenario: Refresh fails

- **WHEN** a refresh fails after a successful load
- **THEN** the page retains the last successful list, marks it as out of date, and offers another refresh

#### Scenario: Catalog is unsupported

- **WHEN** the server or backend does not advertise catalog support
- **THEN** the page keeps its existing backend details and issues no catalog request

### Requirement: The Agent form offers models from the selected backend

For a backend with advertised catalog support, the Agent form SHALL offer the exact identifiers returned by discovery as explicit choices, retain the backend-default choice, and show loading, empty and failure states with a refresh action. For other backends, the form SHALL retain its configured-binding choices.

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
- **AND** a failed fetch never exposes a stale list as fresh choices

## MODIFIED Requirements

### Requirement: Browse and manage agents

On servers advertising `agents`, the Agents screen SHALL list active and archived records with cursor pagination. It SHALL show each record's name, backend, model or backend default, and archive status. Users SHALL be able to create agents and edit active agents through labelled forms for name, backend, model binding, system prompt, and maximum steps.

#### Scenario: Browse multiple pages

- **WHEN** the list spans multiple pages
- **THEN** users can load subsequent pages, including archived records, without duplicating records

#### Scenario: Create an agent

- **WHEN** a user submits valid settings with a configured backend
- **THEN** the saved agent appears in the list and becomes selectable in New chat

#### Scenario: Edit an agent's backend and model

- **WHEN** a user switches backends or switches an explicit model to the backend default
- **THEN** the form offers the backend-default option and the resulting backend's explicit model choices
- **AND** the saved agent reflects the chosen backend and model setting

#### Scenario: Save is rejected

- **WHEN** a save fails because of validation or an active name conflict
- **THEN** the form retains the entered values and displays the API problem so the user can correct them
