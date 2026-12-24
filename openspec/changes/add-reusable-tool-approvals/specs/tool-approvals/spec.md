# Spec Delta

## Purpose

Let users reuse a tool approval within one chat and inspect or revoke the permission they granted.

## ADDED Requirements

### Requirement: Only the user issues an approval
Only the user SHALL authorize a pending approval request by answering it. “Allow once” SHALL authorize only the pending call. “Allow in this chat” SHALL also create a reusable approval for an eligible tool. Agents MUST NOT create or widen approvals.

#### Scenario: Allow a single call
- **WHEN** the user chooses “Allow once” and the agent requests the same tool again
- **THEN** the first answer creates no reusable approval and the later call requires its own answer

#### Scenario: Agent attempts to widen an approval
- **WHEN** an agent attempts to issue or broaden an approval
- **THEN** the system rejects the attempt and leaves the user's approvals unchanged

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
