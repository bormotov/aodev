# Design

## Context

See proposal.md for the motivation. The current adapter parses the command into an argument vector and passes it to the OS directly. Workspace path resolution is used for `cwd`; command executable and argument paths are subject to the process's normal resolution and service-account permissions.

## Goals / Non-Goals

**Goals:** Make the distinction explicit in the contract and tool description: workspace containment applies to the process startup directory, while command paths are resolved by the operating system.

**Non-Goals:** Change shell behavior, child environment, process permissions, execution time/output limits, or the `cwd` workspace boundary.

## Decisions

1. Keep the existing secure directory walk exclusively for an explicit `cwd`. It rejects absolute paths, traversal above the workspace root, missing/non-directory targets and symlink components.
2. Do not resolve executable or argument strings as workspace paths. Preserve `shlex.split` and direct `Popen` execution so shell expansion remains disabled. Absolute paths and relative paths are handled by the operating system from the selected startup directory; bare executable names continue to use `PATH`.
3. Add regression coverage proving paths outside the workspace can be passed to the process while invalid `cwd` values remain rejected. Update the `exec` description and configuration guidance so operators understand that programs retain the service account's normal filesystem permissions.

## Risks / Trade-offs

- Programs can access paths outside the workspace when the service account can access them → keep this execution behavior opt-in and document that the workspace root constrains only the startup directory.
- Removing any existing command-path validation could permit an unintended path form → test absolute and relative command paths explicitly, while retaining all `cwd` validation and direct argument-vector launching.

## Migration Plan

No configuration or storage migration is required. Existing `exec_enabled` settings continue to control whether the tool is registered. Rollback consists of restoring the previous application version; no persistent data is changed.
