# Proposal

## Why

The sidebar lists branches and subagent sessions as peers, so users have to infer which conversation they belong to. Long project lists also make recent conversations harder to find.

## What Changes

- Show branches and delegated subagent sessions beneath their immediate parent with an indent for each nesting level.
- Group project sessions by last activity into Today (under 24 hours), Yesterday (24 to under 48 hours), and Older (48 hours or more). Hide older rows by default, with a per-project action to show them.
- Keep a path to recent and selected sessions when their ancestors belong to an older period. Keep text search available across all loaded sessions and retain cursor pagination for additional pages.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui-shell` gains hierarchical sidebar navigation and per-project age sections, including their interaction with search and pagination.

## Impact

- WebUI session navigation, sidebar styles, labels, and relevant component and browser tests.
- The WebUI can use the existing session list fields `lineage` and `updated_at` with the current cursor API.
