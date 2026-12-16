# Proposal

## Why

The top navigation should present project context before agent configuration and keep related destinations in the requested order.

## What Changes

- Order the top navigation links as Projects, Agents, Roles, Skills.
- Preserve capability-dependent visibility and the placement of System and other account links.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui-shell`: Update the specified order of primary navigation links to include Roles in its intended position.

## Impact

The WebUI shell and its navigation tests change. No HTTP contract or routing changes are needed.
