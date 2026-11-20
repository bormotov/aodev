# Tasks

## 1. Exec behavior and regression coverage

- [x] 1.1 Confirm command executable and argument paths are not workspace-resolved; add integration coverage for paths outside the workspace and verify the launched program receives/uses them.
- [x] 1.2 Preserve workspace checks for `cwd`; add or retain coverage that absolute, traversing, missing, non-directory, and symlink-component working directories fail before launch.
- [x] 1.3 Update the `exec` tool description and configuration documentation to state that only the startup directory is workspace-constrained, then verify the wording matches the behavior.

## 2. Verification

- [x] 2.1 Run the focused exec tests and relevant lint checks; confirm external command paths work, invalid `cwd` remains rejected, and existing execution limits still pass.
