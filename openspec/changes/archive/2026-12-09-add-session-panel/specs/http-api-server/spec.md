# HTTP API server

## MODIFIED Requirements

### Requirement: Session resources reflect stored state and the runner

`createSession` SHALL return `201` with the stored agent snapshot and a `Location` header. `listSessions` SHALL be newest-updated first with limit, cursor and agent filter. `getSession` SHALL carry `active_turn_id` from the turn runner. `updateSession` SHALL apply a merge patch where `title` is mutable and `title: null` clears it, and where `panel` is mutable on implementations advertising `session-panel`. `deleteSession` SHALL return `204`, or `409 session_busy` while a turn runs.

#### Scenario: Create returns 201 and Location

- **WHEN** a session is created with an inline agent configuration
- **THEN** the response is `201` with the session and a `Location` header

#### Scenario: Clear the title

- **WHEN** `updateSession` is sent with `title: null`
- **THEN** the stored title becomes empty

#### Scenario: Store the panel state

- **WHEN** `updateSession` is sent with `panel` on an implementation advertising `session-panel`
- **THEN** the stored session reports the new `open` and `tab` values

#### Scenario: Delete rejects a busy session

- **WHEN** `deleteSession` is invoked while a turn is active
- **THEN** the response is `409 session_busy` with the active turn id

#### Scenario: Get reports the active turn

- **WHEN** `getSession` is invoked while a turn is active
- **THEN** `active_turn_id` is that turn's id
- **AND** it is null when no turn is active
