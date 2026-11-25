# Proposal

## Why

Agents need to recall knowledge relevant to the session's project while retaining access to shared knowledge. A project label gives the shared memory store that context.

## What Changes

- Label new memory entries with the creating session's optional project ID. Unlabeled entries, including existing entries, are global.
- Default project sessions to recall from their own project and global memory. An explicit all-memory query considers every matching entry and ranks the session's project first.
- Let projectless sessions query all memory using the existing match order, regardless of the configured default.
- Define one internal default scope setting for turn recall, with a future System page control as a separate change.

## Capabilities

### New Capabilities

- `memory` describes project labeling and the filtering and ordering rules for stored memory recall.

### Modified Capabilities

- `agent-loop` passes the stored session project and effective scope to its existing turn-time recall.

## Impact

The Python memory domain and protocol, agent loop, and CLI and server composition are affected. The runtime currently ships a deterministic synthetic memory stub with no stored entries. Stored-record behavior will be exercised through a contract test adapter. Persistent memory provisioning, automatic memory writes from turns, moving entries, bulk relabeling, changes to content storage or matching, and HTTP API and UI changes are out of scope.
