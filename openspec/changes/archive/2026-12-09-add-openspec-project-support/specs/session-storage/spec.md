# Session storage

## ADDED Requirements

### Requirement: OpenSpec opt-in is durable

Both stores SHALL preserve each project's OpenSpec opt-in flag with a disabled default for new and upgraded projects, and SHALL keep it across close and reopen. Setting the flag on an unknown project SHALL raise ProjectNotFound.

#### Scenario: Default and updated flag

- **WHEN** a project is created, read, enabled, closed and reopened
- **THEN** it first reads as disabled and later returns the stored enabled flag

#### Scenario: Unknown project

- **WHEN** the flag is set on a project id the store does not know
- **THEN** the store raises ProjectNotFound

### Requirement: OpenSpec change events are durable

Both stores SHALL record OpenSpec change events for a project in the shared session event sequence. A session's feed SHALL include the OpenSpec events of its project and none from other projects.

#### Scenario: Reading a session feed

- **WHEN** a session's feed is read after OpenSpec events in its project and in another project
- **THEN** it contains the events of its own project in sequence order and none of the other project's
