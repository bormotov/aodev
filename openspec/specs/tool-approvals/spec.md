# tool-approvals Specification

## Purpose

Let users reuse a tool approval within one chat and inspect or revoke the permission they granted.

## Requirements

### Requirement: Only the user issues an approval
Only the user SHALL authorize a pending approval request by answering it. “Allow once” SHALL authorize only the pending call. “Allow in this chat” SHALL also create a reusable approval for an eligible tool. Agents MUST NOT create or widen approvals.

#### Scenario: Allow a single call
- **WHEN** the user chooses “Allow once” and the agent requests the same tool again
- **THEN** the first answer creates no reusable approval and the later call requires its own answer

#### Scenario: Agent attempts to widen an approval
- **WHEN** an agent attempts to issue or broaden an approval
- **THEN** the system rejects the attempt and leaves the user's approvals unchanged

### Requirement: Pending approval requests are durable and recoverable
The runtime SHALL persist each approval request, bound to its session, participant, turn, tool call and canonical tool identity, before publishing a request event. The session SHALL expose its pending requests over HTTP. Stream events are notifications; persisted requests are the source of truth. The first authenticated user answer SHALL win. Repeating the same answer SHALL return the original resolution; a conflicting later answer SHALL be rejected. Cancelling or failing a turn SHALL close its pending requests. After server restart, requests belonging to interrupted turns SHALL expire, and late answers MUST NOT execute their calls.

#### Scenario: Recover a request after chat reload
- **WHEN** a user opens or reconnects to a chat with an unanswered request
- **THEN** the pending request listing returns the persisted request

#### Scenario: Repeat the same answer
- **WHEN** the user retries an answer already accepted for a request
- **THEN** the server returns the original resolution without appending another result or executing the call twice

#### Scenario: Conflicting answer loses
- **WHEN** a different answer follows an accepted answer for the same request
- **THEN** the server rejects the conflicting answer and preserves the first decision

#### Scenario: Interrupted request expires
- **WHEN** a server restart interrupts a turn with a pending approval request
- **THEN** the request is expired and a late answer cannot execute the pending tool call

### Requirement: Reusable approvals match one membership and exact tool
A reusable approval SHALL match only the issuing chat, the invoking participant and the exact tool identity, including its integration instance. Matching SHALL have no argument patterns. Approvals MUST NOT be shared with other participants, sessions, subagents or forks.

#### Scenario: Another integration instance exposes the same tool
- **WHEN** the member calls a same-named tool through another integration instance
- **THEN** the existing approval does not satisfy the new tool's approval request

#### Scenario: Reuse from a fork or subagent
- **WHEN** a fork or subagent calls a tool approved in the parent chat
- **THEN** the parent approval cannot satisfy the new call's approval request

### Requirement: Reuse never changes tool availability
For every call the system SHALL check the participant's effective tool set and applicable policy. A reusable approval SHALL only skip the approval question for an otherwise permitted call. Tools marked destructive or able to run arbitrary commands MUST be ineligible for reusable approval and SHALL ask on every permitted call.

#### Scenario: A tool is forbidden by current policy
- **WHEN** the participant calls an approved tool that current policy forbids
- **THEN** the tool is not executed

#### Scenario: A command-running tool requests approval
- **WHEN** an allowed call needs approval for a tool that can run arbitrary commands
- **THEN** the user can approve that call once and every later call still asks

### Requirement: User and tool availability govern revocation
The user SHALL be able to revoke an approval at any time. Revocation SHALL apply to subsequent calls without interrupting a running call. An approval SHALL be revoked when its tool leaves the effective set and MUST NOT return if the tool later returns. Approval records SHALL be deleted with the session.

#### Scenario: Revoke during a call
- **WHEN** the user revokes an approval while a call authorized under it is running
- **THEN** the running call continues and a later call cannot reuse that approval

#### Scenario: Tool removed and later restored
- **WHEN** an approved tool leaves the member's effective set and later returns
- **THEN** its former approval remains revoked

### Requirement: Chat shows active approvals and call attribution
The chat SHALL list active reusable approvals. Each call that uses one SHALL record its approval identifier. Revocation SHALL remove the approval from the active list while retaining the recorded attribution for earlier calls.

#### Scenario: Inspect a call after revocation
- **WHEN** a user revokes an approval previously used by a tool call
- **THEN** the active list excludes the approval and the earlier call still identifies it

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
