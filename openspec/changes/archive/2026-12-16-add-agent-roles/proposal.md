# Proposal

## Why

Operators repeat the same choices across agents. Changing a shared set of permissions should preserve deliberate exceptions and show where each value came from.

## What Changes

- Introduce global user-created roles, optional single membership and persistent per-setting exceptions over server-supplied version defaults.
- Resolve capabilities at turn start. Preserve individual choices through role changes and upgrades. Migrate existing agents once by difference.
- Preserve managed Skill deletion protection for explicit selections on agents and roles, including archived records. Release defaults alone allow deletion.
- Add role management, layered editors, group actions and six worked documentation examples. Use switches in these editors first.
- Keep existing execution boundaries. A configured access scope describes intent and cannot guarantee process isolation.

## Capabilities

### New Capabilities
- `agent-roles` — role lifecycle, defaults, inheritance and examples.

### Modified Capabilities
- `agents` — migrate saved choices and support optional role membership.
- `http-api-contract` — expose roles, defaults and explicit overrides through additive operations.
- `agent-loop` — capture effective permissions for each turn.
- `webui` — manage roles and edit inherited settings with stable reset controls.

## Impact

OpenAPI, HTTP conformance, Python domain, storage migration, server, generated client, WebUI and documentation. Preserve legacy v1 requests and capability fallback. Implement before unify-ui-switches. No new dependency planned.
