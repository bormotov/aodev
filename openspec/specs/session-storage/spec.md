# session-storage Specification

## Purpose

Durable, single-host session storage that lets conversations outlive the process and be listed,
resumed, inspected, renamed, deleted and exported, while keeping store details opaque to the rest of
the system.

## Requirements

### Requirement: Create stores an immutable agent snapshot
A session created with an agent configuration keeps that configuration as an immutable snapshot, so
the session can be continued later without the original command-line flags.

#### Scenario: Create returns a session carrying the agent snapshot
- **WHEN** a store creates a session with an agent configuration and a title
- **THEN** the returned session carries the agent id and the stored title

#### Scenario: Continued session uses the stored snapshot
- **WHEN** a session is created and later continued
- **THEN** the continuation runs with the agent configuration captured at creation

### Requirement: Get returns a stored session
A stored session can be retrieved by its opaque id.

#### Scenario: Get returns the created session
- **WHEN** a session is created and then retrieved by id
- **THEN** the retrieved session has the same id and history

#### Scenario: Get of an unknown session raises SessionNotFound
- **WHEN** a session is retrieved by an id the store does not know
- **THEN** the store raises SessionNotFound

### Requirement: Append adds messages in order, atomically
Messages appended to a session are stored in order, and an append either stores every message or
none of them.

#### Scenario: Ordered append
- **WHEN** several messages are appended to one session in separate calls
- **THEN** retrieving the session returns them in append order

#### Scenario: Atomic append
- **WHEN** an append of multiple messages cannot complete
- **THEN** none of the messages from that append are stored

### Requirement: Append rejects stale writes with SessionConflict
When an append carries an expected message count that differs from the stored count, the append is
rejected with SessionConflict so two writers cannot silently interleave messages.

#### Scenario: Matching expected count appends
- **WHEN** an append carries an expected count equal to the stored message count
- **THEN** the messages are stored

#### Scenario: Mismatched expected count raises SessionConflict
- **WHEN** an append carries an expected count that differs from the stored message count
- **THEN** the store raises SessionConflict and stores none of the new messages

#### Scenario: Append to unknown session raises SessionNotFound
- **WHEN** a message is appended to an id the store does not know
- **THEN** the store raises SessionNotFound

### Requirement: List returns sessions newest-updated first with keyset pagination
Sessions are listed newest-updated first, optionally filtered by agent, with an opaque cursor for
keyset pagination. Each summary carries id, agent id, title, created and updated timestamps and
message count.

#### Scenario: List is newest-updated first
- **WHEN** sessions are updated at different times
- **THEN** the list returns them in descending update order

#### Scenario: List filters by agent
- **WHEN** a list request carries an agent id
- **THEN** every returned summary belongs to that agent

#### Scenario: List uses an opaque cursor
- **WHEN** a list result carries a cursor and the next request passes it
- **THEN** the next page starts after the last session of the previous page

#### Scenario: List summary carries session fields
- **WHEN** a session is listed
- **THEN** its summary has id, agent id, title, created and updated timestamps and message count

### Requirement: Title can be set on a session
A session's title can be changed after creation.

#### Scenario: Set title
- **WHEN** a title is set on a session
- **THEN** retrieving the session returns the new title

#### Scenario: Set title on unknown session raises SessionNotFound
- **WHEN** a title is set on an id the store does not know
- **THEN** the store raises SessionNotFound

### Requirement: Delete removes a session and its messages
A session and all of its messages can be deleted.

#### Scenario: Delete removes the session
- **WHEN** a session is deleted
- **THEN** retrieving it raises SessionNotFound and its messages are gone

#### Scenario: Delete of unknown session raises SessionNotFound
- **WHEN** an unknown session is deleted
- **THEN** the store raises SessionNotFound

### Requirement: Id prefix resolution returns a unique full id
A unique id prefix resolves to its full session id; an unknown or ambiguous prefix reports an error.

#### Scenario: Unique prefix resolves
- **WHEN** a prefix matches exactly one session
- **THEN** the store returns that session's full id

#### Scenario: Ambiguous prefix raises AmbiguousSessionId
- **WHEN** a prefix matches more than one session
- **THEN** the store raises AmbiguousSessionId

#### Scenario: Unknown prefix raises SessionNotFound
- **WHEN** a prefix matches no session
- **THEN** the store raises SessionNotFound

### Requirement: Close is idempotent
Closing a store releases its resources and is safe to repeat.

#### Scenario: Close twice
- **WHEN** close is called twice on a store
- **THEN** both calls complete without error

### Requirement: Data survives close and reopen
Stored sessions persist across store close and reopen.

#### Scenario: Data persists across reopen
- **WHEN** a session is created and the store is closed and reopened
- **THEN** the session and its messages are still retrievable

### Requirement: Schema version is enforced at open
A store refuses to open a database whose schema version is newer than the code understands.

#### Scenario: Newer schema is refused
- **WHEN** a store opens a database with a newer schema version
- **THEN** the open fails with StorageError

### Requirement: Concurrent appends conflict instead of interleaving
Two writers appending to the same session see a conflict for one of them rather than interleaved
messages.

#### Scenario: Concurrent appends
- **WHEN** two connections append to the same session at the same time
- **THEN** one append raises SessionConflict instead of interleaving messages

### Requirement: The database file is protected
The database file and its directory are created with restrictive permissions because they hold
conversations in plain text.

#### Scenario: File and directory permissions
- **WHEN** a store creates its database file and directory
- **THEN** the file is mode 0600 and the directory is mode 0700

### Requirement: Message text stays out of logs above DEBUG
Message, prompt and tool-argument text is logged only at DEBUG; INFO and above carry ids, counts,
steps and outcomes.

#### Scenario: No prompt text at INFO
- **WHEN** a turn runs with logging enabled
- **THEN** no message or prompt text appears at INFO or above
