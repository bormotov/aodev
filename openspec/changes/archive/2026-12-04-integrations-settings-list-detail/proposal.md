# Proposal

## Why

System → Integrations currently renders every settings form in one column. A selectable catalog gives each integration a clear place to configure and follows the navigation users already have in System → Backends.

## What Changes

- Show the server's integration catalog as a filterable list with a name and configuration status on each row. Place the selected integration's settings beside the list, with a stacked layout on narrow screens.
- Open the tab with a selection prompt. Give each integration a link that restores the selection on reload and follows browser history.
- Keep endpoint editing, Markdown instructions, and write-only key controls in the selected detail. Refresh the displayed status after saving.

## Capabilities

### New Capabilities

### Modified Capabilities

- `integrations` adopts list and detail navigation for the System editor.
- `webui` describes how the System tab opens the integration catalog.
- `webui-shell` adds integration detail URLs to the shared hash router.

## Impact

The change covers WebUI routing, the System tab, the integration editor, and shared list and detail styling. It uses the existing integration API, generated types, and agent selection flow.
