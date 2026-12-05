# Tasks

## 1. Workspace file publication

- [x] 1.1 Share the staged, exclusive new-file publication used by `create` and the creation branch of `write`. Resolve the target under the existing workspace lock and enable missing-parent creation for `write`. In `test_workspace_write.py`, verify default append and explicit overwrite creation, nested paths, empty content, and exact UTF-8 bytes. Retain coverage for existing append and overwrite, permission bits, and rejection of invalid or unsafe paths.
- [x] 1.2 Verify the creation branch reports a conflict without replacing a destination claimed by an external writer. Add focused cases for two in-runtime appends to an initially absent target, staging failure, cancellation before publication, and cleanup of temporary files. Run the existing `create` cases to verify exclusive creation still works.

## 2. Tool definition and entry points

- [x] 2.1 Update `WriteTool.spec`, `docs/aodev.example.toml`, and `AGENTS.md` with creation, parent-directory and mode semantics. Verify that the registered tool advertises the behavior with the existing schema and that the composition checks for client, native and disabled tool modes pass.
- [x] 2.2 Exercise a regular HTTP turn using a scripted backend to call `write` on a missing project-relative `proposal.md`. Verify that the file holds the supplied text, the tool result carries the call ID, and the turn continues to a normal completion.
