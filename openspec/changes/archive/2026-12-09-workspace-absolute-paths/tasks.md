# Tasks

## 1. Shared path resolution

- [x] 1.1 Update `_components`, `_walk`, and `_open_parent` in `py/packages/server/src/aodev_server/workspace.py` so an absolute path normalized lexically at or below the resolved root resolves from the root with no `cwd` prefix, while an absolute path outside the root raises `ToolArgumentError`; verify existing `py/packages/server/tests/test_workspace.py` tests still pass.
- [x] 1.2 Add read-only tests in `py/packages/server/tests/test_workspace.py` for accepted absolute paths with `cd`, `ls`, `read`, `cat`, and `grep`, including an absolute path to the workspace root, a path in the turn's own project not doubled, and rejection of outside-root, traversal, and symlink targets; verify with `uv run pytest py/packages/server/tests/test_workspace.py -q`.
- [x] 1.3 Add mutation tests in `py/packages/server/tests/test_workspace_edit.py` for absolute `edit`, `create`, and `write` destinations inside the root and for outside-root rejection; verify with `uv run pytest py/packages/server/tests/test_workspace_edit.py -q`.

## 2. Tool descriptions

- [x] 2.1 Update the `path` schema descriptions for `cd`, `ls`, `grep`, `read`, `cat`, and `edit`, and add matching `path` descriptions for `create` and `write`, stating that relative paths resolve from the turn directory and absolute paths inside the workspace resolve from the root; add or extend a workspace test asserting each description mentions absolute workspace paths, and verify with the same targeted pytest files.

## 3. Documentation

- [x] 3.1 Update the workspace tool paragraphs in `AGENTS.md` to describe accepted absolute in-root paths without contradicting the relative-path workflow; verify by reading the edited section and searching for remaining relative-only claims with `rg -n "relative path|absolute path" AGENTS.md`.

## 4. Integration checks

- [x] 4.1 Run `just py-test` and confirm no server tests regress.
- [x] 4.2 Run `just py-lint` and confirm formatting and linting pass.
- [x] 4.3 Run `openspec validate workspace-absolute-paths --strict` and confirm the change validates.

## Workflow follow-up

- Archive the change after review and implementation are complete.
