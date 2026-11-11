# Spec Delta

## MODIFIED Requirements

### Requirement: The in-memory session store keeps sessions for the process lifetime

The stub session store implements the full session store protocol in memory for the lifetime of the
process: it creates sessions carrying an immutable agent snapshot, retrieves them, appends messages
in order with an optional expected count, lists sessions newest-updated first with an opaque cursor,
sets and reads titles, deletes sessions, resolves unique id prefixes, and closes idempotently. It
reports unknown sessions through the dedicated session-not-found error and stale writes through
session conflict. It stays available for tests and for `--ephemeral` runs.

#### Scenario: Round trip

- **WHEN** a session is created and a message is appended
- **THEN** retrieving the session returns the same identifier and the appended message

#### Scenario: Unknown session

- **WHEN** an unknown identifier is retrieved
- **THEN** the store raises the session-not-found error

#### Scenario: Create stores the agent snapshot

- **WHEN** a session is created with an agent configuration
- **THEN** the created session carries that agent configuration as an immutable snapshot

#### Scenario: Append with expected count

- **WHEN** a message is appended with an expected count matching the stored count
- **THEN** the message is stored

#### Scenario: Append with stale expected count

- **WHEN** a message is appended with an expected count that differs from the stored count
- **THEN** the store raises session conflict

#### Scenario: List newest-updated first

- **WHEN** sessions are updated at different times
- **THEN** the list returns them in descending update order

#### Scenario: Set and read title

- **WHEN** a title is set on a session
- **THEN** retrieving the session returns the new title

#### Scenario: Delete removes the session

- **WHEN** a session is deleted
- **THEN** retrieving it raises the session-not-found error

#### Scenario: Unique prefix resolves

- **WHEN** a prefix matches exactly one session
- **THEN** the store returns that session's full id

#### Scenario: Ambiguous prefix

- **WHEN** a prefix matches more than one session
- **THEN** the store raises an ambiguous session id error

#### Scenario: Close is idempotent

- **WHEN** close is called twice on the store
- **THEN** both calls complete without error

## ADDED Requirements

None. The in-memory store now implements the session store protocol described in the
`session-storage` capability; no additional stub-specific behavior is introduced.
