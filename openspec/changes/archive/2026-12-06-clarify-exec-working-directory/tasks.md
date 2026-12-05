# Tasks

## 1. Working Directory Validation

- [x] 1.1 Accept absolute `cwd` paths only when they are under the configured workspace root, route them through the existing secure path walker, and add tests for in-workspace paths plus outside-root, traversal, missing-directory, and symlink rejection.

## 2. Model-Facing Guidance

- [x] 2.1 Update the `exec` tool description to direct agents to use `cwd` or the turn's current directory and to avoid shell command chains; add or update a test that verifies this guidance is advertised.
