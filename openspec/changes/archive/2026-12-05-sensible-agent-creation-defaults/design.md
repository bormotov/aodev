# Design

## Context

See [proposal.md](proposal.md) for the motivation. `web/src/features/agents/Agents.tsx` initializes the Skill and integration arrays from the saved agent or an empty array. The form already reuses separate cursor queries for managed, disk, and contextual project Skills from `web/src/features/skills/useSkills.ts`. The project query is keyed by active workspace. Integrations arrive in one capability-gated catalog response. The Agent create request already accepts explicit ordered selections, and edit builds a merge patch from changed fields.

## Goals / Non-Goals

Keep one reviewable draft through asynchronous loads and scope changes. Use current catalog eligibility and write explicit selections through the existing API. Keep runtime authorization and the server's defaults for omitted fields outside the form-default logic. Capability-gated memory tools and system information tools default on only in new drafts; edit forms keep saved values.

## Decisions

1. **Use the existing scope selector.** Global remains the initial scope. Workspace binds to the active workspace supplied by the connection. Match workspace and project defaults by owning workspace using qualified references and the workspace-keyed contextual catalog. Scope labels are display text and can be shared. Global drafts can still manually attach scoped entries offered by the picker.
2. **Track automatic and manual choices in the create draft.** Reconcile defaults from eligible catalog entries by qualified reference, legacy managed ID, or integration ID. Keep manual inclusions and exclusions by the same identity. When defaults change, drop only untouched defaults that no longer apply, keep retained entries in order, and append new defaults in catalog order. Treat checkbox and bulk interactions as explicit choices. A manually selected reference that becomes ineligible stays visible through the existing retained-reference handling, with scope validation applying on save. Keep saved initialization and dirty checks for edit. This state is needed to distinguish a user unchecking an item from a catalog entry that has yet to arrive.
3. **Complete supported catalog pages when needed.** In create, follow the existing cursors for catalogs that can supply defaults. On edit, keep existing browsing and request remaining pages when Select all needs them. Manual browsing alone would make defaults and Select all depend on page size. Wait to save a create draft while required defaults are loading. After a request failure, explain that defaults may be incomplete and keep the draft available for retry or saving with its current selection. Reuse existing loading and retry controls. Check the current draft and scope when asynchronous operations complete, and keep newer manual actions when an older bulk request finishes.
4. **Keep bulk actions independent of source filters.** Build Select all from the eligible catalog entries before filtering or adding fallback rows for unavailable selections. Preserve existing selected entries and append missing ones once. Clear empties the whole list and records exclusions for choices it cleared so later reconciliation cannot reselect them. Keep the existing All filter button focused on visibility. Label the bulk controls within each list and use non-submit buttons. The memory tool list and other capability opt-ins stay outside these actions.

## Risks / Trade-offs

- Additional catalog requests can delay the first save. Follow only applicable cursors, reuse the query cache, and surface partial failures with retry.
- Project and disk catalogs can report the same qualified reference. Deduplicate before applying defaults or bulk actions and retain separate references for same-name definitions.
- A scope switch can race a catalog response or bulk action. Use the current scope and eligibility for defaults, and prevent stale bulk results from replacing newer choices.

## Migration Plan

Ship the WebUI with the existing API contract. Reverting the UI restores the previous create behavior. Agents saved while the feature was active retain the explicit selections reviewed and submitted by their users.
