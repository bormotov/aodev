# Proposal

## Why

The WebUI puts the connection dot before the System link label. The chat auto-scroll dot, the configuration change dot, and the running session dot appear after other content. A consistent leading position makes status easier to scan.

## What Changes

- Place each existing WebUI status dot at the leading edge of its link, row, notice, tab, or control group.
- Start the chat composer controls with the auto-scroll dot, before the backend selector labelled Session default or the selected backend.
- Show the running dot before the session title. Verify that the sidebar error dots for loading projects, loading sessions, and checking pending plans lead their notices.
- Show the configuration change dot before its System tab label and preserve the existing colors, status meanings, and accessible text.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains a consistent leading position for existing status dots and specifies placement for the chat composer, session rows, and System tabs.

## Impact

The change is confined to WebUI markup, styles, and UI checks. The API contract and dependencies are unaffected.
