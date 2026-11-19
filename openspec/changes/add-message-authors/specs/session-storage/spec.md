# Spec Delta

## ADDED Requirements

### Requirement: Message authors are durable

Both session stores SHALL preserve each message's author identity along with its role, ordered content, and call linkage across append and reads.

#### Scenario: Authored message round trip

- **WHEN** authored messages are appended and then read through the session or a message page
- **THEN** each message retains its author
- **AND** the persistent store returns the same identities after reopening

### Requirement: Existing message authors are backfilled once

Before backfilling authors in an existing SQLite file, the store SHALL create and verify a consistent, versioned backup. The migration SHALL atomically assign authors without changing message ids, roles, timestamps, order, content, or tool-call linkage in the typed history.

#### Scenario: Legacy user and assistant messages

- **WHEN** typed history is upgraded
- **THEN** user messages identify the implicit local human
- **AND** assistant messages identify the session's stored agent when that identity is available

#### Scenario: Linked historical tool result

- **WHEN** a historical result has an identifiable preceding call in the same session
- **THEN** its author identifies the tool named in the call under the built-in source

#### Scenario: Historical author cannot be recovered

- **WHEN** legacy history lacks the agent identity or a recoverable matching tool call
- **THEN** the message retains its data and carries a stable identity indicating that its original author is unknown

#### Scenario: Backup or backfill fails

- **WHEN** the backup cannot be created or verified, or the author migration fails partway through
- **THEN** opening fails with the original schema version and history intact
- **AND** any existing backup is preserved
