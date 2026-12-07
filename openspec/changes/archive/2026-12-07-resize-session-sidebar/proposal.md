# Proposal

## Why

The session sidebar has a fixed 260-pixel width. Long project and session names are truncated even on wide screens, while users who prefer more room for the conversation cannot reclaim space. A user-controlled width lets each person balance navigation and content without changing the server or the API.

## What Changes

- Add a vertical resize separator between the desktop sidebar and the main content.
- Support pointer dragging and keyboard adjustment with a bounded width.
- Remember the chosen width per browser across reloads.
- Restore the default width with Home or a double-click on the separator.
- Do not expose resizing in the narrow-screen overlay drawer or while the sidebar is collapsed.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell`: The shell's expanded desktop sidebar becomes resizable and persists its width while keeping the existing default, collapse and narrow-drawer behavior.

## Impact

- `web/src/app/Shell.tsx` owns the width state, persistence, drag handling and separator.
- `web/src/style.css` styles the separator and hides it in collapsed and narrow states.
- `web/src/strings.ts` gains the separator label.
- Shell component tests, style assertions, WebUI guidance and deterministic screenshots are updated.
- No HTTP API, schema, server or persistence-in-database changes.
