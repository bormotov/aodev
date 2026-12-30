# Proposal

## Why

The OpenSpec project tab inherits a conversation panel layout that hides the list while reading and repeats tasks below documents. People browsing project changes need to switch documents quickly while people in a conversation need compact controls for the current turn.

## What Changes

- Give the project tab a sidebar-style Current and Archived navigator beside the selected change. Sort by creation date and show completed/total counts.
- Render each artifact once, preserving task sections and keeping wide tables and code independently scrollable.
- Preserve the session panel flow and replace navigation and command controls with accessible icon buttons.
- Expose calendar dates in both lists and details, including dates decoded by YAML as native dates. Carry the date type through server and client boundaries.
- Document Project view and Session view priorities with Board and OpenSpec examples.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `openspec` — creation date semantics, project browsing and compact session controls.

## Impact

Affected areas include v1 OpenSpec response schemas, HTTP conformance fixtures, Python OpenSpec reads and models, generated clients, WebUI views, assets, tests and guidelines. Existing endpoints and capability gates suffice. No new dependency, migration, Board behavior, editing, cross-resource links or project chat actions.
