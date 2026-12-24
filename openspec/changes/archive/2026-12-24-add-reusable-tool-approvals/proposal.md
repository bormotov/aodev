# Proposal

## Why

Users can choose to avoid repeated approval questions for an eligible tool in one chat. They need to see and revoke that choice and identify which calls used it.

## What Changes

- Offer the user “Allow once” and, for eligible tools, “Allow in this chat” when answering an approval request.
- Persist runtime-issued pending requests so a chat can recover them after reload, and expire requests whose turns are interrupted by server restart.
- Make decisions first-answer-wins, with harmless retries of the same decision.
- Bind a reusable approval to one session participant and the exact tool, including its integration instance.
- Check tool availability and policy on every call. Revoke approvals when the user requests it or the tool leaves the participant's effective set.
- List active approvals in the chat and record the approval used by each authorized call.

## Capabilities

### New Capabilities

- `tool-approvals` — user-issued, membership-scoped reusable tool approvals, revocation, and call attribution.

### Modified Capabilities

## Impact

Python tool dispatch and session storage, the HTTP contract and conformance suite, and the WebUI chat. The change uses the fixed session memberships and execution history defined by the participant and turn specifications.
