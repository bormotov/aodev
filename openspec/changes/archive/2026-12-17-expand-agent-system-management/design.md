# Design

## Context

The API already resolves AgentSettings. The inspection reader returns a smaller projection. Proposal submission checks a durable agent flag absent from public role settings. Current review schemas enumerate four creation kinds and creation outcomes. The existing create-only contract and historical plans must remain usable.

## Goals / Non-Goals

Explain what the current turn can do and let users review precise configuration changes. Preserve session boundaries, host policy and human control. Exclude direct agent administration, arbitrary HTTP forwarding, sensitive data and destructive operations.

## Decisions

1. **One explicit catalog.** Derive structure from OpenAPI, configuration schemas and runtime registries. Add reviewed metadata for relationships, controls, safe fields, dedicated tools, proposal support and exclusions. Compare inventories independently in CI. Automatic exposure of new fields would risk exposing credentials. Keep descriptions compact and page details through existing readers. Include current session configuration and safe project feature status, directing content requests to separately authorized tools.

2. **Resolve once per turn.** Reuse agent_role_settings for defaults, role and agent pins. Map read to system_information and add change_plans to sparse settings with a false default. Preserve legacy explicit choices including denials. Populate system_self after tool filtering using the turn's actual context, with safe reasons for filtered candidates. Check execution independently. A single ordinal permission would inadvertently grant inspection to proposers.

3. **Explicit edit adapters.** Extend submit_change_plan with strict keyed operations and typed set/reset semantics. Reuse domain validators for each supported creation and update. Allow role assignment by reference. Use the existing global proposer grant for global targets and enforce session limits for local ones. Editable in the UI alone confers no authority. Keep credential inputs, host grants, proposal grants through plans, access escalation and directory moves outside the allowlist. Operators control proposal permission directly in role and agent editors.

4. **Server-owned review.** Resolve references and simulate the plan over a consistent snapshot, including all affected agents, pins, inheritance and partial outcomes. Reject unsafe combinations or unverifiable scope. Return only a receipt and safe diagnostics to the proposer. Store immutable reviewer projections and internal revisions. Show changed values, affected assignments, staged versus running state and restart impact. Render supplied text as inert data.

5. **Additive compatibility.** Keep legacy creation plans on existing routes. Advertise change-plan-edits and add reviewer-only configuration plan list, detail, apply and decline routes with separate typed results including updated. Use the same durable lifecycle, reviewer binding and empty decision bodies. Only these routes address extended plans. Merge both feeds in upgraded chat, pending and history views, using separate event types. This avoids extending closed v1 enums or approving unseen edits.

6. **Conditional application.** Bind each operation to expected revisions of its target and dependencies including role membership. Revalidate policy against live and projected state at approval and each commit. Use conditional writes with durable operation keys, transactional outcomes for database edits and locked revision checks with recovery journals for managed files. Account for earlier approved items when checking revisions. Fail closed if consistency cannot be established. Preserve independent outcomes and require a new plan for stale edits.

## Risks / Trade-offs

- Shared roles can affect hidden agents. Check all assignments internally and reject unauthorized changes without disclosing foreign state.
- Propose-only diagnostics could reveal existing values. Keep review data and conflict previews reviewer-only and test indistinguishable failures.
- Multiple persistence mechanisms complicate recovery. Exercise interruption before and after each effect and avoid automatic retries without proof of ownership.

## Migration Plan

Ship additive schemas and gated readers first. Preserve prior permissions during upgrade and retain stored ceilings. Enable extended submission after reviewer support is deployed. For rollback disable new submissions, finish or decline outstanding plans and retain compatible audit readers and stored records. Never reinterpret edits as legacy creations.
