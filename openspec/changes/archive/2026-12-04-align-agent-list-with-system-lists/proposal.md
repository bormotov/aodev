# Proposal

## Why

Agents currently shows a full-width list and opens its forms below the rows. Backends and Integrations keep the list next to the selected settings, so users can browse the catalog while working on one entry. Agents should use the same pattern.

## What Changes

- Keep Agents in the top navigation and give it the same two-pane layout as Backends and Integrations. Stack the panes at narrow widths.
- Add a searchable, scrollable list with compact rows, a selection indicator, an archive status and a Create agent action. Keep cursor pagination available while filtering the loaded records.
- Open the selected agent's settings beside the list and make the selection linkable. Use the same detail pane for creation, editing and archived-agent summaries.
- Keep the existing form fields, archive confirmation, workspace eligibility and New chat behavior.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` — presents Agents as a searchable catalog with a linked settings pane while retaining existing agent management.

## Impact

The change touches the WebUI Agents screen, hash routing, shared catalog layout styles and browser tests. It uses the existing Agent API and workspace rules.
