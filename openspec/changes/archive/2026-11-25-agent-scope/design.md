# Design

## Context

SQLite schema version 9 and the in-memory store already support `Agent.workspace_id`. The HTTP models and the Agent form lack this field, and the store currently lists and selects agents without workspace eligibility. The Python server has one active workspace root from startup configuration or an internally supplied `SkillContext`. Additional disk Skill catalog roots are discovery sources. The WebUI has no workspace navigator. See [proposal.md](proposal.md) for scope and motivation.

## Goals / Non-Goals

**Goals**

- Use the same server-resolved workspace for agent listing and new chat selection.
- Keep the v1 payload extension compatible with existing clients and preserve chat identity and history through scope changes.

**Non-Goals**

- Workspace CRUD or navigation and workspace-specific name uniqueness.
- New Skill attachment, discovery, or turn resource policies. The existing Skill scope requirement and resolution rules remain in force.

## Decisions

### Resolve the active workspace on the server

Use the opaque ID from the server's resolved `SkillContext` when one is supplied. For the Python startup fallback, extract and reuse the opaque workspace scope ID calculation currently used by the disk Skill catalog for a canonical root, including when the root contains zero Skills. Replace the placeholder `configured-workspace` in default context construction so HTTP selection and existing Skill context use the same workspace identity. For this deployment shape, the same canonical root keeps its ID across restarts, and configuring a different canonical root selects a different workspace. `active_workspace_id` reports the resolved ID without exposing the filesystem path. A project uses its parent workspace ID. The v1 API treats the ID as opaque so that a cluster can supply its own workspace IDs.

The configured root is the only workspace offered in the current WebUI. A list query that accepted an arbitrary workspace ID would require a workspace chooser and a way to validate the chosen context. Using the workspace already supplied by the server avoids that new surface.

### Extend the existing Agent payload and stores

Use optional nullable `workspace_id` on the wire and the existing nullable column in storage. A single field represents both supported states and avoids duplicating the binding in a scope enum. `agent-scope` distinguishes servers that accept the field from older servers enforcing strict writes. Existing managed name checks stay system-wide. Scope writes validate a non-null ID against the active workspace. By-ID agent management keeps its existing behavior because scope governs listing and new selection.

Filter eligible records in both stores before sorting or taking the page boundary. Apply the same predicate inside the atomic `create_for_agent` path alongside the archive check, so a concurrent scope edit cannot invalidate a separate preflight check. Evaluate eligibility before reporting archive state. Existing session reads and turns use their persisted references and do not enter this selection path. Scope edits leave session rows, agent references, and transcripts intact. The deprecated inline session path continues provisioning global agents.

### Share server state between Agent settings and New chat

Use connection info and generated API types for the scope control. Both views use the server-filtered agent list with cache identity tied to the active workspace. Invalidate that list on successful scope edits. The picker enables submission only for an eligible active agent in the current result set and clears a remembered selection once the eligible pages confirm the ID is absent. Filtering only in the browser would leave direct session creation unguarded and make pagination depend on records the user cannot select.

## Risks / Trade-offs

- Changing the configured root selects a new workspace in the single-host fallback. Document this behavior and cover it with a shared-store test across two roots. Workspace relocation and rebinding workflows fall outside this change.
- A server with an active workspace can exercise bind and clear through conformance. The default conformance server has no active workspace. Cover that profile too and use a shared-store server test for cross-context rejection and continuity of existing chats.

## Migration Plan

Deploy the contract and regenerated models with the server and WebUI. Existing null bindings already encode global, so schema version 9 needs no rewrite. Preserve explicit bindings already stored by internal callers. A rollback to the prior server keeps these rows readable because its schema already supports the column. That server's agent list and session creation do not enforce workspace eligibility.
