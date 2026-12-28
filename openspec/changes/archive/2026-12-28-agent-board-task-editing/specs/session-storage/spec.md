## ADDED Requirements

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
