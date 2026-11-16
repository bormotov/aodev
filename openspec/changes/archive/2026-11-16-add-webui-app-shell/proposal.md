# Proposal

## Why

The current WebUI is organized around a single session view, making additional pages inconsistent and leaving users at a generic landing screen. A shared frame and a read-only System page establish navigation for the growing application and bring users directly to their most recent conversation.

## What Changes

- Introduce an accessible responsive authenticated app shell, shared page composition and route table, with grouped and filterable sessions, persistent sidebar state, and a page-defined footer.
- Resolve the root route to the server's most recently updated session or a new-chat page; recover from lookup failures with a retry banner.
- Add read-only System and backend detail pages with manual refresh and checks, connection state, and available build information.
- Move existing authenticated views into the shell while preserving session management, chat, streaming, authentication and not-found behavior.
- Add focused component, logic and end-to-end coverage, including serious accessibility violations; document the shell conventions in AGENTS.md.
- Exclude message presentation changes, commands, components API, management actions, server-side search and additional themes.

## Capabilities

### New Capabilities

- `webui-shell`: Authenticated page composition, responsive navigation, session organization and startup routing.
- `webui-system-page`: Read-only runtime snapshot and backend details and checks.

### Modified Capabilities

- `webui`: Update connection and not-found behavior for the shell and landing route while retaining existing session and chat functionality.

## Impact

The change affects `web/` routing, components, styles, build metadata and tests, plus `AGENTS.md`. It uses the existing API without contract or server changes. An axe Playwright integration is a proposed dev dependency for automated accessibility checks. It builds on the completed first WebUI slice, refined message model and launcher/login flow.
