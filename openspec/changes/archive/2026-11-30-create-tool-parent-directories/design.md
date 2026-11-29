# Design

## Context

`Workspace.create_file` currently opens every parent component with directory and no-follow flags through `_open_parent`; a missing component aborts before staging the file. The workspace root, current directory, relative path normalization, symlink rejection, and atomic no-replace file publication are already enforced by descriptor-relative filesystem operations. See the proposal and `specs/workspace-edit/spec.md` for the behavior change.

## Goals / Non-Goals

**Goals:**
- Create missing parent directories for a valid `create` path without weakening workspace containment or symlink checks.
- Keep final file publication atomic and exclusive, including when concurrent calls race on the same destination.

**Non-Goals:**
- Create a missing workspace root or change `write` and `edit` behavior.
- Add directory creation options, configurable permissions, or a separate directory tool.

## Decisions

- Extend the parent traversal used by `create_file` to create each missing directory relative to the already-open parent descriptor, then open that component with the existing no-follow directory flags before proceeding. Existing directories are reused; symlinks and non-directory components fail.
- Keep target creation staged in a sibling temporary file and publish with the existing exclusive hard-link operation. A target that appears concurrently remains an error, and a failed file publication leaves no partial target file.
- Use normal filesystem directory permissions subject to the process umask. Directories created earlier in the traversal may remain if a later component or the final file cannot be created, matching recursive directory creation semantics; no target file is published on failure.

Alternatives considered:
- Calling a path-based recursive `mkdir` helper was rejected because it would bypass the existing descriptor-relative symlink and containment checks.
- Rolling back all directories on later failure was rejected because concurrent operations could begin using them, making cleanup unsafe and surprising.

## Risks / Trade-offs

- [A concurrent filesystem change can race with directory creation] → Open every component with no-follow directory flags after creation and fail safely if it is no longer a directory.
- [A later error can leave newly created empty directories] → Document this behavior; the target file itself remains absent unless the atomic publish succeeds.
