# Design

## Context

See proposal.md for motivation. An agent has zero or one global role. The resolver applies release defaults, sparse role settings and agent pins. Roles contain no prompt text. Sessions already resolve a persisted agent on read. Role archival is blocked by agent membership and physical deletion is unavailable.

## Goals / Non-Goals

**Goals**

Keep the two sources of membership distinguishable, preserve explicit agent choices and give every consumer of a turn the same captured selection.

**Non-Goals**

Keep global membership cardinality, role schemas, stored prompts, plan authority and the single-agent session model unchanged. No CLI selector or new dependency is needed.

## Decisions

### 1. Separate references from effective values

Add ordered session role IDs to the core Session and creation interface with an empty default. Use an immutable tuple in memory and an ordered child table in SQLite keyed by session and role ID with a unique position per session. Cascade session deletion. Keep references readable even when the role lookup fails. Copying effective settings would freeze future edits and erase provenance.

Validate the deduplicated IDs under the same lock or transaction as creation. Include both agent-ID and inline paths without changing implicit agent identity. Branches and delegated sessions start empty. Keep agent archive blockers unchanged. Session-only references survive archival, allowing the same ID to resume contributing after restoration. Batch role lookups per session page.

### 2. Extend the shared Session schema

Use the optional capability and fields in the HTTP delta. Arrays give both sources a consistent shape even though the global list currently has at most one entry. A merged list would hide which assignments survive an agent edit. Retain explicit overlap in storage so a later change to the global role cannot erase a user selection. Report unresolved IDs directly on Session responses without adding a streaming event.

Expose assignment only through authenticated session creation. Keep session PATCH, configuration plan session fields, change-plan operations and agent tool schemas closed to these IDs. Reject attempts during validation and guard application of stored plans. Preserve the normal human review rules for unrelated global edits.

### 3. Merge only explicit additions before agent pins

Extend turn capture in `agent_role_settings.py` and `runtime/turn_runner.py`. Start with defaults and the current global role. Union positive Skill and integration entries from active session roles, then apply individual agent pins. Resolving each role independently against defaults could re-enable unrelated items. Applying whole role objects sequentially would allow one role to revoke another's grants.

Normalize managed Skill IDs through the existing Skill keys and deduplicate integrations by ID. Preserve existing ordering and append new entries in selection and role order. Use effective values for Skill discovery, automatic guides, loading, integration registration and dispatch. Keep project visibility, credentials, individual tool settings, backend gates and durable ceilings intact. For example, a session grant can add an integration disabled by the global role, but an explicit agent denial still wins.

### 4. Capture instruction provenance with the turn

Track which eligible Skills have an explicit session grant, including shared Skills. Identify them once by qualified reference in a prompt-only system instruction stating that their guidance takes precedence over conflicting agent-role Skill guidance. Use safe structured identifiers and existing Skill loading rules. This avoids adding prompt fields to roles or eagerly injecting Skill bodies. Omit the instruction when no session guidance applies.

Capture this provenance with the resolved settings for continuations so resumed execution cannot pick up mid-turn edits. Refresh on a new turn. Keep history, persisted agent prompts and API agent configuration unchanged.

### 5. Derive picker state from current data

In `NewChat.tsx`, reuse the Roles screen's paginated queries and current agent settings. Keep selected IDs local to the form. Reconcile against the latest agent, ignoring stale responses and preserving selections on unloaded pages. Filter inherited IDs before rendering and submitting. Remember only the last agent. Omit empty selections and gate all new behavior on capability discovery.

## Risks / Trade-offs

- Restoring a role reactivates grants → document this behavior and surface unavailable IDs while archived.
- Role data changes between selection and submission → validate at commit and let users review the refreshed selection before retrying.
- A continuation could lose instruction provenance → test a pause, role edit, restart and resume against the captured prompt and tools.

## Migration Plan

Ship the additive contract and conformance coverage first. Create and verify the versioned SQLite backup, then install the table transactionally. Existing sessions need no child rows. Advertise support once storage, reads and execution agree. Deploy the capability-aware WebUI independently. For rollback, disable new creation in the UI first. If an older server requires the prior schema, stop writes, preserve the upgraded database and reconcile later writes before restoring the verified backup.
