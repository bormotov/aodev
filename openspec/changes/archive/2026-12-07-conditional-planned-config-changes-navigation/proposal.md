# Proposal

## Why

The global link to applied plans is distracting when there is no audit history to browse, and its current label and position do not match its role as a configuration change history destination. Make the navigation reflect available history and place it beside System.

## What Changes

- Hide the top navigation link after the applied-plan list successfully loads and contains no records.
- When at least one applied plan exists, label the top navigation link `Planned config changes` and place it immediately before System.
- Keep the destination and existing applied-plan audit page unchanged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell`: Specify the conditional presence, label, and placement of the applied-plan navigation link.

## Impact

Update the WebUI shell, the existing applied-plan query state and navigation tests, and the `webui-shell` OpenSpec requirement. No API or persistence changes are expected.
