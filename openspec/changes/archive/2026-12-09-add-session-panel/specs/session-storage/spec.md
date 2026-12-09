# Session storage

## ADDED Requirements

### Requirement: Session panel state is durable

Both stores SHALL preserve each session's panel state as a boolean open flag and a nullable tab identifier. A session without stored panel state SHALL read as closed with no tab. Setting panel state on an unknown session SHALL raise SessionNotFound, and the state SHALL survive close and reopen.

#### Scenario: Default and updated state

- **WHEN** a session is created, read, updated with panel state, closed and reopened
- **THEN** it first reads as closed with no tab and later returns the stored open flag and tab

#### Scenario: Unknown session

- **WHEN** panel state is set on an id the store does not know
- **THEN** the store raises SessionNotFound

### Requirement: Board change events are durable

Both stores SHALL record one board change event for the board's project in the same transaction as every successful board mutation, and SHALL record none for a rejected mutation. Events SHALL take their sequence from the shared session event sequence. A session's feed SHALL include the board events of its project and none from other projects.

#### Scenario: Mutation and event commit together

- **WHEN** a board card is created, taken or finished, a column is renamed, or the board is enabled or disabled
- **THEN** the store holds the mutation and one event for that project

#### Scenario: Reading a session feed

- **WHEN** a session's feed is read after board changes in its project and in another project
- **THEN** it contains the events of its own project in sequence order and none of the other project's

#### Scenario: Rejected mutation

- **WHEN** a board mutation is rejected
- **THEN** the store holds no event for it
