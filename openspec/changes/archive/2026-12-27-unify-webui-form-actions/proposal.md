# Proposal

## Why

People encounter different button orders, spacing and emphasis for the same decisions across WebUI forms. Answering an agent's question also requires setting a destination switch even though the conversation already offers two direct send actions.

## What Changes

- Put form actions in a single bottom-right row, distinguish compact controls inside the form, and give cancellation twice the usual separation. Use the current gap between composer buttons as the unit.
- Give primary actions consistent emphasis, identify dangerous actions in red and confirm irreversible operations in a separate dialog. Remove duplicate controls.
- Give every button a descriptive title. Prefer recognizable icons in narrow containers before moving secondary actions into a menu.
- Offer direct current-session and branch submission for eligible conversation text and complete structured answers. Keep dismissal separate and align stop icons across chat and scenario progress.
- Reuse small components where they simplify callers. Document WebUI structure, component selection, placement and visual conventions.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui` covers form layout, action presentation, confirmation, stop controls and structured answer handling.
- `session-branching` replaces the structured answer destination switch with explicit branch submission.

## Impact

Changes affect WebUI components, styles, feature forms, strings, tests, screenshot fixtures, WebUI guidance and its documentation index. Existing HTTP operations, capability gates, persistence and server implementations stay unchanged. No new dependency is planned. Pagination, data loading, tab navigation, clipboard behavior and general error handling remain separate work.
