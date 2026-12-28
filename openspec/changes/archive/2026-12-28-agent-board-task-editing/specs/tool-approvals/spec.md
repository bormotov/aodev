## ADDED Requirements

### Requirement: Exact one-use board review

Every valid project_board_update call SHALL require a fresh authenticated decision from the intended user for that exact call and server-prepared edit. The runtime SHALL prohibit both lookup and creation of reusable approvals for this tool. A proposal SHALL bind the session, participant, turn, call, canonical tool, workspace, project, card, revision and exact proposed values. No other actor or input channel SHALL authorize it.

#### Scenario: Prior consent has no effect

- **WHEN** an agent submits a proposal after a positive chat message, an ask_user answer, an earlier approved edit or an existing reusable grant
- **THEN** the tool waits without writing until the user explicitly accepts this preview
- **AND** a request for session-wide approval cannot release it

#### Scenario: Fail closed

- **WHEN** preview preparation, approval persistence or the approval handler is unavailable, or a caller attempts direct unapproved execution
- **THEN** no card write occurs and the caller receives a failure

#### Scenario: Deny or interrupt

- **WHEN** a user rejects an edit or the turn is cancelled, fails or is interrupted by restart before commit
- **THEN** the request closes without mutation, a late acceptance cannot run it and the rejected or interrupted outcome remains distinguishable

### Requirement: Approval binds the displayed comparison

The server SHALL construct a read-only unified diff from authoritative current values and validated replacements, limited to changed fields. It SHALL persist the complete proposal before notifying the client. Acceptance SHALL commit only that proposal if access, eligibility, request and card revision still match. No automatic merge or retry with a fresh revision is permitted.

#### Scenario: Concurrent proposals

- **WHEN** two requests in separate chats or from distinct group participants target the same revision, even on disjoint fields
- **THEN** at most one applies and all remaining pending proposals for the prior revision close as stale
- **AND** waiting callers receive a conflict and any new attempt requires a new review

#### Scenario: Reconnect and answer twice

- **WHEN** a user reloads, accepts the recovered comparison and retries the identical decision
- **THEN** the same outcome is returned with one tool result and one mutation
- **AND** a conflicting decision fails without changing the outcome
