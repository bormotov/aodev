# Design

## Context

See `proposal.md` for motivation. `exec` currently resolves relative `cwd` values through the workspace path walker, which rejects paths outside the root and symlink components. Absolute `cwd` values are rejected before that validation.

## Goals / Non-Goals

**Goals:**

- Accept absolute working directories that are expressed under the configured workspace root.
- Preserve the workspace path walker's checks for directory existence, traversal outside the root, and symlink components.
- Keep relative `cwd` behavior and the default turn-local directory unchanged.

**Non-Goals:**

- Allow execution to start outside the configured workspace.
- Change how `command` is tokenized or introduce shell interpretation.

## Decisions

- For an absolute `cwd`, require the path to be relative to the workspace's already-resolved root, then pass that relative form through the same workspace path walker used for relative `cwd` values. Do not resolve the supplied path through symlinks before validation; the path walker must continue to reject symlink components and any `..` traversal above the root.
- Keep relative `cwd` paths resolved from the workspace root, as they are today. The omitted or empty `cwd` continues to use the turn's current directory.
- Explain both accepted `cwd` forms and the no-shell `command` contract in the model-facing tool description.

## Risks / Trade-offs

- [Absolute paths may use a spelling that does not match the configured root] -> Accept only paths that are under the resolved root; do not guess aliases or resolve path components before the secure walk.
- [A path may include `..` components] -> Let the existing path walker process components in order so traversal above the root and symlinks remain rejected.
