# Design

## Context

See proposal.md for motivation. The authenticated shell currently renders a compact banner above a flex body; `App.tsx` supplies the whole session navigator to `Shell`, and `Sessions.tsx` mixes page links, project filtering, text filtering, and session rows. The shell already handles persisted desktop collapse, narrow-screen drawer focus, and Escape dismissal.

## Goals / Non-Goals

**Goals:**
- Keep global page navigation and account actions in the shell while rendering capability-aware links from the active connection.
- Make the session component render only session-specific controls and preserve its filtering, grouping, pagination, and project selection behavior.
- Keep navigation keyboard accessible at desktop and narrow viewport sizes.

**Non-Goals:**
- Changing routes, API behavior, session filtering semantics, or destination page content.
- Adding navigation entries beyond Skills, Agents, Projects, System, and Sign out.

## Decisions

- Extend the authenticated banner with a primary destination group and a right-aligned account/system group. Keep the product mark and sidebar controls in that same banner so the app retains one global header. This is simpler than adding a second header or routing shell concerns into each page.
- Pass the active route and supported destination flags into the shell, and use the existing route table for link targets. Hide capability-dependent links when unavailable; preserve direct-route unavailable states already handled by `App.tsx`.
- Refactor `Sessions` to place the New chat link before its Sessions heading, then render the text filter and project filter before grouped session rows. Remove the old Skills, Agents, and Projects links from the component.
- On narrow screens, allow the top navigation to wrap or scroll without hiding essential actions; retain the drawer for session browsing. Keep existing focus restoration and close behavior for the drawer.
- Update shell and session navigation tests around link placement, capability visibility, ordering, and keyboard behavior; update responsive styles to prevent header overflow.

## Risks / Trade-offs

- [Top bar becomes crowded at narrow widths] → Use responsive wrapping/compact spacing and verify at the existing mobile viewport breakpoints.
- [Removing page links from the drawer changes where mobile users find them] → Keep those destinations in the visible top navigation at all supported viewport widths and retain the session drawer for conversation browsing.

## Migration Plan

No data or API migration is required. Deploy the WebUI bundle with the new shell layout; rollback by restoring the prior bundle.
