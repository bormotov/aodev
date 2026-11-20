# Proposal

## Why

The `exec` tool currently validates paths appearing in the command against workspace path restrictions, which prevents programs from using files outside the workspace even though execution already runs with the service account's OS permissions. Keep the workspace boundary on the process startup directory while allowing the launched program and its arguments to name paths according to normal operating-system permissions.

## What Changes

- Remove workspace path validation from the executable and command arguments passed to `exec`.
- Keep validation of explicit `cwd`: it must be a relative path to an existing directory inside the configured workspace root, with symlink and traversal protections.
- Preserve direct process launching without shell interpretation and all existing execution limits.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workspace-exec`: command paths are no longer constrained to the workspace; only the startup directory remains workspace constrained.

## Impact

The Python workspace `exec` adapter, its tests, its user-facing description/documentation, and the `workspace-exec` specification are affected. The HTTP API shape and configuration remain unchanged.
