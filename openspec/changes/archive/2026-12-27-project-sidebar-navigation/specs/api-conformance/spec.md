## ADDED Requirements

### Requirement: Exercise negotiated session moves

The HTTP-only suite SHALL branch on advertised `session-project-move` support and validate responses against the contract. Project creation and filtering coverage SHALL still run on servers advertising only `projects`.

#### Scenario: Moves available

- **WHEN** a supporting server receives assignment, reassignment, repeated destination, omission and explicit removal patches
- **THEN** the suite verifies response IDs, subsequent reads, filtered pagination, projectless listing and project deletion eligibility

#### Scenario: Rejection preserves state

- **WHEN** a mixed patch contains a malformed or missing destination, or changes membership during active work
- **THEN** the suite checks the corresponding 400, 404 or 409 Problem and verifies unchanged title and membership by reading the session again

#### Scenario: Legacy strictness

- **WHEN** a server with projects lacks the move capability
- **THEN** both a valid project ID and explicit null on update return 400 validation_error for project_id without applying other fields
