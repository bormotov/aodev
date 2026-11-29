# Tasks

## 1. Create parent directories safely

- [x] 1.1 Extend workspace `create` path traversal to make missing parent directories without following symlinks or leaving the workspace, and add coverage for nested creation, conflicting components, filesystem failures, and concurrent creation; verify with `uv run pytest -q py/packages/server/tests/test_workspace_write.py`.
- [x] 1.2 Update `AGENTS.md` to describe automatic creation of missing parent directories and preserve the existing destination, containment, symlink, and atomic publication rules; verify the guidance matches the updated `workspace-edit` spec.
