# Design

## Context

The Python implementation stores validated, immutable proposals and records decisions and item outcomes durably. The API already provides scoped plan lists, detail, bodyless decisions, and reviewer-bound session SSE. Detail currently exposes a plain-text JSON projection, and the default and applied list filters cannot discover applying or declined plans on a fresh page. Conflict checks currently run during application. Chat consumes turn SSE and paged messages. The session sidebar uses an independent paged session query.

## Goals / Non-Goals

Reuse stored plans, the reviewer's existing HTTP identity, and recorded outcomes across chat and audit. Add the data needed for reliable review through the shared API contract. The change leaves plan authoring, write semantics, and notification delivery outside the page out of scope.

## Decisions

### Extend the existing read contract

Advertise `change-plan-review` alongside `change-plans` once structured detail and full session history are available. Add `proposed_items` to plan detail and successful decisions, and `conflict_preview` to pending GET detail. Keep the existing `summary` and terminal `items` fields. Define explicit per-kind shapes and typed references, with bounded content and stable item keys to join proposal, preview, and outcome. Reconstruct the projection from stored payloads so older records work without backfill. Preserve the existing applied and pending filters, and add `status=all` to the session list using a session-specific query schema and the existing cursor binding. The overall list retains its existing filters. WebUI consumes generated types and can gate the complete flow before making any plan calls. Parsing the existing display string would couple the browser to server formatting and could not supply current conflict data.

### Assess conflicts in a read-only server path

Reuse the application layer's conflict predicates where they can run without writing. Cover the registered workspace name, project name in its resolved workspace, active Agent name under the store's current uniqueness rule, managed Skill name and legacy attachment conflict, and applicable directory targets. Directory checks use trusted root identities and descriptor-relative, no-follow lookup without creating missing components. Treat missing intermediates in an otherwise eligible target as a path without a current conflict. Evaluate new-item references in dependency order and project known skips through the dependency graph. Keep eligibility and disclosure rules in force for read-time checks. For a name rule spanning scopes, report positive matches the reviewer is entitled to see and mark coverage unavailable where hidden targets would matter, regardless of their existence. Return safe reason codes without names or paths of the colliding resource. Treat unsafe or unreadable targets as unavailable. The preview reports what was observable during the read and leaves exclusive publication, authorization rechecks, and recovery to the existing apply path. Browser-side comparisons would miss host targets and scope-sensitive rules.

### Recover chat state from snapshots and session events

Use the durable session history as the chat source and the existing overall pending list as a paginated sidebar source. Share pending state in the existing query layer, keyed to the authenticated connection and session where applicable, and clear it on identity changes. Deduplicate by plan ID. Render cards in a Change plans section within chat in submission order, with a pending indicator that takes the reviewer to the cards. Load pending plans even when older than the first history page. Allow loading more history without eagerly fetching every past plan's detail.

Reuse the authenticated fetch and SSE parser infrastructure, with an independent abortable subscription for the open session. Establish the stream before reading the initial snapshot or resetting on an expired cursor to cover the gap between connection and reads. Resume with the last processed event ID. When a disconnect occurs before an event ID has been processed, reconcile with a fresh snapshot after reopening. Events refresh affected detail and relevant list queries. Guard against late responses from a prior session, duplicate delivery, and a late pending response replacing terminal state. Use the overall pending list on load, focus, and a bounded visible-page refresh cadence for sessions whose streams are closed. This gives background sessions a refresh path without opening a stream per row. Keep read errors local to the feature.

### Bind decisions and audit to durable state

Use ordinary buttons wired to the existing bodyless POSTs. Apply and Decline require loaded pending detail. Disable duplicate actions while a decision runs. Reconcile from POST results and transition events. On a stale decision or ambiguous transport failure, refetch detail before showing retry controls. If the read fails, offer a read retry. A card in the recorded applying state offers explicit resume through Apply and never offers Decline. Derive final labels and any partial-result summary from terminal item outcomes. Render proposal fields and diagnostics as literal text, with disclosures for long prompts and Skill bodies.

Add an Applied change plans destination to the shell with list and detail hash routes. The existing overall applied list includes deleted-session records. The detail route reads the plan directly, presents it read-only when applied, and handles a missing or inaccessible record through the normal error view. Use the same review and outcome presentation in chat and audit so identical records read consistently.

## Risks / Trade-offs

- Concurrent changes between preview and Apply → Label previews as current assessments and show final server outcomes, including any conflict or partial directory effect discovered during application.
- Mixed-version deployments → Gate the complete flow on the additive capability and retain the base API behavior for existing clients.
- Long-lived or busy chats → Scope the stream to the open session, page history, and fetch detail for plans being displayed or reconciled.
- Review content contains instructions or markup → Render all content through text nodes and expose decisions only through WebUI controls.

## Migration Plan

Update the OpenAPI contract and conformance coverage first, implement and verify the Python read extensions, then regenerate the WebUI contract and wire the browser surfaces. No storage migration is planned because projections and history use existing records. Rolling back the WebUI removes its controls. Rolling back the server removes the advertised extension and leaves stored plans, decisions, and existing effects in place.
