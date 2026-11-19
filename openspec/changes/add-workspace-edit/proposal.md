# Proposal

## Why

Agents can inspect workspace files with `read` and `grep`, but an operator who wants to grant targeted editing currently has no dedicated tool for it. A literal replacement lets an agent edit a known fragment and detect when the file contains a different or ambiguous fragment.

## What Changes

- Add `edit(path, old_text, new_text)` for one exact replacement in an existing UTF-8 file. Resolve `path` from the current turn directory and report a tool error unless `old_text` occurs exactly once.
- Enable `edit` via `[workspace].edit_enabled = true` with a valid workspace root. The flag defaults to false and is independent of `exec_enabled`.
- Publish the tool through the existing registry, HTTP inventory, turn events, and transcript. Each call targets one file.

## Capabilities

### New Capabilities

- `workspace-edit` covers opt-in, bounded text replacement in an operator-selected workspace.

### Modified Capabilities

## Impact

The Python server package owns filesystem access and registration for the CLI and regular HTTP server. The example TOML and repository guidance gain the new setting. The generic OpenAPI tool call, result, and inventory shapes already carry the new tool. No dependency additions are needed.
