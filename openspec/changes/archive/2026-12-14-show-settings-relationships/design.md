# Design

## Context

The five editors use different layouts. The agent affected-chat summary applies a 24-hour cutoff and a five-title limit. Its behavior remains specific to that summary. The seven new groups share presentation and use current API records.

## Goals / Non-Goals

Keep relationship reads independent of form drafts and writes. Exclude navigation, detachment, history, inferred dependencies, new workspace controls and resolution of competing same-name Skill definitions. Memory, boards, change plans and New chat remain unchanged.

## Decisions

Use a small shared component accepting a heading and rows with stable identity, display text and optional status. Use existing count formatting, session title fallback and StatusDot. Keep data selection outside the component so specialized controls can evolve independently. A generic relationship editor would add unused actions.

Read on opening saved settings using existing HTTP client and query conventions. Follow all cursors, deduplicate by resource identity and discard stale results on selection changes. Reuse complete responses where available. A partially loaded sidebar cannot supply accurate counts. Current collection sizes favor simple filtering over a separate cache, reverse index or server endpoint.

| Settings | Source | Direct match |
| --- | --- | --- |
| Agent | /agents | delegation.executors contains the selected ID, including explicit self-selection |
| Backend | /agents | backend_id equals selected ID |
| Integration | /agents | integration_ids contains selected ID |
| Managed Skill | /agents | exact skill_ref in skill_refs when supported, otherwise managed ID in skill_ids |
| Managed Skill | /integrations | skill_id equals managed ID |
| Project | /sessions | project_id filter, across all pages |
| Project | /skill-catalog | project origin and matching scope_id |

Use advertised capabilities and server visibility. Include archived records. Mark known unavailable states only when exposed by the source, such as an integration without usable credentials. Never infer missing records or match by display name. Render groups independently and keep read errors local.

Document this map alongside the existing session-to-agent relationship in docs/web-ui.md. Record where each relationship is configured or assigned and where it appears in reverse. Require updates on additions, changes and removals in docs/ui-guidelines.md and web/AGENTS.md.

## Risks / Trade-offs

- Long collections increase request volume. Load only for the open editor and avoid per-row detail requests.
- Partial reads can undercount dependencies. Show a local failure instead of publishing incomplete totals.
- Skill names may coincide. Preserve the API's existing identity semantics and defer ambiguity resolution.

## Migration Plan

Deploy or revert the WebUI and accompanying documentation together. No persisted state changes.
