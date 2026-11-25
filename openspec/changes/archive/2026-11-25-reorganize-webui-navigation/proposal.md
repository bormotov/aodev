# Proposal

## Why

The authenticated WebUI currently puts page navigation and account actions in the session sidebar, competing with the session list for space. Moving page-level destinations to a top bar gives them a consistent place and leaves the sidebar focused on starting and finding conversations.

## What Changes

- Move Skills, Agents, Projects, and System navigation from the sidebar into the top bar, showing capability-dependent destinations only when available.
- Place System and Sign out at the right side of the top bar.
- Reorder the sidebar content to New chat, Sessions heading, session search, then the existing session links/list and project filter.
- Keep the session sidebar collapse and narrow-screen drawer behavior while making the top navigation usable at narrow widths.

## Capabilities

### New Capabilities

### Modified Capabilities
- `webui-shell`: Define the top navigation and focused session sidebar layout, including responsive and accessible behavior.

## Impact

- Affects the authenticated application shell and session navigation in `web/src/app/Shell.tsx`, `web/src/App.tsx`, and `web/src/features/sessions/Sessions.tsx`.
- Affects shell layout and responsive styles in `web/src/style.css` and shell/navigation tests.
- No API or dependency changes.
