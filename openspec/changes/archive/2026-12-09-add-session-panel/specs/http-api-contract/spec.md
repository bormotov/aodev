# HTTP API contract

## MODIFIED Requirements

### Requirement: Session operations

The API SHALL expose `createSession` (201 with `Location`; body selects an agent by ID when supported or carries inline configuration), `listSessions` (newest-updated first, filter `agent_id`), `getSession` (summary incl. `active_turn_id` or null), `updateSession` (JSON merge patch; `title` mutable, plus `panel` on implementations advertising `session-panel`) and `deleteSession` (204; `409 session_busy` while a turn runs).

#### Scenario: createSession returns 201 with inline agent config

- **WHEN** `createSession` is invoked with an inline agent configuration
- **THEN** the response is `201` and carries the session

#### Scenario: createSession returns 201 with an agent reference

- **WHEN** `createSession` is invoked with an active Agent ID on an implementation supporting Agent operations
- **THEN** the response is `201` and carries the session and its `Location`

#### Scenario: listSessions is newest-updated first

- **WHEN** `listSessions` is invoked
- **THEN** sessions are ordered newest-updated first

#### Scenario: deleteSession rejects busy session

- **WHEN** `deleteSession` is invoked while a turn runs
- **THEN** the response is `409 session_busy`

## ADDED Requirements

### Requirement: Session panel state in the contract

An implementation advertising `session-panel` SHALL include `panel` in session responses as an object with boolean `open` and nullable `tab`, and SHALL accept the same object in the `updateSession` merge patch. A `tab` SHALL be an opaque identifier. Unknown request fields SHALL remain rejected.

#### Scenario: Read and update panel state

- **WHEN** a client reads a session and then sends a merge patch with `panel`
- **THEN** the response carries the stored `open` and `tab` values and the patch replaces them

#### Scenario: Server without the capability

- **WHEN** a server does not advertise `session-panel`
- **THEN** session responses omit `panel` and a merge patch carrying `panel` is rejected as a validation error
