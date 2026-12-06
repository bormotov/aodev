# Design

## Context

The authenticated `App` owns the connection and renders `Shell`; the applied-plan page already uses a reviewer-scoped infinite query for the overall `status=applied` list. The shell currently receives only the capability flag and renders a top link before System, plus a separate history link in the narrow-screen drawer.

## Goals / Non-Goals

**Goals:**
- Let the authenticated shell reflect whether applied history exists without delaying navigation until the read succeeds.
- Reuse the existing list query/cache and preserve capability gating.

**Non-Goals:**
- Change API filters, pagination, audit route behavior, or the drawer link.
- Rename the audit page heading or its content.

## Decisions

### Derive navigation state from the applied-plan query

Expose the first-page result of the existing `status=applied` query to the shell and pass a boolean indicating whether any applied records were returned. A successfully loaded empty result hides only the top link. Pending, error, or unavailable query data keeps the top link visible when review capability is present, so a temporary read failure cannot make the destination undiscoverable. The same query key lets the audit page reuse the result and later refreshes update the shell. An empty first page represents an empty applied list under the existing ordered list contract; continuation pages are needed only after a nonempty page.

An independent count endpoint or a second bespoke query would duplicate server behavior and risk disagreement with the audit list. Reusing the existing paginated query keeps visibility consistent with the records the destination displays.

### Keep drawer navigation and route behavior stable

Apply the new label and conditional visibility only to the wide top navigation. Keep the narrow-screen drawer link labeled `Applied change plans`, and keep direct route behavior unchanged. This follows the request's explicit scope (the top menu) and avoids coupling access to the audit route to its current list count.

### Place the link next to System

Render the top link after the capability-dependent Agents, Skills, and Projects links, immediately before the right-aligned System and Sign out controls. This keeps existing primary-link ordering and moves plan history into the System-adjacent end of the navigation.

## Risks / Trade-offs

- A first-time visitor sees the plan-history link until the list read completes → This favors access over briefly hiding a valid destination; a successful empty response removes it.
- A failed history read leaves the link visible even when the list may be empty → Retry and route behavior remain available, and the requirement avoids treating uncertainty as an empty result.

## Migration Plan

No data or API migration is required. Deploy the WebUI update; rollback consists of restoring the prior WebUI bundle.
