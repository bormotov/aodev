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
