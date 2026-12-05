# Spec Delta

## ADDED Requirements

### Requirement: Session history retains system command outcomes

The session store SHALL persist system-action outcome events with stable event identity and session-local order. The harness SHALL be able to read them after a session is reopened. Events SHALL be accessible only to callers authorized to read the corresponding session and SHALL be removed with that session.

#### Scenario: Read command history after reopen

- **WHEN** a session runs two system actions and the store is reopened
- **THEN** both outcome events can be read in committed order with their original identities
- **AND** existing message reads return the same transcript shape and message IDs

### Requirement: A compaction boundary commits with its success event

The store SHALL atomically publish the compact summary, its committed message boundary, and its success event. Compaction and ordinary turn admission SHALL coordinate through session concurrency checks, including across processes. The boundary SHALL advance only for a completed compaction.

#### Scenario: A conflicting turn reserves the session

- **WHEN** an ordinary turn starts or has a durable continuation before compaction reserves the session
- **THEN** compaction does not publish a summary for that session
- **AND** the existing turn keeps its reservation

#### Scenario: A compaction commit is interrupted

- **WHEN** publication fails after the memory write
- **THEN** no success event or new boundary is visible
- **AND** a retry can reuse the completed memory write and publish a single consistent result

#### Scenario: Existing sessions have full active history

- **WHEN** a pre-existing session is reopened after upgrade
- **THEN** its stored messages and IDs are preserved
- **AND** it uses the full transcript until its first successful compaction
