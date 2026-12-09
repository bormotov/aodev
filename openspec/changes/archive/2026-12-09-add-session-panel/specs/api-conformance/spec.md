# API conformance

## MODIFIED Requirements

### Requirement: Covered behaviour - session CRUD with pagination

The suite SHALL cover session create, list with pagination, get, patch and delete, including panel state in the patch on implementations advertising `session-panel`.

#### Scenario: Session CRUD tested

- **WHEN** session operations are invoked
- **THEN** create returns 201, list is paginated and newest-updated first, get returns the session, patch updates title and, when `session-panel` is advertised, panel state, delete returns 204

## ADDED Requirements

### Requirement: Conformance covers session panel state and board change events

The HTTP-only suite SHALL gate session panel checks on `session-panel` and board event checks on `session-panel` together with `project-kanban-board`. It SHALL validate panel defaults, reads and rejected patches against the contract, and SHALL read `board.updated` from `streamSessionEvents` after board mutations made through HTTP.

#### Scenario: Panel state over HTTP

- **WHEN** the suite creates a session, reads it, patches `panel`, and sends an invalid panel patch
- **THEN** it verifies the closed default, the stored values after the patch, and a validation problem for the invalid patch

#### Scenario: Board change events over HTTP

- **WHEN** the suite opens a session stream for a session in a project with an enabled board and mutates the board through HTTP
- **THEN** it reads one `board.updated` event for that project in event order
- **AND** a session stream of another project receives none
