# Proposal

## Why

Boolean settings across the WebUI should behave like the switches in the role and agent editors. Users need to distinguish an on/off setting from selecting members of a list.

## What Changes

- Reuse the accessible switch introduced by add-agent-roles across boolean settings, preserving form behavior and the editors' override indicators.
- Keep checkboxes for multi-selection, Markdown tasks and externally rendered document content.

## Capabilities

### New Capabilities

None.

### Modified Capabilities
- `webui` — consistent visual and keyboard behavior for boolean settings.

## Impact

WebUI components, styles and browser tests only. Apply after add-agent-roles. No API or dependency changes.
