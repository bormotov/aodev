# session-storage Specification

## Purpose

Durable, single-host session storage that lets conversations outlive the process and be listed,
resumed, inspected, renamed, deleted and exported, while keeping store details opaque to the rest of
the system.

## Requirements

### Requirement: Create stores an immutable agent snapshot

A session SHALL reference a stored agent by opaque ID and SHALL NOT store a copy of the agent configuration or attached Skill values. Resolving an active agent and storing its reference SHALL be atomic. A session read SHALL resolve the current configuration of its referenced agent.

#### Scenario: Create returns a session with its agent reference

- **WHEN** a store creates a session from an active agent and a title
- **THEN** the returned session carries the agent ID and stored title
- **AND** the session does not carry a separately stored agent configuration

#### Scenario: Continued session resolves current settings

- **WHEN** a session is continued after its agent or an attached Skill is edited
- **THEN** the session resolves the agent's current settings and current attached Skill values

#### Scenario: A running turn retains its resolved settings

- **WHEN** an agent or attached Skill is edited after a turn has started
- **THEN** that running turn continues using the configuration it resolved at start
- **AND** a later turn resolves the edited configuration

#### Scenario: Archived agent remains usable by existing sessions

- **WHEN** an agent referenced by a session is archived
- **THEN** the existing session can still resolve the archived agent's current configuration
- **AND** the archived agent remains unavailable for new sessions

### Requirement: Inline session creation resolves to a persisted agent

Existing CLI and HTTP creation paths SHALL resolve to a persisted agent and store its reference separately from any session role IDs. They SHALL preserve request validation and title behavior, and SHALL NOT create per-session configuration overrides.

#### Scenario: Inline configuration is persisted as agent configuration

- **WHEN** a caller creates a session through the supported inline compatibility path
- **THEN** the supplied configuration is resolved to a persisted agent before the session is stored
- **AND** the session stores the agent reference and any requested session role IDs without copying configuration

#### Scenario: New session references an active agent

- **WHEN** a caller creates a session from an agent ID
- **THEN** the session references that active agent and later resolves its current configuration

#### Scenario: The implicit agent has been archived

- **WHEN** a caller creates a session inline after the implicit agent is archived
- **THEN** creation uses a persisted active successor with the requested agent settings
- **AND** the archived agent and its existing session references are preserved

### Requirement: Existing sessions acquire durable agent references

Migration SHALL create or reconcile agent records and session references transactionally while retaining recoverable agent IDs, session metadata, messages, turns and authorship. Session configuration copies SHALL be removed after reconciliation so each session resolves its referenced agent as the single source of truth. Migration SHALL use the existing verified versioned backup policy.

#### Scenario: Migrate historical snapshots

- **WHEN** a database contains sessions with recoverable agent configuration
- **THEN** migration preserves or creates the matching durable agent record and references it from each session
- **AND** removes the copied session configuration after reconciliation
- **AND** preserves session history, metadata, turn records and message authors

#### Scenario: Historical sessions share an agent ID but differ in settings

- **WHEN** sessions with the same legacy agent ID contain different configuration copies
- **THEN** migration reconciles them to one durable agent record using the established recovery rule
- **AND** every session references that same agent and keeps its history and reported agent ID

#### Scenario: Legacy data has no known model or agent

- **WHEN** an older session has no recorded model or recoverable agent identity
- **THEN** migration retains backend-default model behavior and supplies an internal reference where needed
- **AND** unknown historical authors remain unknown

#### Scenario: Upgrade fails

- **WHEN** backup verification or the agent migration fails
- **THEN** opening fails with the pre-upgrade schema version and data intact
- **AND** any existing backup is preserved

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
A session and all of its messages can be deleted. A session with descendants SHALL require explicit recursive confirmation for the current subtree. Deletion SHALL respect existing busy and access checks across the subtree, commit atomically and preserve sessions outside it.

#### Scenario: Delete removes the session
- **WHEN** a session is deleted
- **THEN** retrieving it raises SessionNotFound and its messages are gone

#### Scenario: Delete of unknown session raises SessionNotFound
- **WHEN** an unknown session is deleted
- **THEN** the store raises SessionNotFound

#### Scenario: Confirm only a complete eligible subtree
- **WHEN** an authorized user requests deletion of a session with descendants
- **THEN** a nonrecursive attempt preserves all sessions, and the UI requests confirmation before deleting the subtree
- **AND** declining leaves the entire tree intact

#### Scenario: Membership changes before confirmation
- **WHEN** another child is created after the confirmation prompt or a member becomes busy
- **THEN** deletion is refused without partial changes and a refreshed check is required

#### Scenario: Confirm eligible subtree
- **WHEN** the user confirms recursive deletion of an eligible subtree
- **THEN** the root and every descendant and their session-owned data are removed together, while ancestors and siblings remain readable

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

The store SHALL persist turn records with id, session id, status, failure fields, backend id, input message id and timestamps. It MUST enforce at most one active turn per session, including across processes, by rejecting a second active turn. A running turn or a turn with a durable user-input continuation reserves the session.

#### Scenario: Second running turn is rejected

- **WHEN** two writers try to create a running turn for one session
- **THEN** one of them is rejected and only one turn stays running

#### Scenario: Turn survives reopen

- **WHEN** a turn record is written, the store is closed and reopened
- **THEN** the turn can still be fetched with its status and outcome

#### Scenario: A pending request reserves its session after reopen

- **WHEN** a writer attempts to start a turn in a reopened session that has an unresolved request
- **THEN** the store rejects the new turn and retains the existing turn as active

### Requirement: Running turns can be reconciled as orphaned

The store SHALL find the active turn for a session and SHALL mark every running turn without a durable user-input continuation as failed with a supplied reason and finish time, so a process restart can close interrupted execution. It SHALL preserve durably suspended single-agent turns, including those with an accepted answer still awaiting resumption.

#### Scenario: Mark orphans

- **WHEN** the store is asked to mark orphaned turns
- **THEN** every interrupted running turn without a durable user-input continuation becomes failed with the supplied reason
- **AND** a finished or cancelled turn is unchanged

#### Scenario: Accepted answer survives interruption before resumption

- **WHEN** the store reopens after the answer commits and before execution takes over
- **THEN** the original turn remains eligible to resume using the committed result
- **AND** reading history returns only one result for that request

#### Scenario: Recover a group
- **WHEN** startup reconciles a group with a suspended turn, a committed answer awaiting resumption or an interrupted generation
- **THEN** the store records the interrupted turn as failed, cancels queued turns and releases all reservations without losing committed answers or the remembered selection

### Requirement: Atomic recipient selection
Both stores SHALL snapshot ordered participant names and initial active role labels when a group roster is established or upgraded. Both stores SHALL commit the accepted recipient IDs in participant order with the single input and first turn. Both stores SHALL retain each message's effective recipients independently of remaining work and the remembered selection. A mention override MUST leave the remembered selection unchanged. A failed admission MUST NOT change either.

#### Scenario: Race to send
- **WHEN** two submissions with different recipients compete for an idle group
- **THEN** only the winner's input, first turn and selection are stored and only its remaining recipients wait

#### Scenario: Upgrade a single-agent session
- **WHEN** an existing session reopens after upgrade
- **THEN** its original memberships, roles, context and history remain intact with its agent as sole default recipient and no waiting work

#### Scenario: Restart with queued mentions
- **WHEN** A was remembered, a mention targeted B and C and the server restarts while C waits
- **THEN** the input still addresses B and C, C is cancelled and A remains the default

### Requirement: Durable group cancellation
Both stores SHALL persist the current cancellation, any partial visible answer marked cancelled, closure of outstanding approvals and all queued cancellations as one consistent Stop all outcome. Repeated requests MUST NOT duplicate output or cancel subsequent work.

#### Scenario: Reopen after Stop all
- **WHEN** a stopped chat is reopened after the cancellation request was retried
- **THEN** each cancelled participant has one outcome, the partial answer appears at most once and no cancelled work can start

### Requirement: Durable system input delivery
The session store SHALL persist system-originated input by opaque delivery identity and receipt order. Duplicate delivery identities SHALL return the existing outcome without scheduling a second turn. Pending deliveries SHALL remain pending across restart and SHALL be consumable only after any group queue for that session is reconciled or completed.

#### Scenario: Retry and restart
- **WHEN** a system input delivery is retried and the process restarts before it is consumed
- **THEN** one pending delivery remains and it is processed once after restart in receipt order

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

### Requirement: Typed message data is durable
Both stores SHALL preserve ordered content parts and optional assistant generation metadata. An unrecognized stored part SHALL round-trip unchanged, including its type and data, and MUST NOT be sent to a backend.

#### Scenario: Unknown part survives
- **WHEN** an unknown part is read and written again
- **THEN** its JSON object is preserved unchanged

### Requirement: Rebuilding a message table requires a backup
Before migrating an existing file database by rebuilding the messages table, the store SHALL create a consistent backup next to it named `<name>.bak-<old version>`. If backup cannot be created and verified, migration MUST NOT start. Migration SHALL atomically convert each content string into a text part and retain ids, ordering, timestamps and role-compatible data.

#### Scenario: Backup failure
- **WHEN** the pre-migration backup fails
- **THEN** opening fails and the original database remains unchanged

#### Scenario: Existing database migration
- **WHEN** a previous-version database is migrated
- **THEN** all messages remain readable with one equivalent text part
- **AND** a restorable backup contains the pre-migration database

#### Scenario: Legacy rows violate new role invariants
- **WHEN** a legacy row contains fields incompatible with its role
- **THEN** migration discards the incompatible fields and reports counts without message content
- **AND** stored system messages, unknown roles and tool messages lacking a call id become user messages retaining their text, ids, timestamps and order
- **AND** the pre-migration backup preserves the original rows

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

### Requirement: Session reads resolve the current agent record

Every session read SHALL resolve the current referenced agent configuration and attached Skills from durable agent and Skill records. Agent edits SHALL be visible to existing sessions without rewriting their message history.

#### Scenario: Agent changes appear in a session read

- **WHEN** a session is read after its agent's settings or attachments change
- **THEN** the returned session reflects the current agent and Skill values

#### Scenario: Missing referenced agent

- **WHEN** a session references an agent record that cannot be resolved
- **THEN** the session retains its stored reference and reports configuration as unavailable

### Requirement: User-input transitions are atomic

The store SHALL atomically persist a request and its continuation, and expose it only with the corresponding assistant call in history. Accepting an answer SHALL atomically append its linked tool result and make the continuation ready. Acceptance, resumption claims, and cancellation SHALL use guarded transitions that prevent competing writers from accepting multiple answers or resuming the same continuation twice.

#### Scenario: Competing answers

- **WHEN** two valid submissions compete for the same pending request
- **THEN** only one becomes the accepted answer and only one tool result is recorded

#### Scenario: Cancellation races with an answer

- **WHEN** cancellation and answer submission contend for the pending request
- **THEN** the recorded transitions follow commit order
- **AND** an answer cannot commit after cancellation or revive a terminal turn

### Requirement: User-input resolution remains identifiable

The store SHALL distinguish an unknown request from a previously resolved request in the same session, including after restart. An answer or dismissal SHALL atomically record resolution, append the linked tool result and make the continuation ready. Cancellation SHALL invalidate pending input atomically with the turn transition. The store SHALL retain sufficient resolution identity while the session exists.

#### Scenario: A retry follows resumption and restart

- **WHEN** the accepted result has been handed back to the turn and the service restarts
- **THEN** a retry for that request remains distinguishable from an unknown request
- **AND** the retry cannot append another tool result

#### Scenario: Answer, dismissal and cancellation compete

- **WHEN** resolution attempts contend for the same pending request
- **THEN** at most one answer or dismissal commits a continuation result
- **AND** a terminal turn cannot be revived
- **AND** a stale request cannot act on a subsequent wait in the same turn

### Requirement: Interrupted assistant messages retain their interruption metadata

Both session stores SHALL round-trip the interrupted assistant message's ordered content and structured generation interruption. Existing messages SHALL remain readable with their original metadata.

#### Scenario: Interrupted output survives SQLite reopen
- **WHEN** a session with an interrupted assistant message is read after the SQLite store is closed and reopened
- **THEN** the original message ID, author, partial text and reasoning, interruption kind, triggering part, sample, and any originating turn ID are returned

### Requirement: Repetition finalization stores the HTTP turn and message atomically

For an HTTP turn stopped by repetition, both stores SHALL commit the single interrupted assistant message and the failed turn transition as one guarded operation. The operation SHALL require an active turn in the same session and the expected message position.

#### Scenario: Competing finalization or stale message position
- **WHEN** the turn is already terminal or the expected message position is stale
- **THEN** the operation does not append an interrupted message or overwrite the turn outcome

#### Scenario: A finalization write fails
- **WHEN** interruption finalization cannot complete both writes
- **THEN** neither write is committed

#### Scenario: Successful finalization is observed once
- **WHEN** repetition finalization commits and the same request is retried
- **THEN** the session has exactly one new interrupted assistant message and one failed turn outcome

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

### Requirement: OpenSpec opt-in is durable

Both stores SHALL preserve each project's OpenSpec opt-in flag with a disabled default for new and upgraded projects, and SHALL keep it across close and reopen. Setting the flag on an unknown project SHALL raise ProjectNotFound.

#### Scenario: Default and updated flag

- **WHEN** a project is created, read, enabled, closed and reopened
- **THEN** it first reads as disabled and later returns the stored enabled flag

#### Scenario: Unknown project

- **WHEN** the flag is set on a project id the store does not know
- **THEN** the store raises ProjectNotFound

### Requirement: Durable backend failure placement
The store SHALL atomically associate every newly committed failed turn with reason `backend_error` with its position after the last visible message at failure time. It MUST enumerate one entry per such turn in stable completion order, independently of stream retention. History entries SHALL remain outside message counts, model input, compaction and memory saves.

#### Scenario: Failure after a tool result
- **WHEN** a backend fails after a visible tool result and a later turn succeeds
- **THEN** reopening the store places the failure after that result and before the later input, with no synthetic message

#### Scenario: Failed commit
- **WHEN** the terminal transition rolls back or loses a race to cancellation
- **THEN** no backend failure entry appears

#### Scenario: Upgrade existing sessions
- **WHEN** an older failed backend turn lacks recorded placement
- **THEN** its owning session exposes it once using the visible input as fallback or unknown placement if unavailable, preserving all original messages

#### Scenario: Branch boundary
- **WHEN** a branch inherits a prefix containing a newly recorded failure and the parent later fails again
- **THEN** only the first failure is inherited, subject to the same access checks as the prefix

#### Scenario: Session removal
- **WHEN** session deletion succeeds
- **THEN** its owned failure records are removed with its turns

### Requirement: OpenSpec change events are durable

Both stores SHALL record OpenSpec change events for a project in the shared session event sequence. A session's feed SHALL include the OpenSpec events of its project and none from other projects.

#### Scenario: Reading a session feed

- **WHEN** a session's feed is read after OpenSpec events in its project and in another project
- **THEN** it contains the events of its own project in sequence order and none of the other project's

### Requirement: Store immutable session role references
Both session stores SHALL validate active session roles and commit their ordered, distinct IDs atomically with the session and its agent reference. They MUST NOT copy role contents or global membership. Existing sessions SHALL acquire an empty selection under the verified backup and transactional migration policy.

#### Scenario: Reopen a chat
- **WHEN** a session is reopened after a rename and a server restart
- **THEN** it retains the same session role IDs in first occurrence order and resolves current role contents

#### Scenario: Upgrade an existing database
- **WHEN** a database without session roles is upgraded
- **THEN** all prior sessions have empty session role lists and unchanged agent references, metadata and history

#### Scenario: Concurrent archive
- **WHEN** a selected role becomes archived before creation validates and commits under the store's write lock
- **THEN** creation fails without storing a session or partial assignment

### Requirement: Durable membership and attribution
Both session stores SHALL commit ordered memberships, group display names, agent references and individual ordered role selections atomically with creation. Each role selection SHALL belong only to its designated agent participant. Stores SHALL preserve attribution with messages and retained events for their existing lifetimes and reject invalid local references.

#### Scenario: Failed creation
- **WHEN** a role fails validation or a branch submission fails before commit
- **THEN** no new session, membership or assignment survives

#### Scenario: Reopen and replay
- **WHEN** committed messages and durable events are read after restart
- **THEN** their participant references or absence match the original records and the same membership IDs resolve

#### Scenario: Invalid attribution
- **WHEN** a write names a participant outside the target session
- **THEN** the write fails without a partial append

### Requirement: Upgrade existing sessions and history
After verifying a consistent versioned backup, migration SHALL atomically create both participants per existing session, move all ordered role references to the agent participant and backfill messages and retained events only where responsibility is unambiguous. Migration SHALL preserve existing metadata, authors, content, ordering, identifiers, boundaries and call linkage.

#### Scenario: Existing roles and history
- **WHEN** a session has active and unavailable role IDs, confirmed local input, a matching assistant call and a uniquely linked tool result
- **THEN** the agent participant retains all selected IDs in order and owns the call and result
- **AND** the local input identifies the user participant and reopening repeats no migration

#### Scenario: Insufficient evidence
- **WHEN** history includes unknown authors, ambiguous tool links, automated notices or delegated input
- **THEN** those entries retain their original data without participant attribution

#### Scenario: Failure during upgrade
- **WHEN** backup verification or any migration step fails
- **THEN** opening fails with the original schema version and data intact and existing backups preserved

### Requirement: Compatible ownership migration
Upgrade SHALL transactionally assign existing agent context values to the session's agent membership under the verified backup policy. It MUST preserve existing turns, continuations, attribution, message IDs, ordering and interruption metadata without synthesizing runs or inferring missing links.

#### Scenario: Mixed legacy history
- **WHEN** a compacted chat containing recorded HTTP turns and unlinked CLI history is upgraded and reopened twice
- **THEN** the agent owns the original checkpoint, existing turns remain readable and unlinked messages still participate in generation without new turn IDs

### Requirement: Store parity for execution state
Session stores SHALL retain participant state according to its lifetime, execution snapshots and optional message links. Admission SHALL commit a new input and its turn together where input is appended. Stored execution metadata SHALL survive terminal updates.

#### Scenario: Competing admissions
- **WHEN** two writers submit input to the same idle session concurrently
- **THEN** exactly one input and its corresponding turn commit and the losing attempt leaves no message

#### Scenario: Reopen after interruption
- **WHEN** a repetition failure commits with its partial message and the store reopens
- **THEN** the turn retains its snapshot and both the message link and interruption reference identify that failed turn

### Requirement: Atomic versioned board edits

Both stores SHALL assign a durable revision to each card and advance it on every effective title, description, type, take or finish change through any writer. Approval resolution, access and revision checks, applying the immutable patch, recording one board.updated event and invalidating competing reviews SHALL form one atomic write. Waiting for the user SHALL hold no write lock.

#### Scenario: Concurrent writers

- **WHEN** a direct type edit, take, finish or approved proposal changes a reviewed card
- **THEN** pending proposals on that revision become stale even if values later revert
- **AND** unrelated cards and their pending reviews remain independent

#### Scenario: Atomic failure

- **WHEN** the transaction fails before commit
- **THEN** no partial patch, successful resolution or board event survives
- **AND** recovery cannot apply the call without its valid decision

### Requirement: Preserve original creation and review records

Both stores SHALL retain original creation title, nullable description and effective type for idempotency separately from current fields. Session review records SHALL preserve immutable before and after values, reason, comparison, call bindings and decision under existing session access and retention rules. Legacy cards SHALL start with their stored title and description and original creation type.

#### Scenario: Retry after edit

- **WHEN** the original add call is retried with its original inputs after an approved edit
- **THEN** it returns the same card with current values and creates no new record or event
- **AND** reusing that creation ID with changed creation inputs still conflicts

#### Scenario: Upgrade and reopen

- **WHEN** an existing database is upgraded and reopened
- **THEN** cards, runs, sessions, results and ordinary approvals remain usable without fabricated edit reviews
- **AND** later completed edits retain their comparison and outcome on reopen with no second execution

### Requirement: Stable identities across projects

Both stores SHALL enforce globally unique canonical task, project and session IDs within each resource kind across the deployment, independent of workspace or current membership. New links SHALL retain the owning project and canonical endpoints. Origin events SHALL have globally unique IDs and retain optional message references with their source session. No identity collision SHALL silently overwrite or redirect a link.

#### Scenario: Colliding IDs

- **WHEN** a generator repeats an ID in another project
- **THEN** the store allocates a fresh ID or rejects before mutation, preserving both existing resources and their links

#### Scenario: Upgrade scoped card IDs

- **WHEN** two legacy projects have the same local card ID
- **THEN** they acquire distinct global identities and old project-qualified links continue resolving the original cards
- **AND** dependent references and histories stay with their original project and an ambiguous legacy address never guesses its target

### Requirement: Durable links and origin events

Both stores SHALL keep a unique association per task and session and one event per accepted operation. Legacy launches SHALL backfill run events with original timestamps and available input message IDs. Missing messages SHALL leave a null reference. No unverified creation or take history SHALL be inferred.

#### Scenario: Upgrade and reopen

- **WHEN** a populated store with moved, active and deleted launch sessions is upgraded and reopened
- **THEN** links retain their original owners and timestamps, missing sessions stay unavailable, and runs, results and chat titles are unchanged
- **AND** reopening adds no duplicate events

#### Scenario: Delete a linked session

- **WHEN** the session is deleted
- **THEN** retained board history reports it as unavailable without live session metadata and cannot reconnect it to a future unrelated session

### Requirement: Atomic task association

The originating operation, association, provenance and eligible first title SHALL commit together. Take into chat SHALL include the accepted user message, turn admission and any required workflow transition in this boundary. Duplicate retries SHALL reproduce the original acceptance without another action. The same rules SHALL apply in memory and after SQLite reopen.

#### Scenario: Admission failure

- **WHEN** turn admission rejects a busy chat, project mismatch or invalid recipients, or persistence fails before commit
- **THEN** no partial title, link, event, message, turn or card change remains

#### Scenario: Concurrent take

- **WHEN** another actor takes the card first
- **THEN** the second operation cannot replace the first taker and an accepted submission on a task-result-history board registers its own worker while retaining In progress
- **AND** a successful workflow transition invalidates stale pending edit proposals through normal card revision handling

### Requirement: Card-owned result records

Stores supporting board results SHALL use one immutable record model for Ideas, Review and Debate. Each result SHALL have a stable result ID, owning project and card, creation time and kind. The model SHALL distinguish optional author, textual summary and structured document from optional launch provenance. A scenario publication SHALL require a document and its original launch and session references.

#### Scenario: Distinct scenarios on one card

- **WHEN** different launches on a card publish Ideas, Review and Debate results and the card is subsequently edited
- **THEN** each result retains its own identity, time, original kind, provenance and complete document
- **AND** the current card type and taker never replace historical kind or authorship

#### Scenario: Scope and lifecycle

- **WHEN** the originating chat moves to another project or is deleted
- **THEN** its published document remains available to authorized readers in the original project and the original run still references it
- **AND** disabling the board suspends access, re-enabling restores it and deleting its project removes its results

### Requirement: Atomic scenario result publication

A successful publication SHALL commit exactly one result for the project, card and launch together with the existing scenario completion effects. Late, duplicate, failed or cancelled publication SHALL leave no extra document, completion or duplicate board event. A committed failure or cancellation on a history-enabled board SHALL record one textual outcome separately from document publication. Readers SHALL never observe a partially published result.

#### Scenario: Stop competes with publication

- **WHEN** cancellation and final publication race
- **THEN** either the completed scenario exposes its single immutable document or cancellation wins and exposes none
- **AND** a late publisher cannot overwrite a committed document or revive an interrupted run

#### Scenario: Failure after result insertion

- **WHEN** the store fails before committing the associated scenario state
- **THEN** no inserted result, completion status or event from that transaction survives
- **AND** reopening preserves the existing scenario interruption and recovery rules

### Requirement: Lossless board result upgrades

Upgrading a populated store SHALL retain every result and its established project, canonical card, launch and historical session references. Existing document contents, result IDs, timestamps, list ordering, optional field presence and captured input snapshots SHALL survive. Storage SHALL treat a missing legacy kind as Ideas internally without inventing an author, summary or new public field.

#### Scenario: Legacy and current documents coexist

- **WHEN** an upgraded store contains an untagged Ideas document and tagged Review and Debate documents
- **THEN** listing and fetching them produce the same data and field presence as before upgrade, including ordering by descending creation time and descending result ID on ties
- **AND** reopening makes no further changes

#### Scenario: Historical card identifier

- **WHEN** an earlier upgrade remapped a colliding card ID while retaining the original ID inside an immutable document
- **THEN** access and run lookup follow the canonical owner and the stored document remains unchanged

#### Scenario: Reuse across tasks

- **WHEN** a saved result is selected as input to a later launch on another card in the same enabled project
- **THEN** the launch receives the same separate snapshot as before and previously captured inputs remain unchanged
- **AND** missing, incomplete, disabled or foreign results cannot be attached

### Requirement: Atomic active worker lifecycle

Each accepted start SHALL atomically add a worker, capture prior context, update the card and persist applicable launch, turn, association and replay data. Each terminal write SHALL atomically append its result, remove only the targeted worker, evaluate the remaining list and update the card. Each operation SHALL advance the card revision, invalidate stale edit reviews and emit one board.updated event. Rejections and replays SHALL emit none.

#### Scenario: Two finishes race

- **WHEN** distinct workers finish concurrently
- **THEN** both results survive in stable commit order and the final column follows the last committed outcome and remaining workers
- **AND** an interrupted transaction leaves no partial summary, removed worker, revision or event

#### Scenario: Duplicate finish and restart

- **WHEN** two callers target one worker and the accepted request is retried after reopen
- **THEN** only one result is stored, the matching retry returns its original receipt and the other caller receives a conflict
- **AND** workers added since the first finish remain active

### Requirement: Preserve prior results and work context

An upgrade SHALL preserve existing document identities, timestamps, ownership, availability, snapshots, session links and historical takers. It SHALL NOT invent summaries or reconstruct workers from historical taker or chat links alone. Outstanding work SHALL survive reload. Reopening a task SHALL retain its complete result history.

#### Scenario: Previously taken work

- **WHEN** an old In progress card has no provable active work
- **THEN** it remains In progress with an empty worker list and may be taken again
- **AND** cards with existing Done or Backlog state retain their columns unless live work is established

#### Scenario: Mixed result types

- **WHEN** a card has old scenario documents, successful summaries and failed or cancelled results
- **THEN** all remain ordered and independently readable after a restart, even after the originating session is moved or deleted
- **AND** only eligible published documents appear in existing document pickers and launch result references
