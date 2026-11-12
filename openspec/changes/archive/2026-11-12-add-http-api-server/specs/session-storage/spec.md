# Spec Delta

## ADDED Requirements

### Requirement: Messages can be listed in ascending order with a cursor
The store SHALL provide message listing for one session in ascending append order, bounded by a limit and resumable from an opaque cursor. A listed message MUST carry a stable identifier, role, content, tool calls, tool call id and creation timestamp. An unknown session MUST raise the store's not-found error.

#### Scenario: Ascending page
- **WHEN** a session's messages are listed
- **THEN** they are returned oldest first
- **AND** the cursor resumes after the last message of the previous page

#### Scenario: Unknown session
- **WHEN** messages are listed for an unknown session
- **THEN** the store raises the not-found error

### Requirement: Message identifiers are durable and returned by append
The store SHALL persist each message's identifier and SHALL return the stored messages, with identifiers, from an append. Reading the session back, whether whole or paginated, MUST return the same identifiers that were written, so a caller can report the id of a message it just appended.

#### Scenario: Append returns the stored id
- **WHEN** a message is appended
- **THEN** the append reports the stored identifier
- **AND** reading the session returns that same identifier

#### Scenario: Identifiers survive a reopen
- **WHEN** a message is appended, the store is closed and reopened
- **THEN** the message keeps its identifier

### Requirement: Turn records are durable with one active turn per session
The store SHALL persist turn records with id, session id, status, failure fields, backend id, input message id and timestamps. It MUST enforce at most one running turn per session, including across processes, by rejecting a second running turn for the same session.

#### Scenario: Second running turn is rejected
- **WHEN** two writers try to create a running turn for one session
- **THEN** one of them is rejected and only one turn stays running

#### Scenario: Turn survives reopen
- **WHEN** a turn record is written, the store is closed and reopened
- **THEN** the turn can still be fetched with its status and outcome

### Requirement: Running turns can be reconciled as orphaned
The store SHALL find the active turn for a session and SHALL mark every running turn as failed with a supplied reason and finish time, so a process restart can close turns a previous process left running.

#### Scenario: Mark orphans
- **WHEN** the store is asked to mark orphaned turns
- **THEN** every running turn becomes failed with the supplied reason
- **AND** a finished or cancelled turn is unchanged

### Requirement: Schema changes are ordered migrations
Every schema change SHALL be an ordered migration applied at open and tracked by the database's schema version. A database whose version is newer than the code understands MUST be refused, and a partially applied migration MUST NOT be left behind.

#### Scenario: Migration advances the version
- **WHEN** an older database is opened
- **THEN** each pending migration runs in order
- **AND** the recorded schema version ends at the current version

#### Scenario: Failed migration is atomic
- **WHEN** a migration fails
- **THEN** its changes are rolled back and the recorded version is unchanged

### Requirement: One store instance is safe for concurrent tasks
The store contract SHALL be safe when a single instance is used concurrently by many tasks: independent reads and writes MUST NOT corrupt state, and conflicting writes MUST surface as the documented errors rather than interleave silently.

#### Scenario: Concurrent tasks share a store
- **WHEN** many tasks read and append through one store instance
- **THEN** every completed write is stored exactly once
- **AND** a conflicting write reports the documented conflict error
