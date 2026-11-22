# Agent loop spec delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session, append the user message to its history, recall memory exactly once with the user input as the query and a default limit of three records, and build the backend prompt from the effective agent system prompt, one system message when memory records are returned, and session history in order. The effective agent system prompt SHALL be assembled in one place from the session's captured agent instructions. The successful recall event SHALL carry the configured memory implementation's stable author identity of kind `memory`. Recalled records SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with a user input and recall returns records
- **THEN** memory is queried exactly once with that input and a limit of three
- **AND** the prompt begins with the agent system prompt followed by one system message containing the recalled records
- **AND** the prompt then contains the session history ending with the new user message

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session
- **THEN** its prompt contains the user and assistant messages from the first turn before the new user message

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the configured memory implementation returns records or an empty result
- **THEN** the recall event identifies that implementation with kind `memory` and the same opaque id across turns and restarts
- **AND** the recall creates no transcript message or participant

#### Scenario: Agent instructions are empty

- **WHEN** the captured system prompt is empty
- **THEN** the turn omits the agent instruction message and still includes any recalled records and session history in order

## ADDED Requirements

### Requirement: Generation honors the captured backend and model binding

A turn SHALL use the backend and model binding in its session snapshot by default. An override selecting a different backend SHALL use that backend's model selection and leave the snapshot and author identity intact. A captured concrete model that the selected backend cannot serve SHALL fail through the existing backend error path.

#### Scenario: Agent is edited during a session

- **WHEN** the agent's backend, model, or system prompt changes after the session is created
- **THEN** turns without overrides continue to use the captured backend, model binding, and instructions

#### Scenario: A different backend is selected for one turn

- **WHEN** a turn specifies a different backend
- **THEN** the turn uses that backend's model selection while retaining the session's captured instructions and agent identity
- **AND** a later turn without overrides uses the original snapshot
