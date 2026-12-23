# Spec Delta

## ADDED Requirements

### Requirement: Durable membership and attribution
Both session stores SHALL commit the pair, agent reference and ordered role selection atomically with creation. Only the agent participant SHALL own selected role references. Stores SHALL preserve attribution with messages and retained events for their existing lifetimes and reject invalid local references.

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
