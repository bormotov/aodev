# Proposal

## Why

Workspace file tools only accept relative paths. When a model passes an absolute path that points at a file or directory inside the configured workspace — for example after reading it from `pwd`, a project record, or its own earlier output — the tool rejects the call with "absolute paths are not allowed" even though the target is safely inside the workspace. This is a false sandbox violation that wastes a turn and forces the model to reconstruct a relative path. Absolute `cwd` values for `exec` and `shell` already work this way, so file tools are inconsistent with the rest of the workspace surface.

## What Changes

- File and directory tools (`cd`, `ls`, `grep`, `read`, `cat`, `edit`, `create`, `write`) accept an absolute path when its normalized location is at or below the configured workspace root.
- Such a path is interpreted from the workspace root, exactly as if the model had passed the corresponding workspace-relative path. It is not appended to the turn's current directory, so an absolute path to the turn's own project directory does not double the project prefix.
- The workspace root itself is accepted as `.` for directory-oriented tools.
- Absolute paths outside the root, traversal above the root, and symbolic links in any component continue to be rejected. `exec`/`shell` keep their existing `cwd` rules.
- Tool descriptions and workspace-tool documentation state that absolute paths inside the workspace are accepted.
- No HTTP API, request/response schema, configuration key, or capability advertisement changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workspace-tools`: workspace path handling accepts absolute paths that resolve inside the configured root for `cd`, `ls`, `grep`, `read`, and `cat`.
- `workspace-edit`: `edit`, `create`, and `write` accept absolute paths inside the configured root and reject only absolute paths outside it.

## Impact

- `py/packages/server/src/aodev_server/workspace.py` path normalization and the descriptions of the path-bearing tools.
- `py/packages/server/tests/test_workspace.py`, `test_workspace_edit.py`, and any shared fixtures that assert the old absolute-path rejection.
- `openspec/specs/workspace-tools/spec.md` and `openspec/specs/workspace-edit/spec.md` (current behaviour, via delta specs during apply).
- `AGENTS.md` workspace tool sections that document relative-only path arguments.
- No dependency, API contract, storage schema, or UI changes.
