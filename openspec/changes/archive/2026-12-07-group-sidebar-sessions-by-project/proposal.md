# Proposal

## Why

The session sidebar currently groups conversations by calendar date, while project membership is hidden behind a separate filter. Users who work across projects cannot see which conversations belong to which project, and starting a conversation in a specific project requires opening New chat and finding that project in a picker. Grouping the sidebar by project makes project work visible at a glance and puts project-specific session creation one click away.

## What Changes

- Replace the sidebar's calendar-date session groups with project groups. Every project in the active workspace appears as a group, including projects with no loaded sessions.
- Keep projectless sessions in a final, visually separate section below all project groups.
- Preserve newest-updated-first order within each group and keep the existing single cursor-based Load more control for sessions.
- Remove the "Filter by project" dropdown. The session text filter remains and continues to search only loaded sessions.
- Add a plus-icon action to each project group heading that opens New chat with that project already selected.
- Extend the New chat route so the project preselection survives reload and browser navigation, and make New chat resolve the requested project even when it is on a later project page.
- Keep project loading failure and retry behavior usable; loaded sessions remain navigable.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell`: The sidebar's conversation navigation changes from date groups plus a project filter to project groups with projectless sessions below, adds a per-project New chat action, and adds a project-aware New chat route.
- `webui`: New chat accepts a preselected project from the sidebar action, opens the same form with that project filled in, and preserves existing project selection, validation, and workspace-change behavior.

## Impact

- `web/src/features/sessions/Sessions.tsx` and a new or reshaped project-grouping helper replace the date-grouping helper.
- `web/src/features/sessions/NewChat.tsx`, `web/src/App.tsx` and `web/src/app/routes.ts` carry the optional project preselection.
- `web/src/strings.ts` and `web/src/style.css` gain project-heading, plus-action and projectless-section copy and layout rules.
- Component tests for sessions, New chat and hash routes are updated; the deterministic WebUI screenshots need refreshed fixtures for the grouped sidebar.
- No HTTP API, schema or server behavior changes. `GET /v1/sessions` already returns `project_id`, and project listing already supports cursor pagination.
