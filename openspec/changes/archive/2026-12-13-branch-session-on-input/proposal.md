# Proposal

## Why

A user choosing between two suggestions needs to pursue one while keeping the original conversation available for the other. This applies both to a written reply and to a structured question paused inside an agent turn.

## What Changes

- Add branch-on-submit at the current input boundary in the composer and the question form. Historical branching is deferred until this workflow has been tried.
- Give each branch a fixed inherited history prefix, its own session and independent execution. Support branching from a branch.
- Persist the unfinished tool batch at a structured-input pause and copy it into a branch. The source can resume the same batch independently.
- Introduce session ancestry and confirmed recursive deletion, shared with the subsequent subagent change.

## Capabilities

### New Capabilities

- `session-branching`: Create a user-driven branch by submitting its first local input, with isolated history, execution and idempotent retries.

### Modified Capabilities

- `session-storage`: Protect descendants on deletion and remove a confirmed, eligible subtree atomically.

## Impact

Extends the v1 HTTP contract, conformance suite, Python session store and turn runner, and WebUI. Existing clients can continue sending ordinary replies. This change can ship and be exercised before delegation.
