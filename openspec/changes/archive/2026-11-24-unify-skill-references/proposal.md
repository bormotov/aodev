# Proposal

## Why

Agent attachments currently use managed Skill IDs and bare names for disk Skills. A single qualified reference makes the selected scope visible and lets agents with access to several workspaces distinguish identically named Skills.

## What Changes

- Introduce an ordered `skill_refs` list for agent attachments. Use logical paths such as `/review`, `/workspace-id/review`, and `/workspace-id/project-id/review` for managed, workspace, and project Skills.
- Resolve eligible attached definitions with the same name in project, workspace, global order. A qualified reference selects one scope, and a lower-scope definition can be used when its own reference is available.
- Expose attachment paths alongside the existing resource IDs and give the Agent form a single selection across managed and disk Skills.
- Preserve existing v1 `skill_ids` requests and responses and carry forward the behavior of stored managed-ID and name-only attachments.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agents` gains ordered, scope-qualified attachments with compatibility for stored agents.
- `skills` defines canonical paths, visibility, and locality among attached definitions.
- `http-api-contract` exposes the unified attachment list and reference metadata additively.
- `webui` lets users select qualified references and distinguish same-name Skills.
- `api-conformance` verifies qualified attachment behavior and legacy API compatibility.

## Impact

The change touches the OpenAPI contract and generated clients, the agent stores and SQLite migration, live Skill discovery and resolution, and the Agent form. Managed Skill CRUD and disk catalog paging continue to use their opaque resource IDs. The active `agent-scope` change supplies the workspace eligibility rules used by the new references.
