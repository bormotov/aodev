# Spec Delta

## MODIFIED Requirements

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

### Requirement: Running turns can be reconciled as orphaned

The store SHALL find the active turn for a session and SHALL mark every running turn without a durable user-input continuation as failed with a supplied reason and finish time, so a process restart can close interrupted execution. It SHALL preserve durably suspended single-agent turns, including those with an accepted answer still awaiting resumption.

#### Scenario: Mark orphans

- **WHEN** the store is asked to mark orphaned turns
- **THEN** every interrupted running turn without a durable user-input continuation becomes failed with the supplied reason
- **AND** a finished or cancelled turn is unchanged

#### Scenario: Accepted answer survives interruption before resumption

- **WHEN** the store reopens a single-agent session after the answer commits and before execution takes over
- **THEN** the original turn remains eligible to resume using the committed result
- **AND** reading history returns only one result for that request

#### Scenario: Recover a group
- **WHEN** startup reconciles a group with a suspended turn, a committed answer awaiting resumption or an interrupted generation
- **THEN** the store records the interrupted turn as failed, cancels queued turns and releases all reservations without losing committed answers or the remembered selection

## ADDED Requirements

### Requirement: Atomic recipient selection
Both stores SHALL commit the accepted recipient IDs in participant order with the single input and first turn. Reads SHALL preserve the last selection separately from remaining work. A failed admission MUST NOT change either.

#### Scenario: Race to send
- **WHEN** two submissions with different recipients compete for an idle group
- **THEN** only the winner's input, first turn and selection are stored and only its remaining recipients wait

#### Scenario: Upgrade a single-agent session
- **WHEN** an existing session reopens after upgrade
- **THEN** its original memberships, roles, context and history remain intact with its agent as sole default recipient and no waiting work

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
