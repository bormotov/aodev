# Proposal

## Why

The `create` workspace tool currently fails when any parent directory in the requested file path is missing. Agents therefore cannot create nested files in one call, even when the path is valid and stays inside the configured workspace.

## What Changes

- Extend `create` to create missing parent directories along a valid workspace-relative path before creating the requested file.
- Preserve workspace containment checks, symlink rejection, existing destination errors, and atomic file creation.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workspace-edit`: `create` recursively creates missing parent directories while retaining its existing path and file safety guarantees.

## Impact

- `py/packages/server/src/aodev_server/workspace.py` workspace path handling and `CreateTool` behavior.
- `py/packages/server/tests/test_workspace_write.py` coverage for nested paths, conflicts, and unsafe components.
- `AGENTS.md` workspace tool behavior guidance.
- No HTTP contract or configuration changes; `create` remains controlled by `[workspace].write_enabled`.
