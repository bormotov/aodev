# Proposal

## Why

Agents can inspect selected resources but cannot explain role inheritance or why a configured tool is unavailable. Existing plans cover additions only, so users must translate configuration advice into edits by hand.

## What Changes

- Extend system inspection with roles, assignments, defaults, effective settings, runtime diagnostics via `system_self` and a catalog of every system area with explicit exclusions.
- Make read and propose independently inheritable with per-agent overrides. Preserve existing grants and require human approval for every plan.
- Extend plans to typed creation and updates across configurable resources. Show changes, inheritance effects, affected resources and restart requirements before review. Recheck authority and detect stale edits on application.
- Check catalog coverage automatically and update built-in guides.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agent-system-information` — scoped catalog, role inspection, current turn diagnostics and coverage checks.
- `agent-roles` — independent inspection and proposal permissions in role and agent settings.
- `agent-change-plans` — reviewed configuration edits, safe previews and durable outcomes.

## Impact

Additive v1 schemas, HTTP conformance, Python role resolution, inspection, persistence and plan execution, generated WebUI client, settings and review screens, documentation and CI checks. No new dependency or autonomous administration.
